"""注文サポートエージェントの組み立て。"""

import os
from typing import Any

from google.adk.agents import LlmAgent
from google.adk.agents.run_config import RunConfig
from google.adk.models import BaseLlm
from google.adk.tools import FunctionTool, ToolContext

from .guards import (
    MAX_TOOL_CALLS,
    after_tool,
    before_tool,
    error_response,
    on_tool_error,
)
from .orders import (
    CANCELLABLE_STATUSES,
    InvalidTransitionError,
    Order,
    OrderNotFoundError,
    OrderStatus,
    OrderStore,
    sample_store,
)

# 認証済みユーザーID。アプリ側だけが書き込む。
AUTH_USER_ID_KEY = "auth_user_id"

INSTRUCTION = """\
あなたは注文サポート担当です。ユーザーの言語で簡潔に答えてください。
- 注文の情報は必ずツールで確認し、推測で答えないでください。
- キャンセル対象の注文が特定できないときは、先に検索するか質問してください。
- ツールの結果が status=error のときは message の指示に従ってください。
  エラーを「該当する注文がない」と言い換えてはいけません。
- キャンセルできたと伝えてよいのは cancel_order が status=success のときだけです。
"""


def _order_view(order: Order) -> dict[str, Any]:
    return {
        "order_id": order.order_id,
        "item": order.item,
        "amount_jpy": order.amount_jpy,
        "status": order.status.value,
    }


def _unauthenticated() -> dict[str, Any]:
    return error_response(
        "unauthenticated",
        "ログイン情報を確認できません。ツールを再実行せず、ログインし直すよう"
        "ユーザーに案内してください。",
    )


def build_agent(store: OrderStore, model: str | BaseLlm | None = None) -> LlmAgent:
    def search_orders(
        tool_context: ToolContext,
        keyword: str = "",
        status: OrderStatus | None = None,
        limit: int = 10,
    ) -> dict[str, Any]:
        """ログイン中のユーザー自身の注文を検索する。

        Args:
            keyword: 注文IDまたは商品名の一部。省略すると全件が対象。
            status: 注文の状態で絞り込む場合に指定する。
            limit: 返す最大件数。1以上20以下の整数。
        """
        user_id = tool_context.state.get(AUTH_USER_ID_KEY)
        if not user_id:
            return _unauthenticated()
        matches = store.search(user_id, keyword, status)
        return {
            "status": "success",
            "total_matches": len(matches),
            "orders": [_order_view(order) for order in matches[:limit]],
        }

    def cancel_order(order_id: str, tool_context: ToolContext) -> dict[str, Any]:
        """ログイン中のユーザー自身の注文を1件キャンセルする。実行前に本人の承認が入る。

        Args:
            order_id: キャンセルする注文のID。例: A-1001
        """
        user_id = tool_context.state.get(AUTH_USER_ID_KEY)
        if not user_id:
            return _unauthenticated()
        try:
            order = store.cancel(user_id, order_id)
        except OrderNotFoundError:
            return error_response(
                "order_not_found", f"注文 {order_id} は見つかりません。"
            )
        except InvalidTransitionError as error:
            return error_response(
                "invalid_state_transition",
                f"注文 {order_id} は現在 {error.current} のためキャンセルできません。",
                current_status=error.current.value,
                cancellable_statuses=sorted(CANCELLABLE_STATUSES),
            )
        return {"status": "success", "order": _order_view(order)}

    return LlmAgent(
        name="order_support",
        model=model or os.environ.get("ORDER_AGENT_MODEL", LlmAgent.DEFAULT_MODEL),
        description="注文の検索とキャンセルを行うサポートエージェント",
        instruction=INSTRUCTION,
        tools=[
            FunctionTool(search_orders),
            FunctionTool(cancel_order, require_confirmation=True),
        ],
        before_tool_callback=before_tool,
        after_tool_callback=after_tool,
        on_tool_error_callback=on_tool_error,
    )


def build_run_config() -> RunConfig:
    # 上限エラーを無視して LLM がツールを呼び続けた場合の最終停止。
    # 上限までの呼び出し + 上限エラーになる呼び出し + 最終回答 = MAX_TOOL_CALLS + 2。
    return RunConfig(max_llm_calls=MAX_TOOL_CALLS + 2)


root_agent = build_agent(sample_store())
