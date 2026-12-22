import asyncio
import json
from datetime import datetime, timedelta
from types import SimpleNamespace

import pytest
from google.genai import types

from order_support import tools
from order_support.repository import (
    JST,
    InMemoryOrderRepository,
    Order,
    OrderItem,
    OrderStatus,
)


def make_order(number: int, user_id: str = "a", status=OrderStatus.PREPARING) -> Order:
    return Order(
        order_id=f"ORD-{number:04}",
        user_id=user_id,
        ordered_at=datetime(2026, 12, 1, tzinfo=JST) + timedelta(minutes=number),
        status=status,
        items=(OrderItem("りんご", 2, 100),),
    )


def make_context(user_id: str = "a", text: str = "", turn: int = 1, state: dict | None = None):
    return SimpleNamespace(
        user_id=user_id,
        user_content=types.Content(role="user", parts=[types.Part(text=text)]),
        state={"turn": turn} | (state or {}),
    )


class SpyRepository(InMemoryOrderRepository):
    """呼び出された操作の名前を記録する。"""

    def __init__(self, orders, fault=None):
        super().__init__(orders, fault)
        self.calls = []

    async def search(self, *args, **kwargs):
        self.calls.append("search")
        return await super().search(*args, **kwargs)

    async def get(self, *args):
        self.calls.append("get")
        return await super().get(*args)

    async def cancel(self, *args):
        self.calls.append("cancel")
        return await super().cancel(*args)

    def status_of(self, number: int) -> OrderStatus:
        return self._orders[f"ORD-{number:04}"].status


@pytest.fixture
def use_repository(monkeypatch):
    monkeypatch.setattr(tools, "STORE_TIMEOUT_SECONDS", 0.01)

    def use(orders, fault=None) -> SpyRepository:
        repository = SpyRepository(orders, fault)
        monkeypatch.setattr(tools, "repository", repository)
        return repository

    return use


def search(context=None, **conditions):
    return asyncio.run(tools.search_orders(context or make_context(), **conditions))


def test_search_returns_order_details(use_repository):
    use_repository([make_order(1), make_order(2, "b")])
    result = search(date_from="2026-12-01")
    assert result == {
        "status": "ok",
        "orders": [
            {
                "order_id": "ORD-0001",
                "ordered_on": "2026-12-01",
                "order_status": "準備中",
                "items": [{"name": "りんご", "quantity": 2, "unit_price": 100}],
                "total": 200,
            }
        ],
        "has_more": False,
        "limit_capped": False,
        "max_limit": 20,
        "date_from": "2026-12-01",
        "date_to": None,
    }


def test_search_normalizes_order_id_and_filters_status(use_repository):
    use_repository([make_order(1), make_order(2, status=OrderStatus.SHIPPED)])
    assert search(order_id=" ｏｒｄ－0001 ")["orders"][0]["order_id"] == "ORD-0001"
    assert [o["order_id"] for o in search(status="shipped")["orders"]] == ["ORD-0002"]


@pytest.mark.parametrize(
    ("limit", "count", "capped"),
    [(None, 10, False), (1, 1, False), (10, 10, False), (20, 20, False), (21, 20, True), (50, 20, True)],
)
def test_search_limit(use_repository, limit, count, capped):
    use_repository([make_order(i) for i in range(30)])
    result = search() if limit is None else search(limit=limit)
    assert len(result["orders"]) == count
    assert result["orders"][0]["order_id"] == "ORD-0029"
    assert result["limit_capped"] is capped
    assert result["has_more"] is True


def test_search_has_no_more_when_exactly_at_limit(use_repository):
    use_repository([make_order(i) for i in range(20)])
    result = search(limit=20)
    assert len(result["orders"]) == 20
    assert result["has_more"] is False


