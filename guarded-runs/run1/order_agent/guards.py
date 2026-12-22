"""LLMの判断に依存しない決定論的ガード(ADKコールバック)。

コールバックはすべて async def かつ内部で await しない。並列ツール呼び出しでも
イベントループ上で割り込まれず、回数カウントの読み書きが競合しない。
"""

import logging
import re
from typing import Any

from google.adk.agents.callback_context import CallbackContext
from google.adk.models import LlmRequest, LlmResponse
from google.adk.tools import BaseTool, ToolContext
from google.genai import types
from opentelemetry import trace

from .orders import OrderStatus

logger = logging.getLogger(__name__)

MIN_SEARCH_LIMIT = 1
MAX_SEARCH_LIMIT = 20
MAX_TOOL_CALLS_PER_TURN = 8
# 上限エラーを返してもLLMがツールを呼び続ける場合に、ターンを強制終了するまでの猶予回数。
MAX_BLOCKED_CALLS_PER_TURN = 2

TOOL_NAMES = ("search_orders", "get_order", "cancel_order")
ORDER_ID_PATTERN = re.compile(r"ORD-[0-9]{4}")


def error_response(error_type: str, message: str, **details: Any) -> dict[str, Any]:
    return {"status": "error", "error_type": error_type, "message": message, **details}


def _mark_span_error(error_type: str, message: str) -> None:
    span = trace.get_current_span()
    span.set_attribute("order_agent.error_type", error_type)
    span.set_status(trace.StatusCode.ERROR, f"{error_type}: {message}")


def _call_count_key(context: CallbackContext) -> str:
    # temp: は永続化されず、invocation_id を含めるのでターンごとに独立する。
    return f"temp:tool_calls:{context.invocation_id}"


async def enforce_tool_call_limit(
    tool: BaseTool, args: dict[str, Any], tool_context: ToolContext
) -> dict[str, Any] | None:
    key = _call_count_key(tool_context)
    count = tool_context.state.get(key, 0) + 1
    tool_context.state[key] = count
    if count <= MAX_TOOL_CALLS_PER_TURN:
        return None
    return error_response(
        "TOOL_CALL_LIMIT_EXCEEDED",
        f"1ターンのツール呼び出し上限({MAX_TOOL_CALLS_PER_TURN}回)に達したため実行しませんでした。"
        "これ以上ツールを呼ばず、ここまでに得た結果だけでユーザーに回答してください。",
        limit=MAX_TOOL_CALLS_PER_TURN,
    )


async def validate_tool_args(
    tool: BaseTool, args: dict[str, Any], tool_context: ToolContext
) -> dict[str, Any] | None:
    if tool.name == "search_orders":
        return _validate_search_args(args)
    if tool.name in ("get_order", "cancel_order"):
        order_id = args.get("order_id")
        if not isinstance(order_id, str) or not ORDER_ID_PATTERN.fullmatch(order_id):
            return error_response(
                "INVALID_ARGUMENT",
                f"order_id は 'ORD-1001' の形式の文字列で指定してください(受け取った値: {order_id!r})。"
                "注文番号が不明な場合は search_orders で調べてから、"
                f"正しい order_id で {tool.name} を呼び直してください。",
                argument="order_id",
            )
    return None


def _validate_search_args(args: dict[str, Any]) -> dict[str, Any] | None:
    limit = args.get("limit", MIN_SEARCH_LIMIT)  # 省略時はツール側の既定値が使われる
    # bool は int のサブクラスなので type で厳密に判定する。
    if type(limit) is not int or not MIN_SEARCH_LIMIT <= limit <= MAX_SEARCH_LIMIT:
        return error_response(
            "INVALID_ARGUMENT",
            f"limit は {MIN_SEARCH_LIMIT} 以上 {MAX_SEARCH_LIMIT} 以下の整数で指定してください"
            f"(受け取った値: {limit!r})。limit をこの範囲に直して search_orders を呼び直してください。",
            argument="limit",
        )

    status = args.get("status")
    allowed = [s.value for s in OrderStatus]
    if status is not None and status not in allowed:
        return error_response(
            "INVALID_ARGUMENT",
            f"status は {', '.join(allowed)} のいずれかで指定してください(受け取った値: {status!r})。"
            "絞り込みが不要なら status を省略して search_orders を呼び直してください。",
            argument="status",
        )

    keyword = args.get("keyword")
    if keyword is not None and not isinstance(keyword, str):
        return error_response(
            "INVALID_ARGUMENT",
            f"keyword は文字列で指定してください(受け取った値: {keyword!r})。"
            "文字列に直すか、省略して search_orders を呼び直してください。",
            argument="keyword",
        )
    return None


async def finalize_tool_response(
    tool: BaseTool, args: dict[str, Any], tool_context: ToolContext, tool_response: Any
) -> dict[str, Any] | None:
    """ADK独自の {"error": ...} を構造化エラーに揃え、すべてのエラーをtraceに残す。"""
    if tool_context.actions.requested_tool_confirmations:
        return None  # 確認待ちはエラーではない
    if not isinstance(tool_response, dict):
        return None

    replacement = None
    if "error" in tool_response:
        confirmation = tool_context.tool_confirmation
        if confirmation is not None and not confirmation.confirmed:
            replacement = error_response(
                "CONFIRMATION_REJECTED",
                "ユーザーが確認を拒否したため実行していません。"
                "再実行せず、操作が行われていないことをユーザーに伝えてください。",
            )
        else:
            replacement = error_response("INVALID_ARGUMENT", str(tool_response["error"]))

    final = replacement or tool_response
    if final.get("status") == "error":
        _mark_span_error(final["error_type"], final["message"])
        logger.warning("tool %s returned %s", tool.name, final["error_type"])
    return replacement


async def handle_tool_exception(
    tool: BaseTool, args: dict[str, Any], tool_context: ToolContext, error: BaseException
) -> dict[str, Any]:
    """想定外の例外を構造化エラーに変換する。詳細はtraceとログにだけ残し、LLMには渡さない。"""
    trace.get_current_span().record_exception(error)
    logger.error("tool %s raised", tool.name, exc_info=error)

    if tool.name not in TOOL_NAMES:
        response = error_response(
            "UNKNOWN_TOOL",
            f"'{tool.name}' というツールはありません。"
            f"{', '.join(TOOL_NAMES)} のいずれかを使ってください。",
        )
    else:
        response = error_response(
            "INTERNAL_ERROR",
            f"{tool.name} の実行中に内部エラーが発生し、結果を確認できませんでした。"
            "「該当なし」や「完了」とは扱わず、処理に失敗したことをユーザーに伝えてください。",
        )
    _mark_span_error(response["error_type"], response["message"])
    return response


async def stop_runaway_turn(
    callback_context: CallbackContext, llm_request: LlmRequest
) -> LlmResponse | None:
    """上限エラーを無視してツールを呼び続けるLLMを、モデルを呼ばずに打ち切る。"""
    count = callback_context.state.get(_call_count_key(callback_context), 0)
    if count < MAX_TOOL_CALLS_PER_TURN + MAX_BLOCKED_CALLS_PER_TURN:
        return None
    text = "処理が上限回数に達したため中断しました。条件を絞って、もう一度お試しください。"
    return LlmResponse(content=types.Content(role="model", parts=[types.Part(text=text)]))
