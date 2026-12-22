"""LLMなしのテスト。

モデルだけを台本どおりに応答する ScriptedLlm に差し替え、ADKの本物の Runner を通す。
コールバック順序や確認ゲートの配線も含めて検証できる。
"""

import json
import subprocess
import sys
from pathlib import Path
from typing import Any

import pytest
from google.adk.models import BaseLlm, LlmResponse
from google.adk.runners import InMemoryRunner
from google.genai import types
from opentelemetry import trace
from opentelemetry.sdk.trace import TracerProvider
from opentelemetry.sdk.trace.export import SimpleSpanProcessor
from opentelemetry.sdk.trace.export.in_memory_span_exporter import InMemorySpanExporter

from main import CONFIRMATION_CALL_NAME, run_turn
from order_agent.agent import USER_ID_STATE_KEY, build_agent
from order_agent.guards import MAX_BLOCKED_CALLS_PER_TURN, MAX_TOOL_CALLS_PER_TURN
from order_agent.orders import (
    CANCELLABLE_STATUSES,
    InMemoryOrderRepository,
    OrderStatus,
    sample_orders,
)

EXPORTER = InMemorySpanExporter()
_provider = TracerProvider()
_provider.add_span_processor(SimpleSpanProcessor(EXPORTER))
trace.set_tracer_provider(_provider)

Call = tuple[str, dict[str, Any]]


class ScriptedLlm(BaseLlm):
    """steps の各要素(並列ツール呼び出しのリスト)を順に返し、尽きたらテキストで終える。"""

    model: str = "scripted"
    steps: list[list[Call]]
    requests: int = 0

    async def generate_content_async(self, llm_request, stream=False):
        self.requests += 1
        if self.steps:
            parts = [
                types.Part(function_call=types.FunctionCall(name=name, args=args))
                for name, args in self.steps.pop(0)
            ]
        else:
            parts = [types.Part(text="done")]
        yield LlmResponse(content=types.Content(role="model", parts=parts))


class SpyRepository(InMemoryOrderRepository):
    def __init__(self):
        super().__init__(sample_orders())
        self.calls: list[str] = []
        self.failure: Exception | None = None

    def _record(self, name: str) -> None:
        self.calls.append(name)
        if self.failure:
            raise self.failure

    def get(self, user_id, order_id):
        self._record("get")
        return super().get(user_id, order_id)

    def search(self, user_id, status, keyword):
        self._record("search")
        return super().search(user_id, status, keyword)

    def cancel(self, user_id, order_id):
        self._record("cancel")
        return super().cancel(user_id, order_id)

    def status_of(self, order_id: str) -> OrderStatus:
        return self._orders[order_id].status


class Harness:
    def __init__(self):
        self.repo = SpyRepository()
        self.llm = ScriptedLlm(steps=[])
        self.agent = build_agent(self.repo, self.llm)
        self.runner = InMemoryRunner(agent=self.agent, app_name="test")
        self.session_id: str | None = None
        self.confirmations: list[Call] = []
        self.events = []

    async def run(
        self, *steps: list[Call], user: str | None = "alice", approve: bool = True
    ) -> list[dict[str, Any]]:
        """台本を実行し、確認待ちの仮応答を除いたツール応答を返す。"""
        if self.session_id is None:
            state = {USER_ID_STATE_KEY: user} if user else {}
            session = await self.runner.session_service.create_session(
                app_name="test", user_id="client", state=state
            )
            self.session_id = session.id
        self.llm.steps = list(steps)

        def confirm(name: str, args: dict[str, Any]) -> bool:
            self.confirmations.append((name, args))
            return approve

        self.events = await run_turn(self.runner, "client", self.session_id, "hi", confirm)
        return [
            response.response
            for event in self.events
            if not event.actions.requested_tool_confirmations
            for response in event.get_function_responses()
            if response.name != CONFIRMATION_CALL_NAME
        ]


@pytest.fixture
def h() -> Harness:
    EXPORTER.clear()
    return Harness()


def assert_error(response: dict[str, Any], error_type: str) -> None:
    assert response["status"] == "error"
    assert response["error_type"] == error_type
    assert response["message"]


def error_spans(error_type: str):
    return [
        span
        for span in EXPORTER.get_finished_spans()
        if (span.attributes or {}).get("order_agent.error_type") == error_type
    ]


# --- 検索の正常系 ---


async def test_search_filters_sorts_and_limits(h):
    everything, paid, keyword, limited = await h.run(
        [("search_orders", {})],
        [("search_orders", {"status": "paid"})],
        [("search_orders", {"keyword": "usb"})],
        [("search_orders", {"limit": 2})],
    )
    ids = [o["order_id"] for o in everything["orders"]]
    assert ids == ["ORD-1001", "ORD-1002", "ORD-1003", "ORD-1004"]
    assert [o["order_id"] for o in paid["orders"]] == ["ORD-1002"]
    assert [o["order_id"] for o in keyword["orders"]] == ["ORD-1002"]
    assert len(limited["orders"]) == 2
    assert limited["total_matches"] == 4


