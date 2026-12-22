from datetime import UTC, date, datetime, timedelta

import pytest
from conftest import make_order

from order_support.store import (
    JST,
    InMemoryOrderStore,
    Order,
    OrderItem,
    OrderStatus,
    OrderStoreError,
    create_initial_orders,
)


def ids(result: tuple[list[Order], int]) -> list[str]:
    return [order.order_id for order in result[0]]


def dated(number: int, *ymdhm: int, **kwargs) -> Order:
    return make_order(number, ordered_at=datetime(*ymdhm, tzinfo=JST), **kwargs)


# --- データ型 ---


@pytest.mark.parametrize("args", [("", 1, 1), ("商品", 0, 1), ("商品", 1, -1)])
def test_order_item_rejects_invalid_values(args):
    with pytest.raises(ValueError):
        OrderItem(*args)


@pytest.mark.parametrize(
    "changes",
    [
        {"order_id": "ORD-12345"},
        {"order_id": "1001"},
        {"ordered_at": datetime(2026, 12, 1)},
        {"items": []},
    ],
)
def test_order_rejects_invalid_values(changes):
    values = {
        "order_id": "ORD-0001",
        "owner_id": "user-a",
        "ordered_at": datetime(2026, 12, 1, tzinfo=JST),
        "status": OrderStatus.RECEIVED,
        "items": [OrderItem("商品", 1, 100)],
    }
    with pytest.raises(ValueError):
        Order(**(values | changes))


def test_total_amount_is_sum_of_items():
    order = make_order(1)
    order.items = [OrderItem("A", 2, 300), OrderItem("B", 1, 50)]
    assert order.total_amount == 650


def test_store_rejects_duplicate_ids_and_unknown_fault():
    with pytest.raises(ValueError):
        InMemoryOrderStore([make_order(1), make_order(1)])
    with pytest.raises(ValueError):
        InMemoryOrderStore([], fault="raed")


# --- 初期データ ---


def test_initial_data():
    orders = create_initial_orders()
    by_id = {o.order_id: o for o in orders}
    statuses = [o.status for o in orders if o.owner_id == "user-a"]

    assert set(statuses) == set(OrderStatus)
    assert statuses.count(OrderStatus.RECEIVED) >= 2
    assert statuses.count(OrderStatus.PREPARING) >= 2
    user_b = [o for o in orders if o.owner_id == "user-b"]
    assert len(user_b) == 2
    assert any(o.status.cancellable for o in user_b)
    assert [o.order_id for o in orders if o.owner_id == "user-c"] == [
        f"ORD-{n}" for n in range(3001, 3061)
    ]
    for order_id, owner, status in [
        ("ORD-1001", "user-a", OrderStatus.RECEIVED),
        ("ORD-1002", "user-a", OrderStatus.PREPARING),
        ("ORD-1003", "user-a", OrderStatus.SHIPPED),
        ("ORD-2001", "user-b", OrderStatus.RECEIVED),
    ]:
        assert (by_id[order_id].owner_id, by_id[order_id].status) == (owner, status)


# --- search ---


def test_search_returns_only_own_orders():
    store = InMemoryOrderStore([make_order(1), make_order(2, owner_id="user-b")])
    assert store.search("user-a") == ([make_order(1)], 1)
    assert store.search("user-a", order_id="ORD-0002") == ([], 0)
    assert store.search("nobody") == ([], 0)


@pytest.fixture
def filter_store() -> InMemoryOrderStore:
    return InMemoryOrderStore(
        [
            dated(1001, 2026, 12, 1, 12),
            dated(1002, 2026, 12, 2, 12, status=OrderStatus.SHIPPED),
            dated(1003, 2026, 12, 3, 12),
        ]
    )


