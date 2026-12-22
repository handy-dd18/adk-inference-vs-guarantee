"""注文のデータの型と、インメモリの保存。"""

import asyncio
import re
from collections.abc import Iterable
from dataclasses import dataclass, replace
from datetime import date, datetime, timedelta, timezone
from enum import StrEnum
from typing import Literal

JST = timezone(timedelta(hours=9))


class OrderStatus(StrEnum):
    RECEIVED = "received"
    PREPARING = "preparing"
    SHIPPED = "shipped"
    DELIVERED = "delivered"
    CANCELLED = "cancelled"


CANCELLABLE_STATUSES = frozenset({OrderStatus.RECEIVED, OrderStatus.PREPARING})


@dataclass(frozen=True)
class OrderItem:
    name: str
    quantity: int
    unit_price: int

    def __post_init__(self) -> None:
        if not self.name:
            raise ValueError("商品名は空にできない")
        if self.quantity < 1:
            raise ValueError("数量は 1 以上とする")
        if self.unit_price < 0:
            raise ValueError("単価は 0 以上とする")


@dataclass(frozen=True)
class Order:
    order_id: str
    user_id: str
    ordered_at: datetime
    status: OrderStatus
    items: tuple[OrderItem, ...]

    def __post_init__(self) -> None:
        if not re.fullmatch(r"ORD-[0-9]{4}", self.order_id):
            raise ValueError("注文番号は ORD- と 4 桁の数字とする")
        if not self.user_id:
            raise ValueError("所有者は空にできない")
        if self.ordered_at.utcoffset() is None:
            raise ValueError("注文日時にはタイムゾーンが必要")
        if not isinstance(self.status, OrderStatus):
            raise ValueError("状態は OrderStatus とする")
        if not self.items:
            raise ValueError("明細は 1 件以上必要")

    @property
    def total(self) -> int:
        return sum(item.quantity * item.unit_price for item in self.items)


class OrderStoreError(Exception):
    """注文データの基盤の障害。"""


class NotCancellableError(Exception):
    """キャンセルできない状態の注文。"""

    def __init__(self, status: OrderStatus) -> None:
        super().__init__(status)
        self.status = status


class InMemoryOrderRepository:
    def __init__(
        self, orders: Iterable[Order], fault: Literal["error", "hang"] | None = None
    ) -> None:
        if fault not in (None, "error", "hang"):
            raise ValueError("fault は error または hang とする")
        self._orders = {order.order_id: order for order in orders}
        self.fault = fault

    async def _apply_fault(self) -> None:
        if self.fault == "error":
            raise OrderStoreError("注入された障害")
        if self.fault == "hang":
            await asyncio.Event().wait()

    async def search(
        self,
        user_id: str,
        *,
        order_id: str | None,
        status: OrderStatus | None,
        date_from: date | None,
        date_to: date | None,
        limit: int,
    ) -> list[Order]:
        await self._apply_fault()

        def matches(order: Order) -> bool:
            ordered_on = order.ordered_at.astimezone(JST).date()
            return (
                order.user_id == user_id
                and (order_id is None or order.order_id == order_id)
                and (status is None or order.status == status)
                and (date_from is None or ordered_on >= date_from)
                and (date_to is None or ordered_on <= date_to)
            )

        found = [order for order in self._orders.values() if matches(order)]
        found.sort(key=lambda order: (order.ordered_at, order.order_id), reverse=True)
        return found[:limit]

    async def get(self, user_id: str, order_id: str) -> Order | None:
        await self._apply_fault()
        return self._find(user_id, order_id)

    async def cancel(self, user_id: str, order_id: str) -> Order | None:
        await self._apply_fault()
        # 確認と更新の間に状態の変更が割り込まないよう、以降では await しない
        order = self._find(user_id, order_id)
        if order is None:
            return None
        if order.status not in CANCELLABLE_STATUSES:
            raise NotCancellableError(order.status)
        cancelled = replace(order, status=OrderStatus.CANCELLED)
        self._orders[order_id] = cancelled
        return cancelled

    def _find(self, user_id: str, order_id: str) -> Order | None:
        order = self._orders.get(order_id)
        return order if order and order.user_id == user_id else None
