"""注文と状態遷移の定義。ADK には依存しない。"""

from dataclasses import dataclass
from datetime import date
from enum import StrEnum


class OrderStatus(StrEnum):
    PENDING = "pending"
    PAID = "paid"
    SHIPPED = "shipped"
    DELIVERED = "delivered"
    CANCELLED = "cancelled"


# ここに無い遷移はすべて不正。キャンセルできるのは発送前だけ。
ALLOWED_TRANSITIONS: dict[OrderStatus, frozenset[OrderStatus]] = {
    OrderStatus.PENDING: frozenset({OrderStatus.PAID, OrderStatus.CANCELLED}),
    OrderStatus.PAID: frozenset({OrderStatus.SHIPPED, OrderStatus.CANCELLED}),
    OrderStatus.SHIPPED: frozenset({OrderStatus.DELIVERED}),
    OrderStatus.DELIVERED: frozenset(),
    OrderStatus.CANCELLED: frozenset(),
}


@dataclass(frozen=True)
class Order:
    order_id: str
    user_id: str
    item: str
    amount_yen: int
    status: OrderStatus
    ordered_on: date


class OrderNotFoundError(Exception):
    """注文が無い、または本人の注文ではない。呼び出し側では区別しない。"""


class InvalidTransitionError(Exception):
    def __init__(self, current: OrderStatus, target: OrderStatus) -> None:
        super().__init__(f"{current} -> {target}")
        self.current = current
        self.target = target


class BackendUnavailableError(Exception):
    """注文データの保存先に接続できない。"""
