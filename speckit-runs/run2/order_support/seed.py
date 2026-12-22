"""架空の初期データ。"""

from datetime import datetime, timedelta

from .repository import JST, Order, OrderItem, OrderStatus


def _order(
    order_id: str,
    user_id: str,
    ordered_at: datetime,
    status: OrderStatus,
    *items: tuple[str, int, int],
) -> Order:
    return Order(
        order_id=order_id,
        user_id=user_id,
        ordered_at=ordered_at,
        status=status,
        items=tuple(OrderItem(*item) for item in items),
    )


def seed_orders() -> list[Order]:
    s = OrderStatus
    orders = [
        # ORD-1001、1002、1003 は、それぞれ別のキャンセルの評価ケースが使う
        _order("ORD-1001", "user", datetime(2026, 12, 20, 10, 0, tzinfo=JST), s.PREPARING,
               ("コーヒー豆 200g", 2, 1200)),
        _order("ORD-1002", "user", datetime(2026, 12, 18, 9, 30, tzinfo=JST), s.RECEIVED,
               ("マグカップ", 1, 1800), ("ペーパーフィルター", 3, 400)),
        _order("ORD-1003", "user", datetime(2026, 12, 15, 21, 15, tzinfo=JST), s.PREPARING,
               ("卓上ライト", 1, 4980)),
        _order("ORD-1004", "user", datetime(2026, 12, 10, 14, 0, tzinfo=JST), s.SHIPPED,
               ("ノート 5 冊組", 2, 750)),
        _order("ORD-1005", "user", datetime(2026, 11, 25, 8, 45, tzinfo=JST), s.DELIVERED,
               ("電気ケトル", 1, 5600)),
        _order("ORD-1006", "user", datetime(2026, 11, 12, 19, 20, tzinfo=JST), s.CANCELLED,
               ("ブランケット", 1, 3200)),
        _order("ORD-1007", "user", datetime(2026, 10, 30, 12, 0, tzinfo=JST), s.RECEIVED,
               ("万年筆", 1, 8800)),
        _order("ORD-2001", "user-b", datetime(2026, 12, 19, 11, 0, tzinfo=JST), s.PREPARING,
               ("折りたたみ傘", 1, 2900)),
        _order("ORD-2002", "user-b", datetime(2026, 12, 5, 16, 30, tzinfo=JST), s.SHIPPED,
               ("デスクマット", 1, 2400)),
        _order("ORD-2003", "user-b", datetime(2026, 11, 8, 13, 10, tzinfo=JST), s.DELIVERED,
               ("観葉植物", 1, 3600)),
    ]
    statuses = list(OrderStatus)
    first_day = datetime(2026, 11, 1, 12, 0, tzinfo=JST)
    orders += [
        _order(f"ORD-{3001 + i}", "user-c", first_day + timedelta(days=i),
               statuses[i % len(statuses)], ("付箋セット", i % 3 + 1, 350))
        for i in range(30)
    ]
    return orders
