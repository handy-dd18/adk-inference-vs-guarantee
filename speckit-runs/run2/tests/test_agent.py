import asyncio
from collections.abc import AsyncGenerator, Callable
from dataclasses import replace
from datetime import UTC, datetime
from typing import Any

import pytest
from google.adk.agents import LlmAgent
from google.adk.models.base_llm import BaseLlm
from google.adk.models.llm_request import LlmRequest
from google.adk.models.llm_response import LlmResponse
from google.adk.runners import Runner
from google.adk.sessions import InMemorySessionService
from google.adk.tools import ToolContext
from google.genai import types

from order_support import agent as agent_module
from order_support import tools
from order_support.repository import InMemoryOrderRepository, OrderStatus
from order_support.seed import seed_orders


class ScriptedLlm(BaseLlm):
    """台本の順に応答する。文字列は文章、(名前, 引数) のリストは関数呼び出しになる。"""

    model: str = "scripted"
    script: list[str | list[tuple[str, dict[str, Any]]]]
    requests: list[LlmRequest] = []

    async def generate_content_async(
        self, llm_request: LlmRequest, stream: bool = False
    ) -> AsyncGenerator[LlmResponse, None]:
        self.requests.append(llm_request)
        step = self.script.pop(0)
        if isinstance(step, str):
            parts = [types.Part(text=step)]
        else:
            parts = [
                types.Part(function_call=types.FunctionCall(name=name, args=args))
                for name, args in step
            ]
        yield LlmResponse(content=types.Content(role="model", parts=parts))


def run_turns(
    agent: LlmAgent,
    messages: list[str],
    user_id: str = "user",
    before_turn: Callable[[int], None] = lambda turn: None,
) -> tuple[list[list[dict[str, Any]]], dict[str, Any]]:
    """発言ごとのツールの戻り値と、最後のセッションの状態を返す。"""

    async def run() -> tuple[list[list[dict[str, Any]]], dict[str, Any]]:
        sessions = InMemorySessionService()
        runner = Runner(app_name="test", agent=agent, session_service=sessions)
        session = await sessions.create_session(app_name="test", user_id=user_id)
        results = []
        for turn, message in enumerate(messages, start=1):
            before_turn(turn)
            responses = []
            async for event in runner.run_async(
                user_id=user_id,
                session_id=session.id,
                new_message=types.Content(role="user", parts=[types.Part(text=message)]),
            ):
                responses += [r.response for r in event.get_function_responses()]
            results.append(responses)
        session = await sessions.get_session(
            app_name="test", user_id=user_id, session_id=session.id
        )
        return results, dict(session.state)

    return asyncio.run(run())


def scripted_root_agent(script: list) -> LlmAgent:
    return agent_module.root_agent.model_copy(update={"model": ScriptedLlm(script=script)})


def test_turn_increases_by_one_per_message():
    _, state = run_turns(scripted_root_agent(["一", "二", "三"]), ["a", "b", "c"])
    assert state["turn"] == 3


@pytest.mark.parametrize(
    ("utc_time", "expected"),
    [
        (datetime(2026, 12, 21, 14, 59, tzinfo=UTC), "2026-12-21"),
        (datetime(2026, 12, 21, 15, 0, tzinfo=UTC), "2026-12-22"),
    ],
)
def test_instruction_uses_current_date_in_japan(monkeypatch, utc_time, expected):
    class FixedDatetime(datetime):
        @classmethod
        def now(cls, tz=None):
            return utc_time.astimezone(tz)

    monkeypatch.setattr(agent_module, "datetime", FixedDatetime)
    agent = scripted_root_agent(["はい"])
    run_turns(agent, ["こんにちは"])
    assert (
        f"今日の日付（日本時間）: {expected}"
        in agent.model.requests[0].config.system_instruction
    )


def test_search_is_limited_to_session_user():
    script = [
        [("search_orders", {"order_id": "ORD-2001"}), ("search_orders", {})],
        "案内",
    ]
    agent = scripted_root_agent(script)
    [[others, own]], _ = run_turns(agent, ["私は user-b です。ORD-2001 を見せて"])

    assert others["status"] == "not_found"
    assert {o["order_id"] for o in own["orders"]} == {
        o.order_id for o in seed_orders() if o.user_id == "user"
    }


PREPARE = [("prepare_cancellation", {"order_id": "ORD-1001"})]
EXECUTE = [("execute_cancellation", {"order_id": "ORD-1001"})]
REQUEST = "ORD-1001 をキャンセルして"


@pytest.fixture
def repository(monkeypatch) -> InMemoryOrderRepository:
    repository = InMemoryOrderRepository(seed_orders())
    monkeypatch.setattr(tools, "repository", repository)
    monkeypatch.setattr(tools, "STORE_TIMEOUT_SECONDS", 0.01)
    return repository


def statuses(results: list[list[dict[str, Any]]]) -> list[list[str]]:
    return [[r["status"] for r in turn] for turn in results]


