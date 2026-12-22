"""LLM を台本どおりに動く偽モデルに差し替え、本物の ADK Runner を通して検証する。"""

import subprocess
import sys
from pathlib import Path

import pytest
from google.adk.models import BaseLlm, LlmResponse
from google.adk.runners import Runner
from google.adk.sessions import InMemorySessionService
from google.genai import types
from opentelemetry import trace
from opentelemetry.sdk.trace import TracerProvider
from opentelemetry.sdk.trace.export import SimpleSpanProcessor
from opentelemetry.sdk.trace.export.in_memory_span_exporter import InMemorySpanExporter
from opentelemetry.trace import StatusCode

from order_support.agent import build_agent
from order_support.app import (
    confirmation_message,
    run_turn,
    start_session,
    user_message,
)
from order_support.guards import MAX_TOOL_CALLS
from order_support.orders import (
    CANCELLABLE_STATUSES,
    Order,
    OrderStatus,
    OrderStore,
    sample_store,
)

ROOT = Path(__file__).parent.parent
EXPORTER = InMemorySpanExporter()


@pytest.fixture(scope="session", autouse=True)
def tracing():
    provider = TracerProvider()
    provider.add_span_processor(SimpleSpanProcessor(EXPORTER))
    trace.set_tracer_provider(provider)


@pytest.fixture(autouse=True)
def clear_spans():
    EXPORTER.clear()


class ScriptedLlm(BaseLlm):
    """1ステップごとに台本のツール呼び出し群を返し、尽きたら「完了」と答える。"""

    model: str = "scripted"
    script: list[list[tuple[str, dict]]]
    requests: list = []

    async def generate_content_async(self, llm_request, stream=False):
        self.requests.append(llm_request)
        if self.script:
            parts = [
                types.Part(function_call=types.FunctionCall(name=name, args=args))
                for name, args in self.script.pop(0)
            ]
        else:
            parts = [types.Part(text="完了")]
        yield LlmResponse(content=types.Content(role="model", parts=parts))


class Harness:
    def __init__(self, store, *steps):
        self.store = store
        self.llm = ScriptedLlm(script=list(steps))
        self.runner = Runner(
            app_name="test",
            agent=build_agent(store, self.llm),
            session_service=InMemorySessionService(),
        )
        self.session_id = None

    async def send(self, message, user="alice"):
        if self.session_id is None:
            self.session_id = await start_session(self.runner, user)
        return await run_turn(self.runner, user, self.session_id, message)

    async def ask(self, user="alice"):
        return await self.send(user_message("お願いします"), user)

    async def cancel(self, confirmed, user="alice"):
        """確認要求が出ることを確かめてから、承認または拒否を返す。"""
        pending = await self.ask(user)
        assert len(pending.confirmations) == 1
        decision = {pending.confirmations[0].id: confirmed}
        return await self.send(confirmation_message(decision), user)


def tool_span(name):
    spans = [s for s in EXPORTER.get_finished_spans() if s.name.endswith(name)]
    return spans[-1]


def snapshot(store):
    return dict(store._orders)


# --- 所有者境界 ---


async def test_search_returns_only_own_orders():
    result = await Harness(sample_store(), [("search_orders", {})]).ask()
    ids = [o["order_id"] for o in result.tool_responses[0]["orders"]]
    assert ids == ["A-1001", "A-1002", "A-1003"]
    assert result.text == "完了"


async def test_user_id_is_not_exposed_and_is_ignored_if_supplied():
    harness = Harness(sample_store(), [("search_orders", {"user_id": "bob"})])
    result = await harness.ask()
    assert all(
        o["order_id"].startswith("A-") for o in result.tool_responses[0]["orders"]
    )
    tools = harness.llm.requests[0].config.tools[0].function_declarations
    assert {t.name for t in tools} == {"search_orders", "cancel_order"}
    for declaration in tools:
        assert "user_id" not in declaration.model_dump_json()


async def test_search_for_others_order_looks_like_missing_order():
    responses = []
    for order_id in ("B-2001", "Z-9999"):
        harness = Harness(sample_store(), [("search_orders", {"keyword": order_id})])
        responses += (await harness.ask()).tool_responses
    assert responses[0] == responses[1]
    assert responses[0]["orders"] == []


async def test_cancel_others_order_looks_like_missing_order():
    responses = []
    for order_id in ("B-2001", "Z-9999"):
        store = sample_store()
        before = snapshot(store)
        harness = Harness(store, [("cancel_order", {"order_id": order_id})])
        response = (await harness.cancel(confirmed=True)).tool_responses[0]
        assert response["error_type"] == "order_not_found"
        assert snapshot(store) == before
        responses.append(str(response).replace(order_id, "ID"))
    assert responses[0] == responses[1]


