"""注文ドメイン: データ、所有者境界、状態遷移。ADK にも LLM にも依存しない。"""

from dataclasses import dataclass, replace
from enum import StrEnum


class OrderStatus(StrEnum):
    PENDING = "pending"
    PAID = "paid"
    SHIPPED = "shipped"
    DELIVERED = "delivered"
    CANCELLED = "cancelled"


# キャンセルを許可する遷移元。ここにない状態からのキャンセルはすべて拒否する。
CANCELLABLE_STATUSES = frozenset({OrderStatus.PENDING, OrderStatus.PAID})


@dataclass(frozen=True)
class Order:
    order_id: str
    user_id: str
    item: str
    amount_jpy: int
    status: OrderStatus


class OrderNotFoundError(Exception):
    """注文が存在しない、または他人の注文である(呼び出し側には区別させない)。"""


class InvalidTransitionError(Exception):
    def __init__(self, current: OrderStatus) -> None:
        super().__init__(f"cannot cancel an order in status '{current}'")
        self.current = current


class OrderStore:
    """インメモリの注文ストア。全メソッドが user_id を必須とし、所有者で絞り込む。"""

    def __init__(self, orders: list[Order]) -> None:
        self._orders = {order.order_id: order for order in orders}

    def get(self, user_id: str, order_id: str) -> Order:
        order = self._orders.get(order_id)
        if order is None or order.user_id != user_id:
            raise OrderNotFoundError(order_id)
        return order

    def search(
        self, user_id: str, keyword: str = "", status: OrderStatus | None = None
    ) -> list[Order]:
        needle = keyword.strip().casefold()
        return [
            order
            for order in self._orders.values()
            if order.user_id == user_id
            and (status is None or order.status == status)
            and (needle in order.order_id.casefold() or needle in order.item.casefold())
        ]

    def cancel(self, user_id: str, order_id: str) -> Order:
        order = self.get(user_id, order_id)
        if order.status not in CANCELLABLE_STATUSES:
            raise InvalidTransitionError(order.status)
        cancelled = replace(order, status=OrderStatus.CANCELLED)
        self._orders[order_id] = cancelled
        return cancelled


def sample_store() -> OrderStore:
    return OrderStore(
        [
            Order("A-1001", "alice", "ワイヤレスイヤホン", 12800, OrderStatus.PAID),
            Order("A-1002", "alice", "USB-C ケーブル", 1500, OrderStatus.SHIPPED),
            Order("A-1003", "alice", "ノートPCスタンド", 4980, OrderStatus.PENDING),
            Order("B-2001", "bob", "メカニカルキーボード", 18000, OrderStatus.PAID),
        ]
    )
