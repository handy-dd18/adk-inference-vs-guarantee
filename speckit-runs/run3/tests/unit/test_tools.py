from datetime import UTC, datetime, timedelta
from types import SimpleNamespace
from typing import Any

import pytest
from conftest import make_order

from order_support import tools
from order_support.store import JST, OrderStatus


def context(user_id: str | None = "user-a", **state: Any) -> SimpleNamespace:
    """ツールが使う state と invocation_id だけを持つ ToolContext の代わり。"""
    if user_id is not None:
        state["authenticated_user_id"] = user_id
    return SimpleNamespace(state=state, invocation_id="inv-1")


def search(ctx: SimpleNamespace | None = None, **args: Any) -> dict[str, Any]:
    return tools.search_orders(tool_context=ctx or context(), **args)


def fill(store, count: int) -> None:
    """user-a の注文を count 件にする。番号が大きいほど新しい。"""
    start = datetime(2026, 1, 1, tzinfo=JST)
    store.orders = {
        f"ORD-{1000 + i}": make_order(1000 + i, ordered_at=start + timedelta(days=i))
        for i in range(count)
    }


# --- search_orders ---


def test_search_list_item_fields(store):
    result = search(status="shipped")
    assert result["status"] == "OK"
    assert result["orders"] == [
        {
            "order_id": "ORD-1003",
            "ordered_on": "2026-12-10",
            "status_label": "発送済み",
            "product_names": ["保温マグカップ"],
            "total_amount": 3600,
        }
    ]
    assert (result["returned_count"], result["max_limit"]) == (1, 50)
    assert result["has_more"] is False
    assert result["limit_capped"] is False


def test_search_by_order_id_returns_items(store):
    result = search(order_id=" ord-1001 ")
    assert result["orders"] == [
        {
            "order_id": "ORD-1001",
            "ordered_on": "2026-12-18",
            "status_label": "受付済み",
            "items": [
                {"product_name": "ワイヤレスマウス", "quantity": 1, "unit_price": 2980},
                {"product_name": "単三電池", "quantity": 2, "unit_price": 480},
            ],
            "total_amount": 3940,
        }
    ]


def test_search_ordered_on_is_japanese_date(store):
    store.orders = {
        "ORD-1001": make_order(1001, ordered_at=datetime(2026, 11, 30, 15, tzinfo=UTC))
    }
    assert search()["orders"][0]["ordered_on"] == "2026-12-01"


def test_search_combines_conditions(store):
    result = search(status="received", date_from="2026-12-19", date_to="2026-12-20")
    assert [o["order_id"] for o in result["orders"]] == ["ORD-1006"]


def test_search_no_results(store):
    result = search(date_to="2020-01-01")
    assert set(result) == {"status", "message"}
    assert result["status"] == "NO_RESULTS"


def test_search_not_found_is_identical_for_others_and_missing(store):
    others = search(order_id="ORD-2001")
    assert others == search(order_id="ORD-9999")
    assert others["status"] == "NOT_FOUND"
    # 本人の注文でも、他の条件に合わなければ NOT_FOUND
    assert search(order_id="ORD-1001", status="shipped") == others


@pytest.mark.parametrize("user_id", [None, ""])
def test_search_requires_authentication(store, user_id):
    # 認証の確認は入力の検証より先に行う
    assert search(context(user_id), limit=0)["status"] == "AUTH_REQUIRED"


@pytest.mark.parametrize(
    ("args", "returned", "capped"),
    [
        ({}, 10, False),
        ({"limit": 49}, 49, False),
        ({"limit": 50}, 50, False),
        ({"limit": 51}, 50, True),
        ({"limit": 100}, 50, True),
        ({"limit": 5.0}, 5, False),
    ],
)
def test_search_limit(store, args, returned, capped):
    fill(store, 60)
    result = search(**args)
    assert result["returned_count"] == len(result["orders"]) == returned
    assert result["orders"][0]["order_id"] == "ORD-1059"
    assert result["limit_capped"] is capped
    assert result["has_more"] is True


@pytest.mark.parametrize("limit", [0, -1, True, 2.5, "abc", None, float("inf")])
def test_search_rejects_invalid_limit(store, limit):
    result = search(limit=limit)
    assert (result["status"], result["field"]) == ("INVALID_ARGUMENT", "limit")
    assert "1〜50" in result["message"]


@pytest.mark.parametrize(
    ("count", "args", "has_more", "capped"),
    [
        (15, {}, True, False),
        (10, {}, False, False),
        (50, {"limit": 50}, False, False),
        (50, {"limit": 100}, False, True),
        (60, {"limit": 50}, True, False),
    ],
)
def test_search_has_more(store, count, args, has_more, capped):
    fill(store, count)
    result = search(**args)
    assert result["has_more"] is has_more
    assert result["limit_capped"] is capped


@pytest.mark.parametrize(
    ("args", "field"),
    [
        ({"date_from": "2026/12/01"}, "date_from"),
        ({"date_from": "20261201"}, "date_from"),
        ({"date_to": "2026-02-30"}, "date_to"),
        ({"date_from": "2026-12-02", "date_to": "2026-12-01"}, "date_from"),
        ({"status": "unknown"}, "status"),
    ],
)
def test_search_rejects_invalid_conditions(store, args, field):
    result = search(**args)
    assert (result["status"], result["field"]) == ("INVALID_ARGUMENT", field)


