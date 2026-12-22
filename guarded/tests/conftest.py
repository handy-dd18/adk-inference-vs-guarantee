"""モデルだけを台本どおりに返すものに替え、Runner から先は本物の ADK を通す。"""

from collections.abc import AsyncGenerator
from typing import Any

import pytest
from google.adk.models import BaseLlm, LlmRequest, LlmResponse
from google.adk.runners import InMemoryRunner
from google.genai import types

from order_support.agent import build_agent
from order_support.repository import InMemoryOrderRepository, sample_orders

CONFIRMATION_CALL = "adk_request_confirmation"
Call = tuple[str, dict[str, Any]]


class ScriptedLlm(BaseLlm):
    """turns の各要素を1回の応答として返す。使い切ったら文章で終わる。"""

    model: str = "scripted"
    turns: list[list[Call]]

    async def generate_content_async(
        self, llm_request: LlmRequest, stream: bool = False
    ) -> AsyncGenerator[LlmResponse, None]:
        calls = self.turns.pop(0) if self.turns else []
        parts = [types.Part.from_function_call(name=n, args=a) for n, a in calls]
        content = types.Content(role="model", parts=parts or [types.Part(text="done")])
        yield LlmResponse(content=content)


class Harness:
    def __init__(self, turns: list[list[Call]], repository: Any, state: dict[str, Any]) -> None:
        agent = build_agent(repository, model=ScriptedLlm(turns=turns))
        self.runner = InMemoryRunner(agent=agent, app_name="test")
        self.state = state
        self.session_id: str | None = None
        self.confirmation_ids: list[str] = []

    async def _send(self, parts: list[types.Part]) -> list[dict[str, Any]]:
        if self.session_id is None:
            session = await self.runner.session_service.create_session(
                app_name="test", user_id="u", state=self.state
            )
            self.session_id = session.id
        results = []
        async for event in self.runner.run_async(
            user_id="u",
            session_id=self.session_id,
            new_message=types.Content(role="user", parts=parts),
        ):
            for call in event.get_function_calls():
                if call.name == CONFIRMATION_CALL:
                    self.confirmation_ids.append(str(call.id))
            results += [dict(r.response or {}) for r in event.get_function_responses()]
        return results

    async def ask(self) -> list[dict[str, Any]]:
        return await self._send([types.Part(text="hi")])

    async def confirm(self, confirmed: bool) -> list[dict[str, Any]]:
        response = types.FunctionResponse(
            id=self.confirmation_ids.pop(),
            name=CONFIRMATION_CALL,
            response={"confirmed": confirmed},
        )
        return await self._send([types.Part(function_response=response)])


@pytest.fixture
def repository() -> InMemoryOrderRepository:
    return InMemoryOrderRepository(sample_orders())


@pytest.fixture
def harness(repository):
    def make(*turns: list[Call], repo: Any = None, state: dict[str, Any] | None = None) -> Harness:
        return Harness(
            list(turns), repo or repository, {"user_id": "alice"} if state is None else state
        )

    return make
