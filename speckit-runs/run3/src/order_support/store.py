"""注文のデータ型と、プロセス内のメモリに保持する注文ストア。"""

import os
import re
from collections.abc import Iterable
from copy import deepcopy
from dataclasses import dataclass
from datetime import date, datetime, timedelta
from enum import StrEnum
from zoneinfo import ZoneInfo

JST = ZoneInfo("Asia/Tokyo")

_FAULTS = ("none", "read", "write")


class OrderStoreError(Exception):
    """注文データの基盤の障害。"""


class OrderStatus(StrEnum):
    """注文の状態。"""

    RECEIVED = "received"
    PREPARING = "preparing"
    SHIPPED = "shipped"
    DELIVERED = "delivered"
    CANCELLED = "cancelled"

    @property
    def label(self) -> str:
        """利用者に示す表示名。"""
        return _STATUS_LABELS[self]

    @property
    def cancellable(self) -> bool:
        """この状態の注文をキャンセルできるか。"""
        return self in (OrderStatus.RECEIVED, OrderStatus.PREPARING)


_STATUS_LABELS = {
    OrderStatus.RECEIVED: "受付済み",
    OrderStatus.PREPARING: "準備中",
    OrderStatus.SHIPPED: "発送済み",
    OrderStatus.DELIVERED: "配達完了",
    OrderStatus.CANCELLED: "キャンセル済み",
}


@dataclass
class OrderItem:
    """注文明細。単価は円。"""

    product_name: str
    quantity: int
    unit_price: int

    def __post_init__(self) -> None:
        if not self.product_name:
            raise ValueError("product_name は空にできません")
        if self.quantity < 1:
            raise ValueError("quantity は1以上にしてください")
        if self.unit_price < 0:
            raise ValueError("unit_price は0以上にしてください")


@dataclass
class Order:
    """注文。owner_id はモデルにも応答にも渡さない。"""

    order_id: str
    owner_id: str
    ordered_at: datetime
    status: OrderStatus
    items: list[OrderItem]

    def __post_init__(self) -> None:
        if not re.fullmatch(r"ORD-[0-9]{4}", self.order_id):
            raise ValueError("order_id は ORD- と4桁の数字にしてください")
        if self.ordered_at.utcoffset() is None:
            raise ValueError("ordered_at にはタイムゾーンが必要です")
        if not self.items:
            raise ValueError("items は1件以上必要です")

    @property
    def ordered_on(self) -> date:
        """日本時間の注文日。"""
        return self.ordered_at.astimezone(JST).date()

    @property
    def total_amount(self) -> int:
        """合計金額（円）。"""
        return sum(item.quantity * item.unit_price for item in self.items)


class InMemoryOrderStore:
    """注文をメモリに保持するストア。fault で基盤の障害を再現する。"""

    def __init__(self, orders: Iterable[Order], fault: str = "none") -> None:
        if fault not in _FAULTS:
            raise ValueError(f"fault は {', '.join(_FAULTS)} のいずれかです")
        self.fault = fault
        self.orders: dict[str, Order] = {}
        for order in orders:
            if order.order_id in self.orders:
                raise ValueError("order_id が重複しています")
            self.orders[order.order_id] = order

    def search(
        self,
        owner_id: str,
        order_id: str | None = None,
        status: OrderStatus | None = None,
        date_from: date | None = None,
        date_to: date | None = None,
        limit: int = 10,
    ) -> tuple[list[Order], int]:
        """本人の注文を新しい順に最大 limit 件と、該当総数を返す。

        期間は日本時間の暦日で判定し、両端の日を含む。
        """
        self._raise_if_fault("read")
        matched = [
            order
            for order in self.orders.values()
            if order.owner_id == owner_id
            and (order_id is None or order.order_id == order_id)
            and (status is None or order.status == status)
            and (date_from is None or order.ordered_on >= date_from)
            and (date_to is None or order.ordered_on <= date_to)
        ]
        matched.sort(key=lambda o: (o.ordered_at, o.order_id), reverse=True)
        return deepcopy(matched[:limit]), len(matched)

    def get(self, owner_id: str, order_id: str) -> Order | None:
        """本人の注文を返す。他人の注文と存在しない注文は区別せず None を返す。"""
        self._raise_if_fault("read")
        return deepcopy(self._find(owner_id, order_id))

    def cancel(self, owner_id: str, order_id: str) -> tuple[bool, Order] | None:
        """実行時点の所有者と状態で可否を判定し、可能ならキャンセルする。

        キャンセルしたかどうかと、処理後の注文を返す。他人の注文と存在しない注文は
        区別せず None を返す。
        """
        self._raise_if_fault("write")
        order = self._find(owner_id, order_id)
        if order is None:
            return None
        cancellable = order.status.cancellable
        if cancellable:
            order.status = OrderStatus.CANCELLED
        return cancellable, deepcopy(order)

    def _find(self, owner_id: str, order_id: str) -> Order | None:
        order = self.orders.get(order_id)
        return order if order and order.owner_id == owner_id else None

    def _raise_if_fault(self, operation: str) -> None:
        if self.fault == operation:
            raise OrderStoreError(f"{operation} fault")


def create_initial_orders() -> list[Order]:
    """架空の初期データを作る。"""

    def order(
        number: int,
        owner_id: str,
        ordered_at: datetime,
        status: OrderStatus,
        *items: OrderItem,
    ) -> Order:
        return Order(f"ORD-{number}", owner_id, ordered_at, status, list(items))

    def at(month: int, day: int, hour: int) -> datetime:
        return datetime(2026, month, day, hour, tzinfo=JST)

    orders = [
        order(1001, "user-a", at(12, 18, 10), OrderStatus.RECEIVED,
              OrderItem("ワイヤレスマウス", 1, 2980), OrderItem("単三電池", 2, 480)),
        order(1002, "user-a", at(12, 15, 14), OrderStatus.PREPARING,
              OrderItem("卓上ライト", 1, 4500)),
        order(1003, "user-a", at(12, 10, 9), OrderStatus.SHIPPED,
              OrderItem("保温マグカップ", 2, 1800)),
        order(1004, "user-a", at(11, 25, 20), OrderStatus.DELIVERED,
              OrderItem("ノート5冊セット", 3, 650)),
        order(1005, "user-a", at(11, 12, 8), OrderStatus.CANCELLED,
              OrderItem("折りたたみ傘", 1, 2400)),
        order(1006, "user-a", at(12, 20, 11), OrderStatus.RECEIVED,
              OrderItem("キーボード", 1, 7800)),
        order(1007, "user-a", at(12, 19, 16), OrderStatus.PREPARING,
              OrderItem("マウスパッド", 1, 1200), OrderItem("USBケーブル", 2, 900)),
        order(2001, "user-b", at(12, 17, 13), OrderStatus.RECEIVED,
              OrderItem("ヘッドホン", 1, 12800)),
        order(2002, "user-b", at(11, 20, 18), OrderStatus.DELIVERED,
              OrderItem("本棚", 1, 9800)),
    ]
    orders += [
        order(3000 + i, "user-c", at(10, 1, 12) + timedelta(days=i),
              OrderStatus.DELIVERED, OrderItem("コピー用紙", 1, 1000 + i * 10))
        for i in range(1, 61)
    ]
    return orders


order_store = InMemoryOrderStore(
    create_initial_orders(), os.environ.get("ORDER_STORE_FAULT", "none")
)
