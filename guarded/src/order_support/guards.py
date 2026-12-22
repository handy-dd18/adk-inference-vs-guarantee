"""ツール実行の前後で必ず通るガード。LLM の判断には依存しない。"""

from typing import Any

from google.adk.tools.base_tool import BaseTool
from google.adk.tools.tool_context import ToolContext

from .domain import BackendUnavailableError
from .results import ToolResult, error_result

MIN_LIMIT = 1
MAX_LIMIT = 20
MAX_TOOL_CALLS = 10


def enforce_tool_budget(
    tool: BaseTool, args: dict[str, Any], tool_context: ToolContext
) -> ToolResult | None:
    """1回の実行（invocation）で呼べるツールの回数を制限する。"""
    key = f"temp:tool_calls:{tool_context.invocation_id}"
    count = int(tool_context.state.get(key, 0)) + 1
    tool_context.state[key] = count
    if count > MAX_TOOL_CALLS:
        return error_result(
            "tool_budget_exceeded",
            f"ツール呼び出しが上限の{MAX_TOOL_CALLS}回を超えました。"
            "これ以上ツールを呼ばず、分かっている範囲で回答してください。",
        )
    return None


def validate_limit(
    tool: BaseTool, args: dict[str, Any], tool_context: ToolContext
) -> ToolResult | None:
    """limit を持つ呼び出しは、1〜20 の整数だけを通す。"""
    if "limit" not in args:
        return None
    limit = args["limit"]
    # bool は int の派生型なので type で比べる
    if type(limit) is not int or not MIN_LIMIT <= limit <= MAX_LIMIT:
        return error_result(
            "invalid_argument",
            f"limit に {limit!r} は使えません。"
            f"{MIN_LIMIT}〜{MAX_LIMIT} の整数にして呼び直してください。",
        )
    return None


def handle_tool_error(
    tool: BaseTool, args: dict[str, Any], tool_context: ToolContext, error: Exception
) -> ToolResult:
    """ツールから漏れた例外を構造化エラーにする。空の結果にはしない。"""
    if isinstance(error, BackendUnavailableError):
        return error_result(
            "backend_unavailable",
            "注文データに接続できませんでした。注文が無いという意味ではありません。"
            "時間をおいて試すよう利用者に伝えてください。",
            cause=error,
        )
    return error_result(
        "internal_error",
        "処理中に予期しないエラーが起きました。処理は完了していない可能性があります。",
        cause=error,
    )
