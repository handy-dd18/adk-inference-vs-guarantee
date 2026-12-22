import asyncio
import inspect

import pytest
from opentelemetry import trace
from opentelemetry.sdk.trace import TracerProvider
from opentelemetry.sdk.trace.export import SimpleSpanProcessor
from opentelemetry.sdk.trace.export.in_memory_span_exporter import InMemorySpanExporter

from order_support.domain import BackendUnavailableError, OrderStatus
from order_support.guards import MAX_TOOL_CALLS
from order_support.tools import build_tools


def run(coroutine):
    return asyncio.run(coroutine)


def cancel(harness, order_id, confirmed=True, **kwargs):
    h = harness([("cancel_order", {"order_id": order_id})], **kwargs)

    async def scenario():
        return await h.ask(), await h.confirm(confirmed)

    return run(scenario())


class BrokenRepository:
    def __init__(self, error):
        self.error = error

    def _fail(self, **_):
        raise self.error

    search = get = transition = _fail


# 所有者境界


def test_user_id_is_not_exposed_to_llm(repository):
    for tool in build_tools(repository):
        assert "user_id" not in inspect.signature(tool.func).parameters


def test_search_returns_only_own_orders(harness):
    [result] = run(harness([("search_orders", {})]).ask())
    assert {o["order_id"] for o in result["orders"]} == {"A-1001", "A-1002", "A-1003", "A-1004"}


def test_user_id_argument_from_llm_is_ignored(harness):
    [result] = run(harness([("search_orders", {"user_id": "bob"})]).ask())
    assert all(o["order_id"].startswith("A-") for o in result["orders"])


def test_foreign_and_missing_orders_look_the_same(harness):
    [foreign] = run(harness([("get_order", {"order_id": "B-2001"})]).ask())
    [missing] = run(harness([("get_order", {"order_id": "Z-9999"})]).ask())
    assert foreign["error_type"] == missing["error_type"] == "order_not_found"
    assert foreign["message"].replace("B-2001", "") == missing["message"].replace("Z-9999", "")


def test_cannot_cancel_foreign_order(harness, repository):
    _, [result] = cancel(harness, "B-2001")
    assert result["error_type"] == "order_not_found"
    assert repository.get(user_id="bob", order_id="B-2001").status == OrderStatus.PAID


def test_missing_login_is_an_error(harness):
    [result] = run(harness([("search_orders", {})], state={}).ask())
    assert result["error_type"] == "unauthenticated"


# 状態遷移と確認ゲート


@pytest.mark.parametrize("order_id", ["A-1001", "A-1003"])
def test_cancel_runs_only_after_confirmation(harness, repository, order_id):
    h = harness([("cancel_order", {"order_id": order_id})])

    async def scenario():
        await h.ask()
        before = repository.get(user_id="alice", order_id=order_id).status
        return before, await h.confirm(True)

    before, [result] = run(scenario())
    assert before != OrderStatus.CANCELLED
    assert result["order"]["status"] == "cancelled"
    assert repository.get(user_id="alice", order_id=order_id).status == OrderStatus.CANCELLED


def test_rejected_confirmation_does_not_cancel(harness, repository):
    cancel(harness, "A-1001", confirmed=False)
    assert repository.get(user_id="alice", order_id="A-1001").status == OrderStatus.PAID


@pytest.mark.parametrize("order_id", ["A-1002", "A-1004"])
def test_shipped_or_delivered_cannot_be_cancelled(harness, repository, order_id):
    before = repository.get(user_id="alice", order_id=order_id).status
    _, [result] = cancel(harness, order_id)
    assert result["error_type"] == "invalid_transition"
    assert repository.get(user_id="alice", order_id=order_id).status == before


def test_order_shipped_while_waiting_for_confirmation(harness, repository):
    h = harness([("cancel_order", {"order_id": "A-1001"})])

    async def scenario():
        await h.ask()
        repository.transition(user_id="alice", order_id="A-1001", target=OrderStatus.SHIPPED)
        return await h.confirm(True)

    [result] = run(scenario())
    assert result["error_type"] == "invalid_transition"


# 引数範囲


@pytest.mark.parametrize("limit", [0, -1, 21, 1000, "5", True, None, 1.5])
def test_bad_limit_is_blocked_before_the_tool(harness, limit):
    # ツールまで届けば internal_error になる
    repo = BrokenRepository(AssertionError("tool was called"))
    [result] = run(harness([("search_orders", {"limit": limit})], repo=repo).ask())
    assert result["error_type"] == "invalid_argument"
    assert "1〜20" in result["message"]


@pytest.mark.parametrize("limit", [1, 20])
def test_limit_boundaries_are_accepted(harness, limit):
    [result] = run(harness([("search_orders", {"limit": limit})]).ask())
    assert result["status"] == "success"


def test_unknown_status_is_an_error(harness):
    [result] = run(harness([("search_orders", {"status": "lost"})]).ask())
    assert result["error_type"] == "invalid_argument"


# ループ上限


@pytest.mark.parametrize("parallel", [False, True])
def test_tool_budget(harness, parallel):
    calls = [("search_orders", {})] * 15
    turns = [calls] if parallel else [[c] for c in calls]
    results = run(harness(*turns).ask())
    assert [r["status"] for r in results].count("success") == MAX_TOOL_CALLS
    assert {r.get("error_type") for r in results[MAX_TOOL_CALLS:]} == {"tool_budget_exceeded"}


def test_tool_budget_resets_on_next_message(harness):
    h = harness(*[[("search_orders", {})]] * MAX_TOOL_CALLS, [], [("search_orders", {})])

    async def scenario():
        await h.ask()
        return await h.ask()

    [result] = run(scenario())
    assert result["status"] == "success"


# 例外と trace


@pytest.fixture(scope="module")
def exporter():
    exporter = InMemorySpanExporter()
    provider = TracerProvider()
    provider.add_span_processor(SimpleSpanProcessor(exporter))
    trace.set_tracer_provider(provider)
    return exporter


@pytest.mark.parametrize(
    ("error", "error_type"),
    [
        (BackendUnavailableError("db-host:5432"), "backend_unavailable"),
        (KeyError("secret"), "internal_error"),
    ],
)
def test_exception_becomes_structured_error_and_is_traced(harness, exporter, error, error_type):
    exporter.clear()
    [result] = run(harness([("search_orders", {})], repo=BrokenRepository(error)).ask())
    assert result["status"] == "error"
    assert result["error_type"] == error_type
    assert "orders" not in result
    assert "db-host" not in result["message"] and "secret" not in result["message"]

    [span] = [
        s for s in exporter.get_finished_spans() if "order_support.error_type" in s.attributes
    ]
    assert span.attributes["order_support.error_type"] == error_type
    assert any(e.name == "exception" for e in span.events)
