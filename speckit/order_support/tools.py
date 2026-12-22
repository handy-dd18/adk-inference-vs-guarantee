"""モデルに公開するツール。利用者は ADK セッションの利用者 ID だけで判定する。"""

import asyncio
import logging
from collections.abc import Awaitable
from typing import Any

from google.adk.tools.tool_context import ToolContext

from .confirmation import is_right_after_request
from .store import Order, OrderStatus, OrderStore

STORE_TIMEOUT_SECONDS = 5
DEFAULT_LIMIT = 10
MAX_LIMIT = 20

logger = logging.getLogger("order_support.operations")
logger.setLevel(logging.INFO)


class OrderTools:
    def __init__(self, store: OrderStore) -> None:
        self._store = store

    async def search_orders(
        self,
        tool_context: ToolContext,
        order_id: str | None = None,
        status: str | None = None,
        limit: int = DEFAULT_LIMIT,
    ) -> dict[str, Any]:
        """利用者本人の注文を、注文日の新しい順に検索する。

        条件を省くと、すべての注文が対象になる。両方の条件を指定すると、両方を満たす注文を返す。

        Args:
            order_id: 注文番号(例: ORD-1001)。番号で探すときだけ指定する。
            status: 注文の状態。received(受付済み)、preparing(準備中)、shipped(発送済み)、
                delivered(配達済み)、cancelled(キャンセル済み)のいずれか。
            limit: 表示する件数。利用者が件数を指定したときは、範囲外でもその値をそのまま渡す。

        Returns:
            status が ok なら、orders に注文の一覧、has_more に残りの有無、
            limit_applied に上限の 20 件を適用したかどうかが入る。ほかの status は失敗の理由を表す。
        """
        if not tool_context.user_id.strip():
            return _finish("search", "rejected", status="unauthenticated")
        if not isinstance(limit, int) or limit < 1:
            return _finish("search", "rejected", status="invalid_limit", min=1, max=MAX_LIMIT)
        if status is not None and status not in list(OrderStatus):
            return _finish(
                "search",
                "rejected",
                status="invalid_status",
                allowed=[value.value for value in OrderStatus],
            )
        try:
            orders, has_more = await _with_timeout(
                self._store.search(
                    tool_context.user_id,
                    None if order_id is None else _normalize(order_id),
                    None if status is None else OrderStatus(status),
                    min(limit, MAX_LIMIT),
                )
            )
        except Exception:
            return _finish("search", "error", status="unavailable")
        if not orders:
            return _finish("search", "not_found", status="not_found")
        return _finish(
            "search",
            "success",
            status="ok",
            orders=[_to_dict(order) for order in orders],
            has_more=has_more,
            limit_applied=limit > MAX_LIMIT,
        )

    async def cancel_order(self, order_id: str, tool_context: ToolContext) -> dict[str, Any]:
        """利用者本人の注文を 1 件キャンセルする。

        呼び出すと、まず注文の内容を示す確認が利用者に表示される。利用者が同意したときだけ実行される。
        対象が 1 件に決まってから、1 回の応答で 1 件だけ呼び出す。

        Args:
            order_id: キャンセルする注文の番号(例: ORD-1001)。

        Returns:
            status が cancelled のときだけ、キャンセルは完了している。
            confirmation_required は利用者の返答待ちを、ほかの status は完了していない理由を表す。
        """
        if not tool_context.user_id.strip():
            return _finish("cancel", "rejected", status="unauthenticated")
        if tool_context.tool_confirmation is None:
            return await self._request_confirmation(_normalize(order_id), tool_context)
        if not tool_context.tool_confirmation.confirmed:
            return _finish("cancel", "rejected", status="declined")
        if not is_right_after_request(tool_context.session.events, tool_context.function_call_id):
            return _finish("cancel", "rejected", status="confirmation_expired")
        return await self._cancel(_normalize(order_id), tool_context.user_id)

    async def _request_confirmation(
        self, order_id: str, tool_context: ToolContext
    ) -> dict[str, Any]:
        if _cancel_calls_in_same_response(tool_context) > 1:
            return _finish("cancel", "rejected", status="one_at_a_time")
        try:
            order = await _with_timeout(self._store.get(tool_context.user_id, order_id))
        except Exception:
            return _finish("cancel", "error", status="unavailable")
        if order is None:
            return _finish("cancel", "not_found", status="not_found")
        if not order.cancellable:
            return _not_cancellable(order)
        tool_context.request_confirmation(hint=_confirmation_text(order))
        # 確認文だけを利用者に見せるため、モデルに続きを書かせない。
        tool_context.actions.skip_summarization = True
        return {"status": "confirmation_required"}

    async def _cancel(self, order_id: str, user_id: str) -> dict[str, Any]:
        try:
            result = await _with_timeout(self._store.cancel(user_id, order_id))
        except Exception:
            return _finish("cancel", "unknown", status="outcome_unknown")
        if result is None:
            return _finish("cancel", "not_found", status="not_found")
        succeeded, order = result
        if not succeeded:
            return _not_cancellable(order)
        return _finish("cancel", "success", status="cancelled", order_id=order.order_id)


async def _with_timeout[T](operation: Awaitable[T]) -> T:
    return await asyncio.wait_for(operation, timeout=STORE_TIMEOUT_SECONDS)


def _finish(operation: str, outcome: str, **result: Any) -> dict[str, Any]:
    """操作と結果の区分だけを記録し、モデルに渡す結果を返す。"""
    logger.info("operation=%s result=%s", operation, outcome)
    return result


def _not_cancellable(order: Order) -> dict[str, Any]:
    return _finish(
        "cancel", "rejected", status="not_cancellable", current_status=order.status.label
    )


def _cancel_calls_in_same_response(tool_context: ToolContext) -> int:
    for event in reversed(tool_context.session.events):
        calls = event.get_function_calls()
        if any(call.id == tool_context.function_call_id for call in calls):
            return sum(call.name == "cancel_order" for call in calls)
    return 0


def _confirmation_text(order: Order) -> str:
    items = "、".join(f"{item.name} × {item.quantity}" for item in order.items)
    return (
        "次の注文をキャンセルします。よろしいですか?\n"
        f"注文番号: {order.order_id}\n"
        f"商品: {items}\n"
        f"合計金額: {order.total:,}円\n"
        "キャンセルする場合は「はい」と返信してください。"
    )


def _normalize(order_id: str) -> str:
    return order_id.strip().upper()


def _to_dict(order: Order) -> dict[str, Any]:
    return {
        "order_id": order.order_id,
        "ordered_on": order.ordered_on.isoformat(),
        "status": order.status.label,
        "items": [{"name": item.name, "quantity": item.quantity} for item in order.items],
        "total": order.total,
    }
