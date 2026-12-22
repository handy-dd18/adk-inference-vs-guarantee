"""テスト共通の偽モデル、障害を起こすストア、会話のヘルパー。"""

import asyncio
from collections.abc import AsyncGenerator, Callable
from datetime import date
from typing import Any

import pytest
from google.adk.events.event import Event
from google.adk.models.base_llm import BaseLlm
from google.adk.models.llm_request import LlmRequest
from google.adk.models.llm_response import LlmResponse
from google.adk.runners import InMemoryRunner
from google.genai import types
from pydantic import Field

from order_support.store import Order, OrderItem, OrderStatus, OrderStore

CONFIRMATION = "adk_request_confirmation"
SECRET_ERROR = "接続失敗 db-internal-01"


class FakeModel(BaseLlm):
    """決めた応答を順に返す。応答が尽きた後の呼び出しは失敗とする。"""

    model: str = "fake"
    responses: list[list[types.Part]]
    requests: list[LlmRequest] = Field(default_factory=list)

    async def generate_content_async(
        self, llm_request: LlmRequest, stream: bool = False
    ) -> AsyncGenerator[LlmResponse, None]:
        self.requests.append(llm_request)
        assert self.responses, "想定外のモデル呼び出し"
        parts = self.responses.pop(0)
        yield LlmResponse(content=types.Content(role="model", parts=parts))


class FaultyStore(OrderStore):
    """呼び出しを記録し、操作ごとに例外("error")か無応答("hang")を起こす。"""

    def __init__(self, orders: list[Order], faults: dict[str, str] | None = None) -> None:
        super().__init__(orders)
        self.faults = faults or {}
        self.calls: list[str] = []

    async def _enter(self, operation: str) -> None:
        self.calls.append(operation)
        fault = self.faults.get(operation)
        if fault == "error":
            raise RuntimeError(SECRET_ERROR)
        if fault == "hang":
            await asyncio.Event().wait()

    async def search(self, *args: Any, **kwargs: Any) -> Any:
        await self._enter("search")
        return await super().search(*args, **kwargs)

    async def get(self, *args: Any, **kwargs: Any) -> Any:
        await self._enter("get")
        return await super().get(*args, **kwargs)

    async def cancel(self, *args: Any, **kwargs: Any) -> Any:
        await self._enter("cancel")
        return await super().cancel(*args, **kwargs)

    def statuses(self) -> dict[str, OrderStatus]:
        return {order_id: order.status for order_id, order in self._orders.items()}

    def put(self, order: Order) -> None:
        """機能の外で起きる変更を再現する。"""
        self._orders[order.order_id] = order


class Conversation:
    """1 人の利用者の会話を、1 つのセッションで進める。"""

    def __init__(self, store: OrderStore, user_id: str, responses: list[list[types.Part]]) -> None:
        from order_support.agent import build_app

        self.model = FakeModel(responses=responses)
        self.user_id = user_id
        self.runner = InMemoryRunner(app=build_app(store, self.model))
        self.session_id: str | None = None

    async def say(self, message: str | types.Part) -> list[Event]:
        if self.session_id is None:
            session = await self.runner.session_service.create_session(
                app_name=self.runner.app_name, user_id=self.user_id
            )
            self.session_id = session.id
        part = types.Part(text=message) if isinstance(message, str) else message
        return [
            event
            async for event in self.runner.run_async(
                user_id=self.user_id,
                session_id=self.session_id,
                new_message=types.Content(role="user", parts=[part]),
            )
        ]


def make_order(
    order_id: str,
    owner_id: str = "user-a",
    status: OrderStatus = OrderStatus.PREPARING,
    ordered_on: date = date(2026, 12, 1),
    items: tuple[OrderItem, ...] = (OrderItem("コーヒー豆", 2, 1800),),
) -> Order:
    return Order(order_id, owner_id, ordered_on, status, items)


def text(value: str) -> list[types.Part]:
    return [types.Part(text=value)]


def call(name: str, **args: Any) -> types.Part:
    return types.Part(function_call=types.FunctionCall(name=name, args=args))


def tool_results(events: list[Event], name: str) -> list[dict[str, Any]]:
    return [
        response.response
        for event in events
        for response in event.get_function_responses()
        if response.name == name
    ]


def confirmations(events: list[Event]) -> list[types.FunctionCall]:
    return [
        function_call
        for event in events
        for function_call in event.get_function_calls()
        if function_call.name == CONFIRMATION
    ]


def answer(confirmation: types.FunctionCall, confirmed: bool) -> types.Part:
    return types.Part(
        function_response=types.FunctionResponse(
            id=confirmation.id, name=CONFIRMATION, response={"confirmed": confirmed}
        )
    )


@pytest.fixture
def operation_logs(caplog: pytest.LogCaptureFixture) -> Callable[[], list[str]]:
    """専用ロガーに出たメッセージの一覧を返す関数。"""
    return lambda: [
        record.getMessage() for record in caplog.records if record.name == "order_support.operations"
    ]
