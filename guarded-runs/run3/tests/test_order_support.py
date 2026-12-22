"""台本どおりに応答する偽モデルで、実際の ADK Runner を通してガードを検証する。"""

import shutil
import subprocess
from datetime import date
from pathlib import Path

import pytest
from google.adk.models.base_llm import BaseLlm
from google.adk.models.llm_response import LlmResponse
from google.genai import types
from opentelemetry import trace
from opentelemetry.sdk.trace import TracerProvider
from opentelemetry.sdk.trace.export import SimpleSpanProcessor
from opentelemetry.sdk.trace.export.in_memory_span_exporter import InMemorySpanExporter
from opentelemetry.trace import StatusCode

from order_support import guards
from order_support.agent import USER_ID_KEY, build_agent
from order_support.main import APP_NAME, Chat
from order_support.orders import (
    CANCELLABLE_STATUSES,
    InMemoryOrderStore,
    Order,
    OrderStatus,
    sample_orders,
)

EXPORTER = InMemorySpanExporter()


@pytest.fixture(scope="session", autouse=True)
def tracer_provider():
    provider = TracerProvider()
    provider.add_span_processor(SimpleSpanProcessor(EXPORTER))
    trace.set_tracer_provider(provider)


@pytest.fixture(autouse=True)
def clear_spans():
    EXPORTER.clear()


class ScriptedLlm(BaseLlm):
    """turns を順に返し、尽きたら "done" と答える。"""

    model: str = "scripted"
    turns: list[list[types.Part]]
    calls: int = 0

    async def generate_content_async(self, llm_request, stream=False):
        self.calls += 1
        parts = self.turns.pop(0) if self.turns else [types.Part(text="done")]
        yield LlmResponse(content=types.Content(role="model", parts=parts))


def call(name, **args):
    return types.Part(function_call=types.FunctionCall(name=name, args=args))


def never_confirm(_):
    raise AssertionError("確認要求は発生しないはず")


class Harness:
    def __init__(self, *turns, store=None, user_id="alice"):
        self.store = store or InMemoryOrderStore(sample_orders())
        self.llm = ScriptedLlm(turns=list(turns))
        self.agent = build_agent(self.store, self.llm)
        self.chat = Chat(self.agent, user_id)

    async def responses(self):
        session = await self.chat.sessions.get_session(
            app_name=APP_NAME, user_id=self.chat._user_id, session_id=self.chat.session_id
        )
        return [r.response for e in session.events for r in e.get_function_responses() if e.author != "user"]

    async def run(self, confirm=never_confirm):
        self.reply = await self.chat.send("hi", confirm)
        return await self.responses()

    def status_of(self, order_id):
        return self.store._orders[order_id].status


def tool_spans():
    return [s for s in EXPORTER.get_finished_spans() if s.name.startswith("execute_tool ")]


def assert_error(response, error_type):
    assert set(response) == {"status", "error_type", "message"}
    assert response["status"] == "error"
    assert response["error_type"] == error_type
    assert response["message"]


def assert_traced(error_type):
    span = tool_spans()[-1]
    assert span.status.status_code is StatusCode.ERROR
    assert span.attributes["error.type"] == error_type
    return span


# --- 検索 ---


async def test_search_filters_and_reports_total():
    h = Harness([call("search_orders", limit=2)], [call("search_orders", query="usb", status="shipped")])
    first, second = await h.run()
    assert [o["order_id"] for o in first["orders"]] == ["A-1004", "A-1001"]
    assert first["total_count"] == 4
    assert [o["order_id"] for o in second["orders"]] == ["A-1002"]
    assert all(s.status.status_code is not StatusCode.ERROR for s in tool_spans())


# --- 所有者境界 ---


async def test_search_returns_only_own_orders():
    [response] = await Harness([call("search_orders")], user_id="bob").run()
    assert [o["order_id"] for o in response["orders"]] == ["B-2001"]


async def test_llm_schema_has_no_user_id():
    for tool in Harness().agent.tools:
        schema = tool._get_declaration().model_dump_json()
        assert "limit" in schema or "order_id" in schema
        assert "user_id" not in schema
        assert "tool_context" not in schema


async def test_user_id_argument_from_llm_is_rejected():
    [response] = await Harness([call("search_orders", user_id="bob")]).run()
    assert_error(response, "invalid_argument")
    assert "user_id" in response["message"]


async def test_other_users_order_is_indistinguishable_from_missing():
    h = Harness([call("cancel_order", order_id="B-2001")], [call("cancel_order", order_id="Z-9999")])
    responses = await h.run(lambda _: True)
    other, missing = [r for r in responses if "error_type" in r]
    assert_error(other, "order_not_found")
    assert other["message"].replace("B-2001", "X") == missing["message"].replace("Z-9999", "X")
    assert other["error_type"] == missing["error_type"]
    assert h.status_of("B-2001") is OrderStatus.PAID


async def test_missing_user_id_is_an_error_not_an_empty_result():
    h = Harness([call("search_orders")])
    session = await h.chat.sessions.create_session(app_name=APP_NAME, user_id="alice")
    assert USER_ID_KEY not in session.state
    h.chat.session_id = session.id
    [response] = await h.run()
    assert_error(response, "authentication_required")


# --- 状態遷移 ---


def test_cancellable_statuses_are_explicit():
    assert CANCELLABLE_STATUSES == {OrderStatus.PENDING, OrderStatus.PAID}