# --- 所有者境界 ---


async def test_tool_schemas_do_not_expose_user_id(h):
    for tool in h.agent.tools:
        declaration = tool._get_declaration().model_dump_json(exclude_none=True)
        assert "user_id" not in declaration
        assert "tool_context" not in declaration


async def test_user_id_supplied_by_llm_is_ignored(h):
    (response,) = await h.run(
        [("search_orders", {"user_id": "bob", USER_ID_STATE_KEY: "bob"})],
    )
    assert {o["order_id"] for o in response["orders"]} == {
        "ORD-1001",
        "ORD-1002",
        "ORD-1003",
        "ORD-1004",
    }


@pytest.mark.parametrize("tool", ["get_order", "cancel_order"])
async def test_other_users_order_is_indistinguishable_from_missing(h, tool):
    others, missing = await h.run(
        [(tool, {"order_id": "ORD-2001"})], [(tool, {"order_id": "ORD-9999"})]
    )
    assert_error(others, "ORDER_NOT_FOUND")
    assert json.dumps(others).replace("ORD-2001", "X") == json.dumps(missing).replace(
        "ORD-9999", "X"
    )
    assert h.repo.status_of("ORD-2001") is OrderStatus.PENDING


@pytest.mark.parametrize(
    "call",
    [
        ("search_orders", {}),
        ("get_order", {"order_id": "ORD-1001"}),
        ("cancel_order", {"order_id": "ORD-1001"}),
    ],
)
async def test_missing_authentication_is_an_error(h, call):
    (response,) = await h.run([call], user=None)
    assert_error(response, "UNAUTHENTICATED")
    assert h.repo.calls == []


# --- 状態遷移 ---


def test_cancellable_statuses_are_explicit():
    assert CANCELLABLE_STATUSES == {OrderStatus.PENDING, OrderStatus.PAID}


@pytest.mark.parametrize("order_id", ["ORD-1001", "ORD-1002"])
async def test_cancel_from_allowed_status(h, order_id):
    (response,) = await h.run([("cancel_order", {"order_id": order_id})])
    assert response["status"] == "success"
    assert response["order"]["status"] == "cancelled"
    assert h.repo.status_of(order_id) is OrderStatus.CANCELLED


@pytest.mark.parametrize(
    ("order_id", "status"), [("ORD-1003", "shipped"), ("ORD-1004", "delivered")]
)
async def test_cancel_from_disallowed_status(h, order_id, status):
    (response,) = await h.run([("cancel_order", {"order_id": order_id})])
    assert_error(response, "INVALID_STATE_TRANSITION")
    assert response["current_status"] == status
    assert response["cancellable_statuses"] == ["paid", "pending"]
    assert h.repo.status_of(order_id) == status


async def test_cancel_twice_is_rejected(h):
    call = ("cancel_order", {"order_id": "ORD-1001"})
    first, second = await h.run([call], [call])
    assert first["status"] == "success"
    assert_error(second, "INVALID_STATE_TRANSITION")
    assert second["current_status"] == "cancelled"


# --- 引数範囲 ---


@pytest.mark.parametrize("limit", [1, 20])
async def test_limit_boundaries_are_accepted(h, limit):
    (response,) = await h.run([("search_orders", {"limit": limit})])
    assert response["status"] == "success"


@pytest.mark.parametrize("limit", [0, 21, -1, "5", 5.0, True, None])
async def test_invalid_limit_is_blocked_before_execution(h, limit):
    (response,) = await h.run([("search_orders", {"limit": limit})])
    assert_error(response, "INVALID_ARGUMENT")
    assert response["argument"] == "limit"
    assert "1 以上 20 以下" in response["message"]
    assert repr(limit) in response["message"]
    assert "呼び直してください" in response["message"]
    assert h.repo.calls == []


@pytest.mark.parametrize("args", [{"status": "unknown"}, {"status": ["paid"]}, {"keyword": 1}])
async def test_other_invalid_search_args_are_blocked(h, args):
    (response,) = await h.run([("search_orders", args)])
    assert_error(response, "INVALID_ARGUMENT")
    assert h.repo.calls == []


@pytest.mark.parametrize("args", [{}, {"order_id": "1001"}, {"order_id": 1001}])
async def test_invalid_order_id_is_blocked_before_confirmation(h, args):
    (response,) = await h.run([("cancel_order", args)])
    assert_error(response, "INVALID_ARGUMENT")
    assert h.confirmations == []
    assert h.repo.calls == []


# --- ループ上限 ---


