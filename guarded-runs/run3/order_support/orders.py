"""注文ドメイン。ADK には依存しない。"""

from datetime import date
from enum import StrEnum

from pydantic import BaseModel


class OrderStatus(StrEnum):
    PENDING = "pending"
    PAID = "paid"
    SHIPPED = "shipped"
    DELIVERED = "delivered"
    CANCELLED = "cancelled"


# ここに無い状態からのキャンセルはすべて不正な遷移として扱う。
CANCELLABLE_STATUSES = frozenset({OrderStatus.PENDING, OrderStatus.PAID})


class Order(BaseModel):
    order_id: str
    user_id: str
    item: str
    amount_jpy: int
    ordered_on: date
    status: OrderStatus


class OrderError(Exception):
    """メッセージを LLM にそのまま見せてよい、想定済みの失敗。"""

    error_type = "order_error"


class AuthenticationRequiredError(OrderError):
    error_type = "authentication_required"


class OrderNotFoundError(OrderError):
    error_type = "order_not_found"


class InvalidTransitionError(OrderError):
    error_type = "invalid_state_transition"


class InMemoryOrderStore:
    def __init__(self, orders: list[Order]) -> None:
        self._orders = {o.order_id: o.model_copy() for o in orders}

    def search(
        self, user_id: str, *, query: str | None, status: OrderStatus | None, limit: int
    ) -> tuple[list[Order], int]:
        """本人の注文を新しい順に最大 limit 件と、条件に合う総件数を返す。"""
        needle = (query or "").casefold()
        hits = [
            o
            for o in self._orders.values()
            if o.user_id == user_id
            and (status is None or o.status == status)
            and (needle in o.order_id.casefold() or needle in o.item.casefold())
        ]
        hits.sort(key=lambda o: (o.ordered_on, o.order_id), reverse=True)
        return [o.model_copy() for o in hits[:limit]], len(hits)

    def cancel(self, user_id: str, order_id: str) -> Order:
        order = self._orders.get(order_id)
        # 他人の注文と存在しない注文を区別できる情報は返さない。
        if order is None or order.user_id != user_id:
            raise OrderNotFoundError(f"注文 {order_id} は見つかりません。")
        if order.status not in CANCELLABLE_STATUSES:
            allowed = ", ".join(sorted(CANCELLABLE_STATUSES))
            raise InvalidTransitionError(
                f"注文 {order_id} は状態が {order.status} のためキャンセルできません。"
                f"キャンセル可能な状態: {allowed}。"
            )
        order.status = OrderStatus.CANCELLED
        return order.model_copy()


def sample_orders() -> list[Order]:
    rows = [
        ("A-1001", "alice", "ワイヤレスイヤホン", 12800, "2026-12-20", OrderStatus.PAID),
        ("A-1002", "alice", "USB-Cケーブル", 1500, "2026-12-18", OrderStatus.SHIPPED),
        ("A-1003", "alice", "ノートPCスタンド", 4980, "2026-11-30", OrderStatus.DELIVERED),
        ("A-1004", "alice", "マウス", 3200, "2026-12-21", OrderStatus.PENDING),
        ("B-2001", "bob", "機械式キーボード", 18900, "2026-12-19", OrderStatus.PAID),
    ]
    return [
        Order(
            order_id=order_id,
            user_id=user_id,
            item=item,
            amount_jpy=amount,
            ordered_on=date.fromisoformat(day),
            status=status,
        )
        for order_id, user_id, item, amount, day, status in rows
    ]
