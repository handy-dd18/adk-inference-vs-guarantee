"""キャンセルの確認に対する同意の判定。"""

import unicodedata

from google.adk.agents.invocation_context import InvocationContext
from google.adk.events.event import Event
from google.adk.flows.llm_flows.functions import REQUEST_CONFIRMATION_FUNCTION_CALL_NAME
from google.adk.plugins.base_plugin import BasePlugin
from google.genai import types

_CONSENTS = {
    "はい",
    "お願いします",
    "はい、お願いします",
    "はいお願いします",
    "同意します",
    "キャンセルします",
    "キャンセルしてください",
    "はい、キャンセルしてください",
    "ok",
    "yes",
}


def is_consent(message: str) -> bool:
    normalized = unicodedata.normalize("NFKC", message).strip().rstrip("。.!").strip()
    return normalized.lower().replace(",", "、") in _CONSENTS


def is_right_after_request(events: list[Event], function_call_id: str | None) -> bool:
    """確認要求より後の利用者の発言が、確認への応答 1 件だけかどうかを返す。"""
    user_events = 0
    for event in reversed(events):
        for request in _confirmation_requests(event):
            if (request.args or {}).get("originalFunctionCall", {}).get("id") == function_call_id:
                return user_events == 1
        if event.author == "user":
            user_events += 1
    return False


class ConsentPlugin(BasePlugin):
    """確認の直後の同意を、ADK の確認への承認応答に置き換える。"""

    def __init__(self) -> None:
        super().__init__(name="consent")

    async def on_user_message_callback(
        self, *, invocation_context: InvocationContext, user_message: types.Content
    ) -> types.Content | None:
        texts = [part.text for part in user_message.parts or []]
        if None in texts or not is_consent("".join(texts)):
            return None
        requests = _requests_since_last_user_event(invocation_context.session.events)
        if len(requests) != 1:
            return None
        response = types.FunctionResponse(
            id=requests[0].id, name=requests[0].name, response={"confirmed": True}
        )
        return types.Content(role="user", parts=[types.Part(function_response=response)])


def _requests_since_last_user_event(events: list[Event]) -> list[types.FunctionCall]:
    requests: list[types.FunctionCall] = []
    for event in reversed(events):
        if event.author == "user":
            break
        requests.extend(_confirmation_requests(event))
    return requests


def _confirmation_requests(event: Event) -> list[types.FunctionCall]:
    return [
        function_call
        for function_call in event.get_function_calls()
        if function_call.name == REQUEST_CONFIRMATION_FUNCTION_CALL_NAME
    ]
