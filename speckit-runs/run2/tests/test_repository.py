import asyncio
from collections import Counter
from dataclasses import FrozenInstanceError, replace
from datetime import UTC, date, datetime

import pytest

from order_support.repository import (
    JST,
    InMemoryOrderRepository,
    NotCancellableError,
    Order,
    OrderItem,
    OrderStatus,
    OrderStoreError,
)
from order_support.seed import seed_orders

ORDER = Order(
    order_id="ORD-0001",
    user_id="a",
    ordered_at=datetime(2026, 12, 1, 12, 0, tzinfo=JST),
    status=OrderStatus.PREPARING,
    items=(OrderItem("りんご", 2, 100), OrderItem("みかん", 3, 50)),
)


@pytest.mark.parametrize(
    "change",
    [
        {"order_id": "ORD-1"},
        {"order_id": "ORD-0001\n"},
        {"user_id": ""},
        {"ordered_at": datetime(2026, 12, 1)},
        {"status": "unknown"},
        {"items": ()},
    ],
)
def test_order_rejects_invalid_values(change):
    with pytest.raises(ValueError):
        replace(ORDER, **change)


@pytest.mark.parametrize("args", [("", 1, 0), ("りんご", 0, 0), ("りんご", 1, -1)])
def test_order_item_rejects_invalid_values(args):
    with pytest.raises(ValueError):
        OrderItem(*args)


def test_order_is_immutable_and_computes_total():
    assert ORDER.total == 350
    with pytest.raises(FrozenInstanceError):
        ORDER.status = OrderStatus.SHIPPED


def test_repository_rejects_unknown_fault():
    with pytest.raises(ValueError):
        InMemoryOrderRepository([], fault="slow")


def test_seed_orders():
    orders = seed_orders()
    assert len({o.order_id for o in orders}) == len(orders)
    assert Counter(o.user_id for o in orders)["user-c"] == 30
    assert {o.status for o in orders if o.user_id == "user"} == set(OrderStatus)


def make_order(number: int, **changes) -> Order:
    return replace(ORDER, order_id=f"ORD-{number:04}", **changes)


def search(repository, user_id="a", **conditions):
    defaults = {"order_id": None, "status": None, "date_from": None, "date_to": None, "limit": 100}
    orders = asyncio.run(repository.search(user_id, **(defaults | conditions)))
    return [o.order_id for o in orders]


def test_search_returns_only_own_orders():
    repository = InMemoryOrderRepository([make_order(1), make_order(2, user_id="b")])
    assert search(repository) == ["ORD-0001"]
    assert search(repository, order_id="ORD-0002") == []


def test_search_combines_conditions_with_and():
    shipped = OrderStatus.SHIPPED
    repository = InMemoryOrderRepository(
        [
            make_order(1, status=shipped),
            make_order(2),
            make_order(3, status=shipped, ordered_at=datetime(2026, 11, 1, tzinfo=JST)),
        ]
    )
    assert search(repository, status=shipped, date_from=date(2026, 12, 1)) == ["ORD-0001"]
    assert search(repository, order_id="ORD-0002", status=shipped) == []


def test_search_period_includes_both_ends_in_japan_time():
    repository = InMemoryOrderRepository(
        [
            make_order(1, ordered_at=datetime(2026, 11, 30, 14, 59, 59, tzinfo=UTC)),
            make_order(2, ordered_at=datetime(2026, 11, 30, 15, 0, tzinfo=UTC)),
            make_order(3, ordered_at=datetime(2026, 12, 2, 14, 59, 59, tzinfo=UTC)),
            make_order(4, ordered_at=datetime(2026, 12, 2, 15, 0, tzinfo=UTC)),
        ]
    )
    start, end = date(2026, 12, 1), date(2026, 12, 2)
    assert search(repository, date_from=start, date_to=end) == ["ORD-0003", "ORD-0002"]
    assert search(repository, date_from=start) == ["ORD-0004", "ORD-0003", "ORD-0002"]
    assert search(repository, date_to=end) == ["ORD-0003", "ORD-0002", "ORD-0001"]


def test_search_sorts_by_time_then_id_and_applies_limit():
    later = datetime(2026, 12, 9, tzinfo=JST)
    repository = InMemoryOrderRepository(
        [make_order(1), make_order(3), make_order(2), make_order(0, ordered_at=later)]
    )
    assert search(repository) == ["ORD-0000", "ORD-0003", "ORD-0002", "ORD-0001"]
    assert search(repository, limit=2) == ["ORD-0000", "ORD-0003"]


def test_search_raises_on_fault():
    with pytest.raises(OrderStoreError):
        search(InMemoryOrderRepository([ORDER], fault="error"))


def get(repository, order_id="ORD-0001", user_id="a"):
    return asyncio.run(repository.get(user_id, order_id))


def cancel(repository, order_id="ORD-0001", user_id="a"):
    return asyncio.run(repository.cancel(user_id, order_id))


def test_get_and_cancel_are_limited_to_owner():
    other = make_order(2, user_id="b")
    repository = InMemoryOrderRepository([ORDER, other])
    assert get(repository) == ORDER
    assert get(repository, "ORD-0002") is None
    assert get(repository, "ORD-9999") is None
    assert cancel(repository, "ORD-0002") is None
    assert cancel(repository, "ORD-9999") is None
    assert get(repository, "ORD-0002", user_id="b") == other


@pytest.mark.parametrize("status", [OrderStatus.RECEIVED, OrderStatus.PREPARING])
def test_cancel_changes_only_target(status):
    target, other = make_order(1, status=status), make_order(2)
    repository = InMemoryOrderRepository([target, other])
    cancelled = replace(target, status=OrderStatus.CANCELLED)
    assert cancel(repository) == cancelled
    assert get(repository) == cancelled
    assert get(repository, "ORD-0002") == other


@pytest.mark.parametrize(
    "status", [OrderStatus.SHIPPED, OrderStatus.DELIVERED, OrderStatus.CANCELLED]
)
def test_cancel_rejects_without_change(status):
    order = make_order(1, status=status)
    repository = InMemoryOrderRepository([order])
    with pytest.raises(NotCancellableError) as error:
        cancel(repository)
    assert error.value.status == status
    assert get(repository) == order


def test_get_and_cancel_raise_on_fault_without_change():
    repository = InMemoryOrderRepository([ORDER], fault="error")
    with pytest.raises(OrderStoreError):
        get(repository)
    with pytest.raises(OrderStoreError):
        cancel(repository)
    repository.fault = None
    assert get(repository) == ORDER