@pytest.mark.parametrize(
    ("conditions", "reason"),
    [
        ({"limit": 0}, "limit_too_small"),
        ({"limit": -1}, "limit_too_small"),
        ({"date_from": "2026-02-30"}, "invalid_date"),
        ({"date_to": "20261201"}, "invalid_date"),
        ({"date_to": "先月"}, "invalid_date"),
        ({"date_from": "2026-12-02", "date_to": "2026-12-01"}, "invalid_period"),
        ({"status": "lost"}, "invalid_status"),
    ],
)
def test_search_rejects_invalid_request_without_store_access(use_repository, conditions, reason):
    repository = use_repository([make_order(1)])
    assert search(**conditions) == {"status": "invalid_request", "reason": reason}
    assert repository.calls == []


def test_search_does_not_distinguish_other_users_order(use_repository):
    use_repository([make_order(1), make_order(2, "b")])
    others = search(order_id="ORD-0002")
    assert others == search(order_id="ORD-9999")
    assert others == {"status": "not_found", "date_from": None, "date_to": None}


def test_search_requires_user_before_other_validation(use_repository):
    repository = use_repository([make_order(1)])
    assert search(make_context(user_id=""), limit=0) == {"status": "unauthenticated"}
    assert repository.calls == []


@pytest.mark.parametrize("fault", ["error", "hang"])
def test_search_reports_outage_without_details(use_repository, fault):
    use_repository([make_order(1)], fault)
    assert search() == {"status": "unavailable"}


def test_search_result_excludes_owner(use_repository):
    use_repository([make_order(1, "secret-owner")])
    result = search(make_context(user_id="secret-owner"))
    assert result["status"] == "ok"
    assert "secret-owner" not in json.dumps(result)


NOT_CANCELLABLE = [
    (OrderStatus.SHIPPED, "発送済み"),
    (OrderStatus.DELIVERED, "配達済み"),
    (OrderStatus.CANCELLED, "キャンセル済み"),
]


def prepare(context, order_id="ORD-0001"):
    return asyncio.run(tools.prepare_cancellation(order_id, context))


def execute(context, order_id="ORD-0001"):
    return asyncio.run(tools.execute_cancellation(order_id, context))


def consent_context(text="はい", turn=2, prepared_turn=1, order_id="ORD-0001", user_id="a"):
    pending = {"order_id": order_id, "turn": prepared_turn}
    return make_context(user_id, text, turn, {"pending_cancellation": pending})


@pytest.mark.parametrize(
    "text",
    [
        "はい",
        "はい。",
        " は い ！",
        "ええ",
        "うん",
        "OK",
        "ｏｋ",
        "同意します",
        "お願いします",
        "はい、お願いします。",
        "キャンセルして",
        "キャンセルしてください",
        "ｷｬﾝｾﾙします",
        "ORD-0001をキャンセルしてください",
        "はい、ord-0001 のキャンセルします",
    ],
)
def test_consent_is_accepted(text):
    assert tools._is_consent(text, "ORD-0001")


@pytest.mark.parametrize(
    "text",
    [
        "",
        "。",
        "はい、でもやっぱりやめて",
        "たぶん",
        "はい？",
        "はい?",
        "いいえ",
        "やめて",
        "キャンセルしないで",
        "ORD-0001",
        "ORD-0001を",
        "はい、ORD-0002をキャンセルして",
        "ORD-0001とORD-0002をキャンセルして",
    ],
)
def test_consent_is_rejected(text):
    assert not tools._is_consent(text, "ORD-0001")


def test_prepare_shows_order_without_changing_it(use_repository):
    repository = use_repository([make_order(1)])
    context = make_context(turn=3)
    result = prepare(context, " ord-0001 ")
    assert result["status"] == "confirmation_required"
    assert result["order"]["order_id"] == "ORD-0001"
    assert result["order"]["total"] == 200
    assert context.state["pending_cancellation"] == {"order_id": "ORD-0001", "turn": 3}
    assert repository.status_of(1) == OrderStatus.PREPARING


def test_prepare_does_not_distinguish_other_users_order(use_repository):
    use_repository([make_order(2, "b")])
    context = make_context()
    assert prepare(context, "ORD-0002") == prepare(context, "ORD-9999") == {"status": "not_found"}
    assert "pending_cancellation" not in context.state