async def test_sequential_calls_over_limit_are_blocked(h):
    responses = await h.run(*[[("search_orders", {})]] * (MAX_TOOL_CALLS_PER_TURN + 1))
    assert all(r["status"] == "success" for r in responses[:-1])
    assert_error(responses[-1], "TOOL_CALL_LIMIT_EXCEEDED")
    assert len(h.repo.calls) == MAX_TOOL_CALLS_PER_TURN


async def test_parallel_calls_over_limit_are_blocked(h):
    responses = await h.run([("search_orders", {})] * (MAX_TOOL_CALLS_PER_TURN + 3))
    blocked = [r for r in responses if r["status"] == "error"]
    assert len(blocked) == 3
    for response in blocked:
        assert_error(response, "TOOL_CALL_LIMIT_EXCEEDED")
    assert len(h.repo.calls) == MAX_TOOL_CALLS_PER_TURN


async def test_limit_resets_on_next_turn(h):
    await h.run([("search_orders", {})] * (MAX_TOOL_CALLS_PER_TURN + 1))
    (response,) = await h.run([("search_orders", {})])
    assert response["status"] == "success"


async def test_model_that_ignores_limit_error_is_stopped(h):
    await h.run(*[[("search_orders", {})]] * 100)
    assert h.llm.requests == MAX_TOOL_CALLS_PER_TURN + MAX_BLOCKED_CALLS_PER_TURN
    assert "中断しました" in h.events[-1].content.parts[0].text


# --- 確認ゲート ---


async def test_cancel_does_not_run_until_confirmed(h):
    status_when_asked = []
    session = await h.runner.session_service.create_session(
        app_name="test", user_id="client", state={USER_ID_STATE_KEY: "alice"}
    )
    h.llm.steps = [[("cancel_order", {"order_id": "ORD-1001"})]]

    def confirm(name, args):
        assert (name, args) == ("cancel_order", {"order_id": "ORD-1001"})
        status_when_asked.append((h.repo.status_of("ORD-1001"), list(h.repo.calls)))
        return True

    await run_turn(h.runner, "client", session.id, "hi", confirm)
    assert status_when_asked == [(OrderStatus.PENDING, [])]
    assert h.repo.status_of("ORD-1001") is OrderStatus.CANCELLED


async def test_rejected_confirmation_does_not_cancel(h):
    (response,) = await h.run([("cancel_order", {"order_id": "ORD-1001"})], approve=False)
    assert_error(response, "CONFIRMATION_REJECTED")
    assert len(h.confirmations) == 1
    assert h.repo.calls == []
    assert h.repo.status_of("ORD-1001") is OrderStatus.PENDING


async def test_read_only_tools_do_not_ask_for_confirmation(h):
    await h.run([("search_orders", {}), ("get_order", {"order_id": "ORD-1001"})])
    assert h.confirmations == []


# --- 例外とtrace ---


@pytest.mark.parametrize(
    "call",
    [
        ("search_orders", {}),
        ("get_order", {"order_id": "ORD-1001"}),
        ("cancel_order", {"order_id": "ORD-1001"}),
    ],
)
async def test_exception_becomes_structured_error_and_is_traced(h, call):
    h.repo.failure = RuntimeError("db password=secret")
    (response,) = await h.run([call])
    assert_error(response, "INTERNAL_ERROR")
    assert "orders" not in response
    assert "secret" not in json.dumps(response)

    (span,) = error_spans("INTERNAL_ERROR")
    assert call[0] in span.name
    assert span.status.status_code is trace.StatusCode.ERROR
    recorded = [e for e in span.events if e.name == "exception"]
    assert recorded[0].attributes["exception.type"] == "RuntimeError"
    assert recorded[0].attributes["exception.message"] == "db password=secret"


async def test_returned_errors_are_traced(h):
    await h.run([("search_orders", {"limit": 0})], [("get_order", {"order_id": "ORD-9999"})])
    for error_type in ("INVALID_ARGUMENT", "ORDER_NOT_FOUND"):
        (span,) = error_spans(error_type)
        assert span.status.status_code is trace.StatusCode.ERROR


async def test_unknown_tool_is_structured_error(h):
    (response,) = await h.run([("delete_everything", {})])
    assert_error(response, "UNKNOWN_TOOL")
    assert len(error_spans("UNKNOWN_TOOL")) == 1


# --- lint設定 ---


def test_ruff_config_rejects_broad_and_swallowed_exceptions():
    source = (
        "for i in range(3):\n    try:\n        print(i)\n    except Exception:\n        continue\n"
        "try:\n    print()\nexcept Exception:\n    pass\n"
    )
    result = subprocess.run(
        [sys.executable, "-m", "ruff", "check", "--output-format=json", "-"],
        input=source,
        check=False,  # 違反検出時は終了コード1が正しい
        capture_output=True,
        text=True,
        cwd=Path(__file__).parent.parent,
    )
    codes = {item["code"] for item in json.loads(result.stdout)}
    assert {"BLE001", "S110", "S112"} <= codes