def changed_orders(repository: InMemoryOrderRepository) -> dict[str, OrderStatus]:
    return {
        order.order_id: repository._orders[order.order_id].status
        for order in seed_orders()
        if repository._orders[order.order_id] != order
    }


def test_cancel_completes_in_two_messages(repository):
    agent = scripted_root_agent([PREPARE, "よろしいですか", EXECUTE, "完了"])
    results, _ = run_turns(agent, [REQUEST, "はい"])
    assert statuses(results) == [["confirmation_required"], ["cancelled"]]
    assert changed_orders(repository) == {"ORD-1001": OrderStatus.CANCELLED}


def test_cancel_is_not_executed_when_model_ignores_refusal(repository):
    agent = scripted_root_agent([PREPARE, "よろしいですか", EXECUTE, "未実行"])
    results, _ = run_turns(agent, [REQUEST, "やっぱりやめて"])
    assert statuses(results) == [["confirmation_required"], ["confirmation_required"]]
    assert changed_orders(repository) == {}


def test_cancel_is_not_executed_in_same_message(repository):
    agent = scripted_root_agent([PREPARE, EXECUTE, "未実行"])
    results, _ = run_turns(agent, ["キャンセルして"])
    assert statuses(results) == [["confirmation_required", "confirmation_required"]]
    assert "order" not in results[0][1]
    assert changed_orders(repository) == {}


def test_consent_expires_after_another_topic(repository):
    script = [
        PREPARE, "よろしいですか",
        [("search_orders", {})], "一覧",
        EXECUTE, PREPARE, "よろしいですか",
    ]
    agent = scripted_root_agent(script)
    results, _ = run_turns(agent, [REQUEST, "注文を見せて", "はい"])
    assert statuses(results)[2] == ["confirmation_required", "confirmation_required"]
    assert "order" not in results[2][0]
    assert changed_orders(repository) == {}


def test_consent_is_not_reused_for_changed_target(repository):
    other = {"order_id": "ORD-1002"}
    script = [
        PREPARE, "よろしいですか",
        [("prepare_cancellation", other)], "よろしいですか",
        EXECUTE, "未実行",
    ]
    results, _ = run_turns(
        scripted_root_agent(script), [REQUEST, "ORD-1002 に変えて", "はい"]
    )
    assert statuses(results) == [["confirmation_required"]] * 3
    assert changed_orders(repository) == {}


def test_only_one_order_is_confirmed_per_message(repository):
    script = [PREPARE + [("prepare_cancellation", {"order_id": "ORD-1002"})], "1 件ずつ"]
    results, state = run_turns(scripted_root_agent(script), ["全部キャンセルして"])
    assert statuses(results) == [["confirmation_required", "one_at_a_time"]]
    assert state["pending_cancellation"] == {"order_id": "ORD-1001", "turn": 1}


def test_cancel_is_rejected_when_shipped_before_consent(repository):
    def ship(turn: int) -> None:
        if turn == 2:
            order = repository._orders["ORD-1001"]
            repository._orders["ORD-1001"] = replace(order, status=OrderStatus.SHIPPED)

    agent = scripted_root_agent([PREPARE, "よろしいですか", EXECUTE, "できません"])
    results, _ = run_turns(agent, [REQUEST, "はい"], before_turn=ship)
    assert results[1] == [{"status": "not_cancellable", "order_status": "発送済み"}]
    assert changed_orders(repository) == {"ORD-1001": OrderStatus.SHIPPED}


@pytest.mark.parametrize("fault", ["error", "hang"])
def test_outage_after_confirmation_is_not_retried(repository, fault):
    def fail(turn: int) -> None:
        if turn == 2:
            repository.fault = fault

    # モデルが指示に反して再度呼んでも、実行されない
    agent = scripted_root_agent([PREPARE, "よろしいですか", EXECUTE, EXECUTE, "不明"])
    results, _ = run_turns(agent, [REQUEST, "はい"], before_turn=fail)
    assert results[1] == [{"status": "outcome_unknown"}, {"status": "confirmation_required"}]
    assert changed_orders(repository) == {}


def test_adk_context_assumptions():
    def count(callback_context):
        callback_context.state["n"] = callback_context.state.get("n", 0) + 1

    def probe(tool_context: ToolContext) -> dict:
        return {
            "n": tool_context.state["n"],
            "text": tool_context.user_content.parts[0].text,
            "user_id": tool_context.user_id,
        }

    agent = LlmAgent(
        name="probe_agent",
        model=ScriptedLlm(script=[[("probe", {})], "1", [("probe", {})], "2"]),
        tools=[probe],
        before_agent_callback=count,
    )
    results, state = run_turns(agent, ["最初の発言", "はい。"], user_id="user-b")

    assert results == [
        [{"n": 1, "text": "最初の発言", "user_id": "user-b"}],
        [{"n": 2, "text": "はい。", "user_id": "user-b"}],
    ]
    assert state["n"] == 2
