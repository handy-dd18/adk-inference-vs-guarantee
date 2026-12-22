"""注文の保存先。どのメソッドも user_id が必須で、所有者を指定せずには読めない。"""

from collections.abc import Iterable
from dataclasses import replace
from datetime import date
from threading import Lock
from typing import Protocol

from .domain import (
    ALLOWED_TRANSITIONS,
    InvalidTransitionError,
    Order,
    OrderNotFoundError,
    OrderStatus,
)


class OrderRepository(Protocol):
    def search(
        self, *, user_id: str, keyword: str | None, status: OrderStatus | None, limit: int
    ) -> list[Order]: ...

    def get(self, *, user_id: str, order_id: str) -> Order: ...

    def transition(self, *, user_id: str, order_id: str, target: OrderStatus) -> Order: ...


class InMemoryOrderRepository:
    def __init__(self, orders: Iterable[Order]) -> None:
        self._orders = {order.order_id: order for order in orders}
        self._lock = Lock()

    def search(
        self, *, user_id: str, keyword: str | None, status: OrderStatus | None, limit: int
    ) -> list[Order]:
        needle = (keyword or "").casefold()
        hits = [
            order
            for order in self._orders.values()
            if order.user_id == user_id
            and (status is None or order.status == status)
            and (needle in order.item.casefold() or needle in order.order_id.casefold())
        ]
        hits.sort(key=lambda order: order.ordered_on, reverse=True)
        return hits[:limit]

    def get(self, *, user_id: str, order_id: str) -> Order:
        order = self._orders.get(order_id)
        if order is None or order.user_id != user_id:
            raise OrderNotFoundError(order_id)
        return order

    def transition(self, *, user_id: str, order_id: str, target: OrderStatus) -> Order:
        # 状態の確認と更新を同じロックの中で行う
        with self._lock:
            order = self.get(user_id=user_id, order_id=order_id)
            if target not in ALLOWED_TRANSITIONS[order.status]:
                raise InvalidTransitionError(order.status, target)
            updated = replace(order, status=target)
            self._orders[order_id] = updated
            return updated


def sample_orders() -> list[Order]:
    alice = [
        Order("A-1001", "alice", "ワイヤレスイヤホン", 12800, OrderStatus.PAID, date(2026, 12, 18)),
        Order("A-1002", "alice", "USB-C ケーブル", 1580, OrderStatus.SHIPPED, date(2026, 12, 15)),
        Order("A-1003", "alice", "デスクライト", 6400, OrderStatus.PENDING, date(2026, 12, 20)),
        Order("A-1004", "alice", "キーボード", 9800, OrderStatus.DELIVERED, date(2026, 11, 2)),
    ]
    bob = [Order("B-2001", "bob", "モニター", 32800, OrderStatus.PAID, date(2026, 12, 19))]
    return alice + bob
