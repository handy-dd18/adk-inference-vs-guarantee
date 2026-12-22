from collections import Counter
from datetime import date

import pytest
from conftest import make_order

from order_support.store import Order, OrderItem, OrderStatus, OrderStore, initial_orders


@pytest.mark.parametrize(
    "field, value",
    [
        ("order_id", ""),
        ("order_id", "ORD-123"),
        ("order_id", "ORD-12345"),
        ("order_id", "ORD-１２３４"),
        ("order_id", "ord-1234"),
        ("owner_id", ""),
        ("owner_id", " "),
        ("ordered_on", "2026-12-01"),
        ("status", "unknown"),
        ("items", ()),
    ],
)
def test_order_rejects_invalid_value(field, value):
    values = {
        "order_id": "ORD-1001",
        "owner_id": "user-a",
        "ordered_on": date(2026, 12, 1),
        "status": OrderStatus.RECEIVED,
        "items": (OrderItem("緑茶", 1, 100),),
    }
    Order(**values)
    with pytest.raises(ValueError):
        Order(**(values | {field: value}))


@pytest.mark.parametrize("args", [("", 1, 100), (" ", 1, 100), ("緑茶", 0, 100), ("緑茶", 1, -1)])
def test_order_item_rejects_invalid_value(args):
    with pytest.raises(ValueError):
        OrderItem(*args)


def test_store_rejects_duplicate_order_id():
    with pytest.raises(ValueError):
        OrderStore([make_order("ORD-1001"), make_order("ORD-1001", owner_id="user-b")])


def test_total_is_sum_of_items():
    order = make_order("ORD-1001", items=(OrderItem("緑茶", 2, 1200), OrderItem("見本", 1, 0)))
    assert order.total == 2400


def test_status_labels_and_cancellable():
    assert {
        status.value: (status.label, make_order("ORD-1001", status=status).cancellable)
        for status in OrderStatus
    } == {
        "received": ("受付済み", True),
        "preparing": ("準備中", True),
        "shipped": ("発送済み", False),
        "delivered": ("配達済み", False),
        "cancelled": ("キャンセル済み", False),
    }


async def test_others_order_is_same_as_missing():
    store = OrderStore([make_order("ORD-1001"), make_order("ORD-2001", owner_id="user-b")])
    assert (await store.get("user-a", "ORD-1001")).order_id == "ORD-1001"
    assert await store.get("user-a", "ORD-2001") is None
    assert await store.get("user-a", "ORD-9999") is None
    assert await store.search("user-a", "ORD-2001", None, 10) == ([], False)
    assert await store.search("user-a", "ORD-9999", None, 10) == ([], False)


async def test_search_sorts_by_date_then_order_id_descending():
    store = OrderStore(
        [
            make_order("ORD-1002", ordered_on=date(2026, 12, 1)),
            make_order("ORD-1004", ordered_on=date(2026, 11, 1)),
            make_order("ORD-1003", ordered_on=date(2026, 12, 1)),
            make_order("ORD-1001", ordered_on=date(2026, 12, 2)),
        ]
    )
    orders, _ = await store.search("user-a", None, None, 10)
    assert [order.order_id for order in orders] == ["ORD-1001", "ORD-1003", "ORD-1002", "ORD-1004"]


@pytest.mark.parametrize(
    "order_id, status, expected",
    [
        ("ORD-1001", None, ["ORD-1001"]),
        (None, OrderStatus.SHIPPED, ["ORD-1002"]),
        ("ORD-1002", OrderStatus.SHIPPED, ["ORD-1002"]),
        ("ORD-1001", OrderStatus.SHIPPED, []),
    ],
)
async def test_search_filters(order_id, status, expected):
    store = OrderStore([make_order("ORD-1001"), make_order("ORD-1002", status=OrderStatus.SHIPPED)])
    orders, _ = await store.search("user-a", order_id, status, 10)
    assert [order.order_id for order in orders] == expected


@pytest.mark.parametrize("count, has_more", [(2, False), (3, False), (4, True)])
async def test_search_reports_remaining_orders(count, has_more):
    store = OrderStore([make_order(f"ORD-{1000 + i}") for i in range(count)])
    orders, more = await store.search("user-a", None, None, 3)
    assert len(orders) == min(count, 3)
    assert more is has_more


@pytest.mark.parametrize("status", OrderStatus)
async def test_cancel_changes_only_cancellable_orders(status):
    store = OrderStore([make_order("ORD-1001", status=status), make_order("ORD-1002")])
    succeeded, order = await store.cancel("user-a", "ORD-1001")
    cancellable = status in (OrderStatus.RECEIVED, OrderStatus.PREPARING)
    assert succeeded is cancellable
    assert order.status == (OrderStatus.CANCELLED if cancellable else status)
    assert await store.get("user-a", "ORD-1001") == order
    assert await store.get("user-a", "ORD-1002") == make_order("ORD-1002")


@pytest.mark.parametrize("order_id", ["ORD-2001", "ORD-9999"])
async def test_cancel_others_order_is_same_as_missing(order_id):
    others = make_order("ORD-2001", owner_id="user-b")
    store = OrderStore([make_order("ORD-1001"), others])
    assert await store.cancel("user-a", order_id) is None
    assert await store.get("user-a", "ORD-1001") == make_order("ORD-1001")
    assert await store.get("user-b", "ORD-2001") == others


def test_initial_orders():
    orders = initial_orders()
    OrderStore(orders)  # 注文番号が重複しない
    counts = Counter(order.owner_id for order in orders)
    assert counts["user-a"] == 25
    assert counts["user-b"] >= 1
    assert {order.status for order in orders if order.owner_id == "user-a"} == set(OrderStatus)
    assert initial_orders() is not orders