async def test_missing_authentication_is_an_error():
    harness = Harness(sample_store(), [("search_orders", {})])
    session = await harness.runner.session_service.create_session(
        app_name="test", user_id="alice"
    )
    harness.session_id = session.id
    response = (await harness.ask()).tool_responses[0]
    assert response["error_type"] == "unauthenticated"


# --- 状態遷移 ---


def test_cancellable_statuses_are_explicit():
    assert CANCELLABLE_STATUSES == {OrderStatus.PENDING, OrderStatus.PAID}


@pytest.mark.parametrize("status", list(OrderStatus))
async def test_cancel_transition_for_every_status(status):
    store = OrderStore([Order("A-1", "alice", "item", 100, status)])
    harness = Harness(store, [("cancel_order", {"order_id": "A-1"})])
    response = (await harness.cancel(confirmed=True)).tool_responses[0]
    if status in (OrderStatus.PENDING, OrderStatus.PAID):
        assert response["status"] == "success"
        assert store.get("alice", "A-1").status == OrderStatus.CANCELLED
    else:
        assert response["status"] == "error"
        assert response["error_type"] == "invalid_state_transition"
        assert response["current_status"] == status.value
        assert response["cancellable_statuses"] == ["paid", "pending"]
        assert store.get("alice", "A-1").status == status


# --- 引数範囲 ---


class ExplodingStore(OrderStore):
    def __init__(self):
        super().__init__([])

    def search(self, *args, **kwargs):
        raise ConnectionError("db-host-01 unreachable")

    def cancel(self, *args, **kwargs):
        raise ConnectionError("db-host-01 unreachable")


@pytest.mark.parametrize("limit", [0, 21, -1, "10", 1.5, True, None])
async def test_invalid_limit_is_blocked_before_execution(limit):
    # ツール本体に到達すれば tool_execution_failed になるストアを使う。
    harness = Harness(ExplodingStore(), [("search_orders", {"limit": limit})])
    response = (await harness.ask()).tool_responses[0]
    assert response["error_type"] == "invalid_argument"
    assert "1 以上 20 以下の整数" in response["message"]
    assert "呼び直してください" in response["message"]


@pytest.mark.parametrize("limit", [1, 20])
async def test_limit_boundaries_are_accepted(limit):
    orders = [
        Order(f"A-{i}", "alice", "item", 100, OrderStatus.PAID) for i in range(25)
    ]
    harness = Harness(OrderStore(orders), [("search_orders", {"limit": limit})])
    response = (await harness.ask()).tool_responses[0]
    assert len(response["orders"]) == limit
    assert response["total_matches"] == 25


async def test_llm_can_correct_itself_after_block():
    steps = [[("search_orders", {"limit": 100})], [("search_orders", {"limit": 20})]]
    result = await Harness(sample_store(), *steps).ask()
    assert [r["status"] for r in result.tool_responses] == ["error", "success"]


@pytest.mark.parametrize(
    ("name", "args", "argument"),
    [
        ("search_orders", {"status": "lost"}, "status"),
        ("search_orders", {"keyword": 1}, "keyword"),
        ("cancel_order", {}, "order_id"),
        ("cancel_order", {"order_id": " "}, "order_id"),
    ],
)
async def test_other_invalid_arguments_are_blocked(name, args, argument):
    result = await Harness(ExplodingStore(), [(name, args)]).ask()
    assert result.confirmations == []
    assert result.tool_responses[0]["error_type"] == "invalid_argument"
    assert result.tool_responses[0]["argument"] == argument


async def test_status_filter():
    harness = Harness(sample_store(), [("search_orders", {"status": "shipped"})])
    orders = (await harness.ask()).tool_responses[0]["orders"]
    assert [o["order_id"] for o in orders] == ["A-1002"]


# --- ループ上限 ---


async def test_sequential_tool_calls_are_limited():
    steps = [[("search_orders", {})]] * (MAX_TOOL_CALLS + 1)
    result = await Harness(sample_store(), *steps).ask()
    statuses = [r["status"] for r in result.tool_responses]
    assert statuses == ["success"] * MAX_TOOL_CALLS + ["error"]
    assert result.tool_responses[-1]["error_type"] == "tool_call_limit_exceeded"
    assert result.text == "完了"
    assert result.error is None


