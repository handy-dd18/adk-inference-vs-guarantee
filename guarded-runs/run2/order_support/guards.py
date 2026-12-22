"""ツール呼び出しの決定論的ガード(ADK コールバック)と構造化エラー。"""

import logging
from typing import Any

from google.adk.tools import BaseTool, ToolContext
from opentelemetry import trace
from opentelemetry.trace import Status, StatusCode

from .orders import OrderStatus

logger = logging.getLogger(__name__)

SEARCH_TOOL = "search_orders"
CANCEL_TOOL = "cancel_order"

MIN_SEARCH_LIMIT = 1
MAX_SEARCH_LIMIT = 20
MAX_TOOL_CALLS = 8


def error_response(error_type: str, message: str, **details: Any) -> dict[str, Any]:
    return {
        "status": "error",
        "error_type": error_type,
        "message": message,
        **details,
    }


def _consume_tool_call(tool_context: ToolContext) -> dict[str, Any] | None:
    # invocation ごとに別キーなので、ユーザーの次の発話では自然にリセットされる。
    key = f"temp:tool_calls:{tool_context.invocation_id}"
    used = tool_context.state.get(key, 0) + 1
    tool_context.state[key] = used
    if used <= MAX_TOOL_CALLS:
        return None
    return error_response(
        "tool_call_limit_exceeded",
        f"ツール呼び出しの上限({MAX_TOOL_CALLS}回)に達したため実行しませんでした。"
        "これ以上ツールを呼ばず、ここまでに得た情報だけでユーザーに回答してください。",
        limit=MAX_TOOL_CALLS,
    )


def _validate_search_args(args: dict[str, Any]) -> dict[str, Any] | None:
    # 省略時はツール側の既定値が使われる。bool は int のサブクラスなので除外する。
    limit = args.get("limit", MIN_SEARCH_LIMIT)
    if type(limit) is not int or not MIN_SEARCH_LIMIT <= limit <= MAX_SEARCH_LIMIT:
        return error_response(
            "invalid_argument",
            f"limit={limit!r} は無効です。limit には {MIN_SEARCH_LIMIT} 以上 "
            f"{MAX_SEARCH_LIMIT} 以下の整数を指定して、{SEARCH_TOOL} を"
            "呼び直してください。",
            argument="limit",
        )
    status = args.get("status")
    if status is not None and status not in list(OrderStatus):
        return error_response(
            "invalid_argument",
            f"status={status!r} は無効です。status には {', '.join(OrderStatus)} の"
            f"いずれかを指定するか、省略して {SEARCH_TOOL} を呼び直してください。",
            argument="status",
        )
    keyword = args.get("keyword", "")
    if not isinstance(keyword, str):
        return error_response(
            "invalid_argument",
            f"keyword={keyword!r} は無効です。keyword には文字列を指定するか、"
            f"省略して {SEARCH_TOOL} を呼び直してください。",
            argument="keyword",
        )
    return None


def _validate_cancel_args(args: dict[str, Any]) -> dict[str, Any] | None:
    order_id = args.get("order_id")
    if not isinstance(order_id, str) or not order_id.strip():
        return error_response(
            "invalid_argument",
            "order_id がありません。A-1001 のような注文IDを文字列で指定して、"
            f"{CANCEL_TOOL} を呼び直してください。不明な場合は {SEARCH_TOOL} で"
            "確認してください。",
            argument="order_id",
        )
    return None


_VALIDATORS = {
    SEARCH_TOOL: _validate_search_args,
    CANCEL_TOOL: _validate_cancel_args,
}


def before_tool(
    tool: BaseTool, args: dict[str, Any], tool_context: ToolContext
) -> dict[str, Any] | None:
    """回数上限と引数を検査する。dict を返すとツールも確認要求も実行されない。"""
    if (exceeded := _consume_tool_call(tool_context)) is not None:
        return exceeded
    validate = _VALIDATORS.get(tool.name)
    return validate(args) if validate else None


def _mark_span_error(response: dict[str, Any]) -> None:
    span = trace.get_current_span()
    span.set_attribute("error.type", response["error_type"])
    span.set_attribute("order_support.error_message", response["message"])
    span.set_status(Status(StatusCode.ERROR, response["error_type"]))


def after_tool(
    tool: BaseTool,
    args: dict[str, Any],
    tool_context: ToolContext,
    tool_response: Any,
) -> dict[str, Any] | None:
    """確認の拒否を構造化エラーに揃え、すべての構造化エラーを trace に残す。"""
    replacement = None
    confirmation = tool_context.tool_confirmation
    if (
        confirmation is not None
        and not confirmation.confirmed
        and "error" in tool_response
    ):
        replacement = tool_response = error_response(
            "confirmation_rejected",
            "ユーザーが承認しなかったため実行していません。"
            "再実行せず、操作を取りやめたことを伝えてください。",
        )
    if isinstance(tool_response, dict) and tool_response.get("status") == "error":
        _mark_span_error(tool_response)
    return replacement


def on_tool_error(
    tool: BaseTool,
    args: dict[str, Any],
    tool_context: ToolContext,
    error: BaseException,
) -> dict[str, Any]:
    """ツールの例外を構造化エラーに変換する。詳細は trace とログだけに残す。"""
    logger.error("tool %s failed", tool.name, exc_info=error)
    trace.get_current_span().record_exception(error)
    if tool.name not in _VALIDATORS:
        response = error_response(
            "unknown_tool",
            f"{tool.name} というツールはありません。"
            f"{', '.join(_VALIDATORS)} のいずれかを使ってください。",
        )
    else:
        response = error_response(
            "tool_execution_failed",
            f"{tool.name} の実行中に内部エラーが発生しました。該当なしという意味では"
            "ありません。処理が完了したとも該当なしとも伝えず、エラーが起きたことを"
            "ユーザーに伝えてください。",
        )
    # ツール名の解決失敗では after_tool が呼ばれないため、ここでも記録する。
    _mark_span_error(response)
    return response
