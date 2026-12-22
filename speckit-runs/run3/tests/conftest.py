from datetime import datetime

import pytest

from order_support.store import (
    JST,
    InMemoryOrderStore,
    Order,
    OrderItem,
    OrderStatus,
    create_initial_orders,
)


def make_order(
    number: int,
    owner_id: str = "user-a",
    ordered_at: datetime = datetime(2026, 12, 1, 12, tzinfo=JST),
    status: OrderStatus = OrderStatus.RECEIVED,
) -> Order:
    return Order(
        f"ORD-{number:04}",
        owner_id,
        ordered_at,
        status,
        [OrderItem("テスト商品", 2, 500)],
    )


@pytest.fixture
def store(monkeypatch: pytest.MonkeyPatch) -> InMemoryOrderStore:
    """初期データを持つ新しいストアを作り、ツールの参照先を差し替える。"""
    from order_support import tools

    new_store = InMemoryOrderStore(create_initial_orders())
    monkeypatch.setattr(tools, "order_store", new_store)
    return new_store
