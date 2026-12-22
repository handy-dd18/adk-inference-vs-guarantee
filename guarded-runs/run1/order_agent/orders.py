"""注文ドメイン: モデル、状態遷移ルール、インメモリリポジトリ。"""

from dataclasses import dataclass
from datetime import date
from enum import StrEnum
from typing import Any


class OrderStatus(StrEnum):
    PENDING = "pending"
    PAID = "paid"
    SHIPPED = "shipped"
    DELIVERED = "delivered"
    CANCELLED = "cancelled"


# キャンセルへ遷移できる状態。ここに無い状態からのキャンセルはすべて拒否する。
CANCELLABLE_STATUSES = frozenset({OrderStatus.PENDING, OrderStatus.PAID})


class OrderNotFoundError(Exception):
    """注文が存在しない、または要求者の所有ではない(両者は区別しない)。"""


class InvalidTransitionError(Exception):
    def __init__(self, current: OrderStatus):
        super().__init__(f"cannot cancel an order in status '{current.value}'")
        self.current = current


@dataclass
class Order:
    order_id: str
    user_id: str
    item: str
    amount_jpy: int
    status: OrderStatus
    ordered_on: date

    def to_public_dict(self) -> dict[str, Any]:
        """LLMに見せる項目だけを返す(user_idは含めない)。"""
        return {
            "order_id": self.order_id,
            "item": self.item,
            "amount_jpy": self.amount_jpy,
            "status": self.status.value,
            "ordered_on": self.ordered_on.isoformat(),
        }


class InMemoryOrderRepository:
    """すべての操作がuser_idを必須とし、所有者境界をここで強制する。"""

    def __init__(self, orders: list[Order]):
        self._orders = {order.order_id: order for order in orders}

    def get(self, user_id: str, order_id: str) -> Order:
        order = self._orders.get(order_id)
        if order is None or order.user_id != user_id:
            raise OrderNotFoundError(order_id)
        return order

    def search(self, user_id: str, status: str | None, keyword: str | None) -> list[Order]:
        """条件に合う注文を新しい順に返す。"""
        matches = [
            order
            for order in self._orders.values()
            if order.user_id == user_id
            and (status is None or order.status == status)
            and (keyword is None or keyword.casefold() in order.item.casefold())
        ]
        return sorted(matches, key=lambda order: order.ordered_on, reverse=True)

    def cancel(self, user_id: str, order_id: str) -> Order:
        order = self.get(user_id, order_id)
        if order.status not in CANCELLABLE_STATUSES:
            raise InvalidTransitionError(order.status)
        order.status = OrderStatus.CANCELLED
        return order


def sample_orders() -> list[Order]:
    return [
        Order(
            "ORD-1001", "alice", "ワイヤレスマウス", 3980, OrderStatus.PENDING, date(2026, 12, 20)
        ),
        Order("ORD-1002", "alice", "USB-Cケーブル", 1280, OrderStatus.PAID, date(2026, 12, 18)),
        Order("ORD-1003", "alice", "モニターアーム", 9800, OrderStatus.SHIPPED, date(2026, 12, 15)),
        Order("ORD-1004", "alice", "キーボード", 12800, OrderStatus.DELIVERED, date(2026, 11, 30)),
        Order("ORD-2001", "bob", "ノートPCスタンド", 4500, OrderStatus.PENDING, date(2026, 12, 21)),
    ]
