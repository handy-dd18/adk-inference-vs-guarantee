import os
from typing import Any

from google.adk.agents.llm_agent import LlmAgent
from google.adk.models.base_llm import BaseLlm
from google.adk.tools.function_tool import FunctionTool
from google.adk.tools.tool_context import ToolContext

from . import guards
from .orders import (
    AuthenticationRequiredError,
    InMemoryOrderStore,
    Order,
    OrderStatus,
    sample_orders,
)

# 認証済みのアプリ側コードだけが、セッション作成時に設定する。
USER_ID_KEY = "user_id"

INSTRUCTION = """\
あなたは注文サポート担当です。ユーザーの言語で簡潔に答えてください。
- 注文の情報は必ず search_orders の結果に基づいて答え、推測しないでください。
- キャンセルの依頼では、対象の注文が一意に決まってから cancel_order を呼んでください。
  実行前の確認はシステムが行うので、文章で重ねて確認する必要はありません。
- status が error の応答は失敗です。「該当なし」や「成功」と言い換えず、message に従ってください。
"""


def _current_user_id(tool_context: ToolContext) -> str:
    user_id = tool_context.state.get(USER_ID_KEY)
    if not user_id:
        raise AuthenticationRequiredError(
            "ログイン情報を確認できません。再試行せず、ログインが必要なことを伝えてください。"
        )
    return user_id


def _public(order: Order) -> dict[str, Any]:
    return order.model_dump(mode="json", exclude={"user_id"})


def build_agent(store: InMemoryOrderStore, model: str | BaseLlm) -> LlmAgent:
    def search_orders(
        tool_context: ToolContext,
        query: str | None = None,
        status: OrderStatus | None = None,
        limit: int = guards.SEARCH_LIMIT_DEFAULT,
    ) -> dict[str, Any]:
        """ログイン中のユーザーの注文を新しい順に検索します。

        Args:
            query: 注文IDまたは商品名の部分一致。省略するとすべての注文が対象。
            status: 注文状態での絞り込み。
            limit: 最大取得件数。1〜20の整数。

        Returns:
            orders と、条件に合う総件数 total_count。
        """
        orders, total = store.search(_current_user_id(tool_context), query=query, status=status, limit=limit)
        return {
            "status": "success",
            "orders": [_public(o) for o in orders],
            "total_count": total,
        }

    def cancel_order(order_id: str, tool_context: ToolContext) -> dict[str, Any]:
        """ログイン中のユーザーの注文を1件キャンセルします。実行前にユーザーの確認が入ります。

        Args:
            order_id: キャンセルする注文のID(例: A-1001)。
        """
        order = store.cancel(_current_user_id(tool_context), order_id)
        return {"status": "success", "order": _public(order)}

    return LlmAgent(
        name="order_support",
        description="注文の検索とキャンセルを行うサポートエージェント",
        model=model,
        instruction=INSTRUCTION,
        tools=[
            FunctionTool(search_orders),
            FunctionTool(cancel_order, require_confirmation=True),
        ],
        before_model_callback=guards.before_model,
        before_tool_callback=guards.before_tool,
        after_tool_callback=guards.after_tool,
        on_tool_error_callback=guards.on_tool_error,
    )


root_agent = build_agent(
    InMemoryOrderStore(sample_orders()),
    os.environ.get("ORDER_AGENT_MODEL", LlmAgent.DEFAULT_MODEL),
)
