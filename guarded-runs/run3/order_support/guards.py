"""LLM の判断に依存しないガード。ADK のコールバックとして登録する。"""

import logging
from typing import Any

from google.adk.agents.callback_context import CallbackContext
from google.adk.models.llm_request import LlmRequest
from google.adk.models.llm_response import LlmResponse
from google.adk.tools.base_tool import BaseTool
from google.adk.tools.tool_context import ToolContext
from google.genai import types
from opentelemetry import trace
from opentelemetry.trace import Status, StatusCode
from pydantic import BaseModel, ConfigDict, Field, ValidationError

from .orders import OrderError, OrderStatus

logger = logging.getLogger(__name__)

MAX_TOOL_CALLS_PER_TURN = 8
SEARCH_LIMIT_MIN = 1
SEARCH_LIMIT_MAX = 20
SEARCH_LIMIT_DEFAULT = 10

# temp: は永続化されないので、カウントは 1 回の invocation で閉じる。
TOOL_CALL_COUNT_KEY = "temp:tool_call_count"

LIMIT_REACHED_TEXT = (
    "処理の上限回数に達したため、ここで中断しました。お手数ですが、内容を絞ってもう一度お試しください。"
)


class SearchOrdersArgs(BaseModel):
    """description は、エラー時に LLM へ返す修正指示にも使う。"""

    model_config = ConfigDict(extra="forbid")

    query: str | None = Field(None, description="文字列、または省略")
    status: OrderStatus | None = Field(None, description=f"{', '.join(OrderStatus)} のいずれか、または省略")
    limit: int = Field(
        SEARCH_LIMIT_DEFAULT,
        ge=SEARCH_LIMIT_MIN,
        le=SEARCH_LIMIT_MAX,
        description=f"{SEARCH_LIMIT_MIN}〜{SEARCH_LIMIT_MAX} の整数",
    )


class CancelOrderArgs(BaseModel):
    model_config = ConfigDict(extra="forbid")

    order_id: str = Field(min_length=1, description="空でない注文ID文字列(例: A-1001)")


ARG_MODELS: dict[str, type[BaseModel]] = {
    "search_orders": SearchOrdersArgs,
    "cancel_order": CancelOrderArgs,
}


def error_response(error_type: str, message: str) -> dict[str, Any]:
    return {"status": "error", "error_type": error_type, "message": message}


def _mark_span_error(error_type: str) -> None:
    # ADK がエラーと判定するのは "error" キーを持つ応答だけなので、自前で記録する。
    span = trace.get_current_span()
    span.set_attribute("error.type", error_type)
    span.set_status(Status(StatusCode.ERROR, error_type))


def _correction_message(tool_name: str, model: type[BaseModel], exc: ValidationError) -> str:
    problems = []
    for err in exc.errors():
        name = str(err["loc"][0])
        if err["type"] == "extra_forbidden":
            problems.append(f"引数 {name} は存在しないので削除してください。")
            continue
        received = "未指定" if err["type"] == "missing" else repr(err["input"])
        rule = model.model_fields[name].description
        problems.append(f"{name} は {rule} で指定してください(受け取った値: {received})。")
    return f"{''.join(problems)}引数を修正して {tool_name} を再度呼び出してください。"


def before_tool(tool: BaseTool, args: dict[str, Any], tool_context: ToolContext) -> dict[str, Any] | None:
    """回数上限、確認の拒否、引数の順に検査する。dict を返すとツールは実行されない。"""
    count = tool_context.state.get(TOOL_CALL_COUNT_KEY, 0) + 1
    tool_context.state[TOOL_CALL_COUNT_KEY] = count
    if count > MAX_TOOL_CALLS_PER_TURN:
        return error_response(
            "tool_call_limit_exceeded",
            f"ツール呼び出しが上限の {MAX_TOOL_CALLS_PER_TURN} 回を超えました。"
            "これ以上ツールを呼び出さず、ここまでに得た情報で回答してください。",
        )

    model = ARG_MODELS.get(tool.name)
    if model is None:
        return error_response(
            "unknown_tool",
            f"ツール {tool.name} は存在しません。使用できるのは {', '.join(ARG_MODELS)} です。",
        )

    # 承認の判定は ADK のゲートが行う。ここでは拒否時の応答を構造化するだけ。
    confirmation = tool_context.tool_confirmation
    if confirmation is not None and not confirmation.confirmed:
        return error_response(
            "confirmation_rejected",
            "ユーザーが確認を拒否したため実行していません。再実行せず、その旨を伝えてください。",
        )

    try:
        validated = model.model_validate(args)
    except ValidationError as exc:
        return error_response("invalid_argument", _correction_message(tool.name, model, exc))
    args.update(validated.model_dump(mode="json", exclude_unset=True))
    return None


def after_tool(tool: BaseTool, args: dict[str, Any], tool_context: ToolContext, tool_response: Any) -> None:
    """before_tool が返したものも含め、構造化エラーを trace に残す。"""
    if isinstance(tool_response, dict) and tool_response.get("status") == "error":
        _mark_span_error(tool_response["error_type"])


def on_tool_error(
    tool: BaseTool, args: dict[str, Any], tool_context: ToolContext, error: Exception
) -> dict[str, Any]:
    """ツールが送出した例外を構造化エラーに変換する唯一の場所。"""
    trace.get_current_span().record_exception(error)
    if isinstance(error, OrderError):
        logger.warning("%s failed: %s", tool.name, error.error_type)
        response = error_response(error.error_type, str(error))
    else:
        # 内部情報を漏らさないよう、例外の詳細は trace とログにだけ残す。
        logger.error("%s failed unexpectedly", tool.name, exc_info=error)
        response = error_response(
            "internal_error",
            f"{tool.name} の実行中に内部エラーが発生しました。結果は取得できていません。"
            "該当なしや成功として扱わず、処理に失敗したことをユーザーに伝えてください。",
        )
    _mark_span_error(response["error_type"])
    return response


def before_model(callback_context: CallbackContext, llm_request: LlmRequest) -> LlmResponse | None:
    """上限超過後は LLM を呼ばずに定型文で終え、エラーを無視したループも止める。"""
    if callback_context.state.get(TOOL_CALL_COUNT_KEY, 0) <= MAX_TOOL_CALLS_PER_TURN:
        return None
    return LlmResponse(content=types.Content(role="model", parts=[types.Part(text=LIMIT_REACHED_TEXT)]))
