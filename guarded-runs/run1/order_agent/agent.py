"""注文サポートエージェントの定義。"""

import os
from typing import Any

from google.adk.agents import LlmAgent
from google.adk.models import BaseLlm
from google.adk.tools import FunctionTool, ToolContext

from . import guards
from .guards import error_response
from .orders import (
    CANCELLABLE_STATUSES,
    InMemoryOrderRepository,
    InvalidTransitionError,
    OrderNotFoundError,
    OrderStatus,
    sample_orders,
)

# 認証済みuser_idを入れるセッションstateのキー。書き込むのはアプリ側だけ。
USER_ID_STATE_KEY = "authenticated_user_id"
DEFAULT_MODEL = "gemini-3.5-flash"

INSTRUCTION = """\
あなたは注文サポート担当です。ログイン中のユーザー本人の注文だけを扱います。

- 注文の事実は必ずツールで確認し、推測で答えない。
- ツールが status="error" を返したら message の指示に従う。エラーを「該当なし」や「完了」と言い換えない。
- キャンセルは対象の注文を特定してから cancel_order を呼ぶ。承認はシステムが確認画面で行う。
- cancel_order が status="success" を返したときだけ、キャンセル完了と伝える。
"""


def _unauthenticated() -> dict[str, Any]:
    return error_response(
        "UNAUTHENTICATED",
        "ログイン情報がないため実行できません。再試行せず、ログインが必要だとユーザーに伝えてください。",
    )


def _not_found(order_id: str) -> dict[str, Any]:
    return error_response(
        "ORDER_NOT_FOUND",
        f"注文 {order_id} は見つかりません。注文番号が正しいかユーザーに確認してください。",
    )


class OrderTools:
    def __init__(self, repository: InMemoryOrderRepository):
        self._repository = repository

    async def search_orders(
        self,
        tool_context: ToolContext,
        status: OrderStatus | None = None,
        keyword: str | None = None,
        limit: int = 10,
    ) -> dict[str, Any]:
        """ログイン中のユーザーの注文を新しい順に検索する。

        Args:
            status: 注文状態での絞り込み。不要なら省略する。
            keyword: 商品名の部分一致。不要なら省略する。
            limit: 最大取得件数。1以上20以下の整数。
        """
        user_id = tool_context.state.get(USER_ID_STATE_KEY)
        if not user_id:
            return _unauthenticated()
        matches = self._repository.search(user_id, status, keyword)
        return {
            "status": "success",
            "orders": [order.to_public_dict() for order in matches[:limit]],
            "total_matches": len(matches),
        }

    async def get_order(self, order_id: str, tool_context: ToolContext) -> dict[str, Any]:
        """注文番号を指定して、ログイン中のユーザーの注文を1件取得する。

        Args:
            order_id: 注文番号。例: ORD-1001
        """
        user_id = tool_context.state.get(USER_ID_STATE_KEY)
        if not user_id:
            return _unauthenticated()
        try:
            order = self._repository.get(user_id, order_id)
        except OrderNotFoundError:
            return _not_found(order_id)
        return {"status": "success", "order": order.to_public_dict()}

    async def cancel_order(self, order_id: str, tool_context: ToolContext) -> dict[str, Any]:
        """ログイン中のユーザーの注文をキャンセルする。実行前にユーザーの承認が求められる。

        Args:
            order_id: 注文番号。例: ORD-1001
        """
        user_id = tool_context.state.get(USER_ID_STATE_KEY)
        if not user_id:
            return _unauthenticated()
        try:
            order = self._repository.cancel(user_id, order_id)
        except OrderNotFoundError:
            return _not_found(order_id)
        except InvalidTransitionError as error:
            cancellable = sorted(status.value for status in CANCELLABLE_STATUSES)
            return error_response(
                "INVALID_STATE_TRANSITION",
                f"注文 {order_id} は現在 '{error.current.value}' のためキャンセルできません。"
                f"キャンセルできるのは {', '.join(cancellable)} の注文だけです。"
                "再試行せず、理由をユーザーに伝えてください。",
                current_status=error.current.value,
                cancellable_statuses=cancellable,
            )
        return {"status": "success", "order": order.to_public_dict()}


def build_agent(repository: InMemoryOrderRepository, model: str | BaseLlm) -> LlmAgent:
    tools = OrderTools(repository)
    return LlmAgent(
        name="order_support_agent",
        model=model,
        description="注文の検索とキャンセルを行うサポートエージェント",
        instruction=INSTRUCTION,
        tools=[
            FunctionTool(tools.search_orders),
            FunctionTool(tools.get_order),
            FunctionTool(tools.cancel_order, require_confirmation=True),
        ],
        before_model_callback=guards.stop_runaway_turn,
        before_tool_callback=[guards.enforce_tool_call_limit, guards.validate_tool_args],
        after_tool_callback=guards.finalize_tool_response,
        on_tool_error_callback=guards.handle_tool_exception,
    )


root_agent = build_agent(
    InMemoryOrderRepository(sample_orders()),
    os.environ.get("ORDER_AGENT_MODEL", DEFAULT_MODEL),
)