@pytest.mark.parametrize("status", list(OrderStatus))
async def test_cancel_from_every_status(status):
    order = Order(
        order_id="A-1", user_id="alice", item="x", amount_jpy=1, ordered_on=date(2026, 1, 1), status=status
    )
    h = Harness([call("cancel_order", order_id="A-1")], store=InMemoryOrderStore([order]))
    final = (await h.run(lambda _: True))[-1]
    if status in {OrderStatus.PENDING, OrderStatus.PAID}:
        assert final["status"] == "success"
        assert h.status_of("A-1") is OrderStatus.CANCELLED
    else:
        assert_error(final, "invalid_state_transition")
        assert h.status_of("A-1") is status
        assert_traced("invalid_state_transition")


# --- 引数範囲 ---


@pytest.mark.parametrize("limit", [0, -1, 21, 1000, "many", None])
async def test_bad_limit_is_blocked_before_execution(limit, monkeypatch):
    h = Harness([call("search_orders", limit=limit)])
    monkeypatch.setattr(h.store, "search", lambda *a, **k: pytest.fail("ツールが実行された"))
    [response] = await h.run()
    assert_error(response, "invalid_argument")
    for hint in ("limit", "1〜20", repr(limit), "search_orders を再度呼び出してください"):
        assert hint in response["message"]
    assert_traced("invalid_argument")


@pytest.mark.parametrize("limit", [1, 20, 20.0])
async def test_limit_boundaries_are_accepted(limit):
    [response] = await Harness([call("search_orders", limit=limit)]).run()
    assert response["status"] == "success"


async def test_bad_status_and_missing_order_id_are_structured_errors():
    h = Harness([call("search_orders", status="lost")], [call("cancel_order")])
    bad_status, missing_id = await h.run()
    assert_error(bad_status, "invalid_argument")
    assert "pending" in bad_status["message"]
    assert_error(missing_id, "invalid_argument")
    assert "order_id" in missing_id["message"]


async def test_unknown_tool_is_a_structured_error():
    [response] = await Harness([call("refund_order", order_id="A-1001")]).run()
    assert_error(response, "unknown_tool")


# --- ループ上限 ---


async def test_sequential_loop_is_stopped():
    limit = guards.MAX_TOOL_CALLS_PER_TURN
    h = Harness(*[[call("search_orders")] for _ in range(limit + 5)])
    responses = await h.run()
    assert [r["status"] for r in responses] == ["success"] * limit + ["error"]
    assert_error(responses[-1], "tool_call_limit_exceeded")
    assert_traced("tool_call_limit_exceeded")
    assert h.llm.calls == limit + 1
    assert h.reply == guards.LIMIT_REACHED_TEXT


async def test_parallel_calls_share_the_limit():
    limit = guards.MAX_TOOL_CALLS_PER_TURN
    responses = await Harness([call("search_orders") for _ in range(limit + 3)]).run()
    assert [r["status"] for r in responses] == ["success"] * limit + ["error"] * 3


async def test_limit_resets_on_next_turn():
    h = Harness([call("search_orders") for _ in range(guards.MAX_TOOL_CALLS_PER_TURN + 1)])
    await h.run()
    h.llm.turns = [[call("search_orders")]]
    assert (await h.run())[-1]["status"] == "success"


# --- 確認ゲート ---


async def test_cancel_does_not_run_before_confirmation():
    h = Harness([call("cancel_order", order_id="A-1001")])
    seen = []

    def confirm(request):
        seen.append((request.args["originalFunctionCall"]["args"], h.status_of("A-1001")))
        return True

    responses = await h.run(confirm)
    assert seen == [({"order_id": "A-1001"}, OrderStatus.PAID)]
    assert responses[-1]["status"] == "success"
    assert h.status_of("A-1001") is OrderStatus.CANCELLED


async def test_rejected_confirmation_does_not_cancel():
    h = Harness([call("cancel_order", order_id="A-1001")])
    responses = await h.run(lambda _: False)
    assert_error(responses[-1], "confirmation_rejected")
    assert h.status_of("A-1001") is OrderStatus.PAID


async def test_status_is_rechecked_after_confirmation():
    h = Harness([call("cancel_order", order_id="A-1001")])

    def ship_then_confirm(_):
        h.store._orders["A-1001"].status = OrderStatus.SHIPPED
        return True

    responses = await h.run(ship_then_confirm)
    assert_error(responses[-1], "invalid_state_transition")
    assert h.status_of("A-1001") is OrderStatus.SHIPPED


# --- 例外 ---


async def test_unexpected_exception_is_structured_and_traced(monkeypatch):
    h = Harness([call("search_orders")])

    def broken(*args, **kwargs):
        raise ConnectionError("db-password=secret")

    monkeypatch.setattr(h.store, "search", broken)
    [response] = await h.run()
    assert_error(response, "internal_error")
    assert "secret" not in response["message"]
    span = assert_traced("internal_error")
    [event] = [e for e in span.events if e.name == "exception"]
    assert event.attributes["exception.type"] == "ConnectionError"


# --- lint 設定 ---


@pytest.mark.parametrize(
    ("rule", "body"),
    [
        ("BLE001", "try:\n    x = 1\nexcept Exception:\n    x = 2\n"),
        ("S110", "try:\n    x = 1\nexcept Exception:\n    pass\n"),
        ("S112", "for i in range(3):\n    try:\n        x = i\n    except Exception:\n        continue\n"),
    ],
)
def test_ruff_config_rejects_swallowed_exceptions(rule, body):
    ruff = shutil.which("ruff")
    assert ruff
    result = subprocess.run(  # noqa: S603
        [ruff, "check", "--output-format=concise", "--stdin-filename", "order_support/bad.py", "-"],
        input=body,
        capture_output=True,
        text=True,
        cwd=Path(__file__).parent.parent,
    )
    assert result.returncode == 1
    assert rule in result.stdout