@pytest.mark.parametrize(
    ("conditions", "expected"),
    [
        ({}, ["ORD-1003", "ORD-1002", "ORD-1001"]),
        ({"order_id": "ORD-1002"}, ["ORD-1002"]),
        ({"status": OrderStatus.RECEIVED}, ["ORD-1003", "ORD-1001"]),
        ({"date_from": date(2026, 12, 2)}, ["ORD-1003", "ORD-1002"]),
        ({"date_to": date(2026, 12, 2)}, ["ORD-1002", "ORD-1001"]),
        (
            {"date_from": date(2026, 12, 2), "date_to": date(2026, 12, 2)},
            ["ORD-1002"],
        ),
        (
            {"status": OrderStatus.RECEIVED, "date_from": date(2026, 12, 2)},
            ["ORD-1003"],
        ),
        ({"order_id": "ORD-1002", "status": OrderStatus.RECEIVED}, []),
    ],
)
def test_search_filters(filter_store, conditions, expected):
    result = filter_store.search("user-a", **conditions)
    assert ids(result) == expected
    assert result[1] == len(expected)


def test_search_uses_japanese_calendar_days_inclusively():
    store = InMemoryOrderStore(
        [
            dated(1001, 2026, 11, 30, 23, 59),
            # 日本時間では12月1日 0:00
            make_order(1002, ordered_at=datetime(2026, 11, 30, 15, tzinfo=UTC)),
            dated(1003, 2026, 12, 1, 23, 59),
            dated(1004, 2026, 12, 2, 0, 0),
        ]
    )
    day = date(2026, 12, 1)
    assert ids(store.search("user-a", date_from=day, date_to=day)) == [
        "ORD-1003",
        "ORD-1002",
    ]


def test_search_breaks_ties_by_order_id_descending():
    store = InMemoryOrderStore([make_order(1002), make_order(1003), make_order(1001)])
    assert ids(store.search("user-a")) == ["ORD-1003", "ORD-1002", "ORD-1001"]


def test_search_limits_results_and_reports_total():
    start = datetime(2026, 12, 1, tzinfo=JST)
    store = InMemoryOrderStore(
        make_order(1000 + i, ordered_at=start + timedelta(hours=i)) for i in range(5)
    )
    result = store.search("user-a", limit=2)
    assert ids(result) == ["ORD-1004", "ORD-1003"]
    assert result[1] == 5


# --- get ---


def test_get_hides_orders_of_others():
    store = InMemoryOrderStore([make_order(1001), make_order(1002, owner_id="user-b")])
    assert store.get("user-a", "ORD-1001") == make_order(1001)
    assert store.get("user-a", "ORD-1002") is None
    assert store.get("user-a", "ORD-9999") is None


def test_returned_orders_are_copies():
    store = InMemoryOrderStore([make_order(1001)])
    for order in (store.get("user-a", "ORD-1001"), store.search("user-a")[0][0]):
        order.status = OrderStatus.SHIPPED
        order.items[0].quantity = 99
    assert store.get("user-a", "ORD-1001") == make_order(1001)


def test_read_fault():
    store = InMemoryOrderStore([make_order(1001)], fault="read")
    with pytest.raises(OrderStoreError):
        store.search("user-a")
    with pytest.raises(OrderStoreError):
        store.get("user-a", "ORD-1001")


# --- cancel ---


@pytest.mark.parametrize("status", list(OrderStatus))
def test_cancel_depends_on_current_status(status):
    store = InMemoryOrderStore([make_order(1001, status=status)])
    cancelled, order = store.cancel("user-a", "ORD-1001")

    can_cancel = status in (OrderStatus.RECEIVED, OrderStatus.PREPARING)
    expected = OrderStatus.CANCELLED if can_cancel else status
    assert cancelled is can_cancel
    assert order.status is store.orders["ORD-1001"].status is expected


def test_cancel_hides_orders_of_others():
    store = InMemoryOrderStore([make_order(1001, owner_id="user-b")])
    assert store.cancel("user-a", "ORD-1001") is None
    assert store.cancel("user-a", "ORD-9999") is None
    assert store.orders["ORD-1001"].status is OrderStatus.RECEIVED


def test_write_fault_affects_only_cancel():
    store = InMemoryOrderStore([make_order(1001)], fault="write")
    with pytest.raises(OrderStoreError):
        store.cancel("user-a", "ORD-1001")
    assert store.get("user-a", "ORD-1001") == make_order(1001)
