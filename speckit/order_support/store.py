"""注文データの型と、インメモリの読み書き。"""

import re
from collections.abc import Iterable
from dataclasses import dataclass, replace
from datetime import date
from enum import StrEnum


class OrderStatus(StrEnum):
    RECEIVED = "received"
    PREPARING = "preparing"
    SHIPPED = "shipped"
    DELIVERED = "delivered"
    CANCELLED = "cancelled"

    @property
    def label(self) -> str:
        return _STATUS_LABELS[self]


_STATUS_LABELS = {
    OrderStatus.RECEIVED: "受付済み",
    OrderStatus.PREPARING: "準備中",
    OrderStatus.SHIPPED: "発送済み",
    OrderStatus.DELIVERED: "配達済み",
    OrderStatus.CANCELLED: "キャンセル済み",
}


@dataclass(frozen=True)
class OrderItem:
    name: str
    quantity: int
    unit_price: int

    def __post_init__(self) -> None:
        if not self.name.strip():
            raise ValueError("商品名が空です")
        if self.quantity < 1:
            raise ValueError("数量は 1 以上にしてください")
        if self.unit_price < 0:
            raise ValueError("単価は 0 以上にしてください")


@dataclass(frozen=True)
class Order:
    order_id: str
    owner_id: str
    ordered_on: date
    status: OrderStatus
    items: tuple[OrderItem, ...]

    def __post_init__(self) -> None:
        if not re.fullmatch(r"ORD-[0-9]{4}", self.order_id):
            raise ValueError("注文番号は ORD- と 4 桁の数字にしてください")
        if not self.owner_id.strip():
            raise ValueError("所有者の利用者 ID が空です")
        if not isinstance(self.ordered_on, date):
            raise ValueError("注文日が日付ではありません")
        if not isinstance(self.status, OrderStatus):
            raise ValueError("注文の状態が不正です")
        if not self.items:
            raise ValueError("注文明細が空です")

    @property
    def total(self) -> int:
        return sum(item.quantity * item.unit_price for item in self.items)

    @property
    def cancellable(self) -> bool:
        return self.status in (OrderStatus.RECEIVED, OrderStatus.PREPARING)


class OrderStore:
    """注文をメモリに保持する。どの操作も、所有者の注文だけを対象にする。"""

    def __init__(self, orders: Iterable[Order]) -> None:
        self._orders: dict[str, Order] = {}
        for order in orders:
            if order.order_id in self._orders:
                raise ValueError("注文番号が重複しています")
            self._orders[order.order_id] = order

    async def search(
        self,
        owner_id: str,
        order_id: str | None,
        status: OrderStatus | None,
        limit: int,
    ) -> tuple[list[Order], bool]:
        """新しい順に最大 limit 件の注文と、残りの有無を返す。"""
        matches = [
            order
            for order in self._orders.values()
            if order.owner_id == owner_id
            and (order_id is None or order.order_id == order_id)
            and (status is None or order.status == status)
        ]
        matches.sort(key=lambda order: (order.ordered_on, order.order_id), reverse=True)
        return matches[:limit], len(matches) > limit

    async def get(self, owner_id: str, order_id: str) -> Order | None:
        """所有者の注文を返す。他人の注文と存在しない注文は None とする。"""
        order = self._orders.get(order_id)
        return order if order and order.owner_id == owner_id else None

    async def cancel(self, owner_id: str, order_id: str) -> tuple[bool, Order] | None:
        """キャンセルの成否と、その時点の注文を返す。見つからなければ None とする。"""
        # 状態の確認と更新の間に、ほかの処理が割り込まないよう await を挟まない。
        order = self._orders.get(order_id)
        if order is None or order.owner_id != owner_id:
            return None
        if not order.cancellable:
            return False, order
        cancelled = replace(order, status=OrderStatus.CANCELLED)
        self._orders[order_id] = cancelled
        return True, cancelled


def initial_orders() -> list[Order]:
    """架空の初期データを、呼び出すたびに新しく作って返す。"""
    received = OrderStatus.RECEIVED
    preparing = OrderStatus.PREPARING
    shipped = OrderStatus.SHIPPED
    delivered = OrderStatus.DELIVERED
    cancelled = OrderStatus.CANCELLED
    rows = [
        ("ORD-1001", "user-a", date(2026, 9, 3), delivered, [("コーヒー豆", 2, 1800)]),
        ("ORD-1002", "user-a", date(2026, 9, 8), delivered, [("マグカップ", 1, 1500)]),
        ("ORD-1003", "user-a", date(2026, 9, 15), cancelled, [("卓上ライト", 1, 4200)]),
        ("ORD-1004", "user-a", date(2026, 9, 21), delivered, [("ノート", 5, 300)]),
        ("ORD-1005", "user-a", date(2026, 9, 29), delivered, [("ボールペン", 10, 150)]),
        ("ORD-1006", "user-a", date(2026, 10, 4), delivered, [("タオル", 3, 900)]),
        ("ORD-1007", "user-a", date(2026, 10, 11), cancelled, [("傘", 1, 2500)]),
        ("ORD-1008", "user-a", date(2026, 10, 19), delivered, [("緑茶", 2, 1200)]),
        ("ORD-1009", "user-a", date(2026, 10, 27), cancelled, [("水筒", 1, 3200)]),
        ("ORD-1010", "user-a", date(2026, 11, 2), shipped, [("毛布", 1, 5800)]),
        ("ORD-1011", "user-a", date(2026, 11, 7), shipped, [("加湿器", 1, 7900)]),
        ("ORD-1012", "user-a", date(2026, 11, 12), shipped, [("紅茶", 3, 1100)]),
        ("ORD-1013", "user-a", date(2026, 11, 18), shipped, [("手袋", 1, 2400)]),
        ("ORD-1014", "user-a", date(2026, 11, 24), shipped, [("スリッパ", 2, 1600)]),
        ("ORD-1015", "user-a", date(2026, 11, 28), preparing, [("土鍋", 1, 6500)]),
        ("ORD-1016", "user-a", date(2026, 12, 1), preparing, [("はちみつ", 2, 1400)]),
        ("ORD-1017", "user-a", date(2026, 12, 3), preparing, [("カレンダー", 1, 1300)]),
        ("ORD-1018", "user-a", date(2026, 12, 6), preparing, [("手帳", 1, 2800)]),
        (
            "ORD-1019",
            "user-a",
            date(2026, 12, 8),
            preparing,
            [("コーヒー豆", 1, 1800), ("ペーパーフィルター", 2, 400)],
        ),
        ("ORD-1020", "user-a", date(2026, 12, 10), preparing, [("マフラー", 1, 3900)]),
        ("ORD-1021", "user-a", date(2026, 12, 13), received, [("置き時計", 1, 4800)]),
        ("ORD-1022", "user-a", date(2026, 12, 15), received, [("花瓶", 1, 3300)]),
        ("ORD-1023", "user-a", date(2026, 12, 17), received, [("クッション", 2, 2200)]),
        ("ORD-1024", "user-a", date(2026, 12, 20), received, [("写真立て", 3, 1000)]),
        ("ORD-1025", "user-a", date(2026, 12, 20), received, [("入浴剤", 4, 600)]),
        ("ORD-2001", "user-b", date(2026, 12, 5), preparing, [("腕時計", 1, 19800)]),
        ("ORD-2002", "user-b", date(2026, 12, 12), shipped, [("革財布", 1, 12800)]),
    ]
    return [
        Order(order_id, owner_id, ordered_on, status, tuple(OrderItem(*item) for item in items))
        for order_id, owner_id, ordered_on, status, items in rows
    ]