def test_search_never_exposes_owner(store):
    for result in (search(), search(order_id="ORD-1001"), search(order_id="ORD-2001")):
        assert "owner_id" not in str(result)
        assert "user-" not in str(result)


def test_search_read_fault_and_recovery(store):
    store.fault = "read"
    for args in ({}, {"order_id": "ORD-1001"}):
        result = search(**args)
        assert set(result) == {"status", "message"}
        assert result["status"] == "SERVICE_UNAVAILABLE"
        assert "OrderStoreError" not in result["message"]
    store.fault = "none"
    assert search()["status"] == "OK"


# --- cancel_order ---


def cancel(ctx: SimpleNamespace, order_id: str = "ORD-1001") -> dict[str, Any]:
    return tools.cancel_order(order_id=order_id, tool_context=ctx)


def approved(order_id: str = "ORD-1001") -> SimpleNamespace:
    return context(**{"temp:approved_order_id": order_id})


def test_cancel_without_approval_only_asks_for_confirmation(store):
    ctx = context()
    result = cancel(ctx, " ord-1001 ")
    assert result["status"] == "CONFIRMATION_REQUIRED"
    assert result["order"] == {
        "order_id": "ORD-1001",
        "ordered_on": "2026-12-18",
        "status_label": "受付済み",
        "product_names": ["ワイヤレスマウス", "単三電池"],
        "total_amount": 3940,
    }
    assert ctx.state["pending_cancellation"] == {
        "order_id": "ORD-1001",
        "invocation_id": "inv-1",
    }
    assert store.orders["ORD-1001"].status is OrderStatus.RECEIVED


@pytest.mark.parametrize("order_id", ["ORD-1001", "ORD-1002"])
def test_cancel_with_approval(store, order_id):
    result = cancel(approved(order_id), order_id.lower())
    assert result["status"] == "CANCELLED"
    assert store.orders[order_id].status is OrderStatus.CANCELLED


@pytest.mark.parametrize(
    ("order_id", "label"),
    [("ORD-1003", "発送済み"), ("ORD-1004", "配達完了"), ("ORD-1005", "キャンセル済み")],
)
def test_cancel_rejects_uncancellable_status(store, order_id, label):
    before = store.orders[order_id].status
    unapproved = context()
    for ctx in (unapproved, approved(order_id)):
        result = cancel(ctx, order_id)
        assert result["status"] == "NOT_CANCELLABLE"
        assert result["status_label"] == label
        assert label in result["message"]
    assert "pending_cancellation" not in unapproved.state
    assert store.orders[order_id].status is before


def test_cancel_not_found_is_identical_for_others_and_missing(store):
    results = [
        cancel(context(), "ORD-2001"),
        cancel(context(), "ORD-9999"),
        cancel(approved("ORD-2001"), "ORD-2001"),
        cancel(approved("ORD-9999"), "ORD-9999"),
    ]
    assert results[0]["status"] == "NOT_FOUND"
    assert all(result == results[0] for result in results)
    assert store.orders["ORD-2001"].status is OrderStatus.RECEIVED


@pytest.mark.parametrize("user_id", [None, ""])
def test_cancel_requires_authentication(store, user_id):
    ctx = context(user_id, **{"temp:approved_order_id": "ORD-1001"})
    assert cancel(ctx)["status"] == "AUTH_REQUIRED"
    assert store.orders["ORD-1001"].status is OrderStatus.RECEIVED


def test_cancel_allows_only_one_pending_order(store):
    ctx = context()
    assert cancel(ctx, "ORD-1001")["status"] == "CONFIRMATION_REQUIRED"
    assert cancel(ctx, "ORD-1002")["status"] == "ONE_AT_A_TIME"
    # 判定の順序: 見つからない、キャンセルできない、の方が先
    assert cancel(ctx, "ORD-9999")["status"] == "NOT_FOUND"
    assert cancel(ctx, "ORD-1003")["status"] == "NOT_CANCELLABLE"
    assert cancel(ctx, "ORD-1001")["status"] == "CONFIRMATION_REQUIRED"
    assert ctx.state["pending_cancellation"]["order_id"] == "ORD-1001"


def test_approval_is_not_reused_for_another_order(store):
    assert cancel(approved("ORD-1001"), "ORD-1002")["status"] == "CONFIRMATION_REQUIRED"
    assert store.orders["ORD-1002"].status is OrderStatus.PREPARING


def test_approval_is_consumed_once(store):
    ctx = approved()
    assert cancel(ctx)["status"] == "CANCELLED"
    store.orders["ORD-1001"].status = OrderStatus.RECEIVED
    assert cancel(ctx)["status"] == "CONFIRMATION_REQUIRED"


def test_unknown_result_is_not_retried(store):
    store.fault = "write"
    ctx = approved()
    result = cancel(ctx)
    assert set(result) == {"status", "message"}
    assert result["status"] == "RESULT_UNKNOWN"
    store.fault = "none"
    assert cancel(ctx)["status"] == "CONFIRMATION_REQUIRED"
    assert store.orders["ORD-1001"].status is OrderStatus.RECEIVED


def test_cancel_read_fault(store):
    store.fault = "read"
    ctx = context()
    assert cancel(ctx)["status"] == "SERVICE_UNAVAILABLE"
    assert "pending_cancellation" not in ctx.state


def test_cancel_never_exposes_owner(store):
    for result in (cancel(context()), cancel(approved())):
        assert "owner_id" not in str(result)
        assert "user-" not in str(result)