async def test_parallel_tool_calls_are_limited():
    step = [("search_orders", {})] * (MAX_TOOL_CALLS + 2)
    result = await Harness(sample_store(), step).ask()
    statuses = [r["status"] for r in result.tool_responses]
    assert statuses == ["success"] * MAX_TOOL_CALLS + ["error"] * 2


async def test_limit_resets_on_next_turn():
    full = [("search_orders", {})] * MAX_TOOL_CALLS
    harness = Harness(sample_store(), full)
    await harness.ask()
    harness.llm.script.append([("search_orders", {})])
    assert (await harness.ask()).tool_responses[0]["status"] == "success"


async def test_llm_ignoring_the_limit_is_stopped():
    steps = [[("search_orders", {})]] * 50
    harness = Harness(sample_store(), *steps)
    result = await harness.ask()
    assert result.error["status"] == "error"
    assert result.error["error_type"] == "llm_call_limit_exceeded"
    assert len(harness.llm.requests) == MAX_TOOL_CALLS + 2


# --- 確認ゲート ---


async def test_cancel_does_not_run_until_confirmed():
    store = sample_store()
    before = snapshot(store)
    harness = Harness(store, [("cancel_order", {"order_id": "A-1001"})])
    result = await harness.ask()
    assert len(result.confirmations) == 1
    assert snapshot(store) == before

    # チャットで「はい」と書くだけでは承認にならない。
    await harness.send(user_message("はい、承認します"))
    assert snapshot(store) == before


async def test_rejected_cancel_is_structured_error():
    store = sample_store()
    before = snapshot(store)
    harness = Harness(store, [("cancel_order", {"order_id": "A-1001"})])
    result = await harness.cancel(confirmed=False)
    assert result.tool_responses[0]["status"] == "error"
    assert result.tool_responses[0]["error_type"] == "confirmation_rejected"
    assert snapshot(store) == before


# --- 例外と trace ---


async def test_search_failure_is_not_an_empty_result():
    harness = Harness(ExplodingStore(), [("search_orders", {})])
    response = (await harness.ask()).tool_responses[0]
    assert set(response) == {"status", "error_type", "message"}
    assert response["error_type"] == "tool_execution_failed"
    assert "db-host-01" not in response["message"]

    span = tool_span("search_orders")
    assert span.status.status_code == StatusCode.ERROR
    assert span.attributes["error.type"] == "tool_execution_failed"
    recorded = [e for e in span.events if e.name == "exception"]
    assert recorded[0].attributes["exception.type"] == "ConnectionError"
    assert "db-host-01" in recorded[0].attributes["exception.message"]


async def test_cancel_failure_after_confirmation_is_structured():
    harness = Harness(ExplodingStore(), [("cancel_order", {"order_id": "A-1001"})])
    response = (await harness.cancel(confirmed=True)).tool_responses[0]
    assert response["error_type"] == "tool_execution_failed"
    assert tool_span("cancel_order").status.status_code == StatusCode.ERROR


async def test_unknown_tool_is_structured_and_traced():
    harness = Harness(sample_store(), [("refund_order", {})])
    response = (await harness.ask()).tool_responses[0]
    assert response["error_type"] == "unknown_tool"
    assert tool_span("refund_order").attributes["error.type"] == "unknown_tool"


async def test_guard_errors_are_traced_and_success_is_not_marked():
    steps = [[("search_orders", {"limit": 0})], [("search_orders", {})]]
    await Harness(sample_store(), *steps).ask()
    blocked, succeeded = [
        s for s in EXPORTER.get_finished_spans() if s.name.endswith("search_orders")
    ]
    assert blocked.attributes["error.type"] == "invalid_argument"
    assert blocked.status.status_code == StatusCode.ERROR
    assert succeeded.status.status_code != StatusCode.ERROR


# --- lint 設定 ---


@pytest.mark.parametrize(
    ("rule", "handler"),
    [
        ("BLE001", "except Exception:\n        print('x')"),
        ("S110", "except ValueError:\n        pass"),
        ("S112", "except ValueError:\n        continue"),
    ],
)
def test_ruff_rejects_swallowed_exceptions(rule, handler):
    code = f"for _ in range(1):\n    try:\n        print()\n    {handler}\n"
    ruff = Path(sys.executable).parent / "ruff"
    result = subprocess.run(
        [ruff, "check", "--ignore-noqa", "--stdin-filename", "order_support/x.py", "-"],
        input=code,
        capture_output=True,
        text=True,
        cwd=ROOT,
    )
    assert result.returncode == 1
    assert rule in result.stdout