@pytest.mark.parametrize(("status", "label"), NOT_CANCELLABLE)
def test_prepare_rejects_not_cancellable(use_repository, status, label):
    use_repository([make_order(1, status=status)])
    context = make_context()
    assert prepare(context) == {"status": "not_cancellable", "order_status": label}
    assert "pending_cancellation" not in context.state


def test_prepare_keeps_only_one_order_when_called_in_parallel(use_repository):
    use_repository([make_order(1), make_order(2)])
    context = make_context()

    async def prepare_both():
        return await asyncio.gather(
            tools.prepare_cancellation("ORD-0001", context),
            tools.prepare_cancellation("ORD-0002", context),
        )

    first, second = asyncio.run(prepare_both())
    assert first["status"] == "confirmation_required"
    assert second == {"status": "one_at_a_time"}
    assert context.state["pending_cancellation"]["order_id"] == "ORD-0001"


def test_prepare_replaces_confirmation_from_earlier_turn(use_repository):
    use_repository([make_order(1), make_order(2)])
    context = consent_context(text="やっぱり ORD-0002 をキャンセルして")
    assert prepare(context, "ORD-0002")["status"] == "confirmation_required"
    assert context.state["pending_cancellation"] == {"order_id": "ORD-0002", "turn": 2}


@pytest.mark.parametrize("fault", ["error", "hang"])
def test_prepare_reports_outage(use_repository, fault):
    use_repository([make_order(1)], fault)
    context = make_context()
    assert prepare(context) == {"status": "unavailable"}
    assert "pending_cancellation" not in context.state


def test_execute_cancels_once_with_consent(use_repository):
    repository = use_repository([make_order(1), make_order(2)])
    context = consent_context()
    result = execute(context)
    assert result["status"] == "cancelled"
    assert result["order"]["order_status"] == "キャンセル済み"
    assert repository.status_of(1) == OrderStatus.CANCELLED
    assert repository.status_of(2) == OrderStatus.PREPARING
    assert execute(context) == {"status": "confirmation_required"}
    assert repository.calls == ["cancel"]


@pytest.mark.parametrize(
    ("context", "order_id"),
    [
        (make_context(text="はい", turn=2), "ORD-0001"),
        (consent_context(turn=1), "ORD-0001"),
        (consent_context(turn=3), "ORD-0001"),
        (consent_context(), "ORD-0002"),
        (consent_context(text="やめておきます"), "ORD-0001"),
    ],
    ids=["no_confirmation", "same_turn", "stale", "different_order", "no_consent"],
)
def test_execute_requires_valid_consent(use_repository, context, order_id):
    repository = use_repository([make_order(1), make_order(2)])
    assert execute(context, order_id) == {"status": "confirmation_required"}
    assert context.state.get("pending_cancellation") is None
    assert repository.calls == []


@pytest.mark.parametrize(("status", "label"), NOT_CANCELLABLE)
def test_execute_rechecks_status(use_repository, status, label):
    repository = use_repository([make_order(1, status=status)])
    assert execute(consent_context()) == {"status": "not_cancellable", "order_status": label}
    assert repository.status_of(1) == status


def test_execute_does_not_distinguish_other_users_order(use_repository):
    repository = use_repository([make_order(2, "b")])
    others = execute(consent_context(order_id="ORD-0002"), "ORD-0002")
    missing = execute(consent_context(order_id="ORD-9999"), "ORD-9999")
    assert others == missing == {"status": "not_found"}
    assert repository.status_of(2) == OrderStatus.PREPARING


@pytest.mark.parametrize("fault", ["error", "hang"])
def test_execute_reports_unknown_outcome_without_retry(use_repository, fault):
    repository = use_repository([make_order(1)], fault)
    context = consent_context()
    assert execute(context) == {"status": "outcome_unknown"}
    assert execute(context) == {"status": "confirmation_required"}
    assert repository.calls == ["cancel"]


def test_cancellation_requires_user(use_repository):
    repository = use_repository([make_order(1)])
    assert prepare(make_context(user_id="")) == {"status": "unauthenticated"}
    assert execute(consent_context(user_id="")) == {"status": "unauthenticated"}
    assert repository.calls == []
