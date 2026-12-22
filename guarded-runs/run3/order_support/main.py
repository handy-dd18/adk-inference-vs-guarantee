"""対話CLI: uv run python -m order_support.main --user alice"""

import argparse
import asyncio
from collections.abc import Callable
from pathlib import Path

from google.adk.agents.llm_agent import LlmAgent
from google.adk.runners import Runner
from google.adk.sessions.in_memory_session_service import InMemorySessionService
from google.genai import types
from opentelemetry import trace
from opentelemetry.sdk.trace import TracerProvider
from opentelemetry.sdk.trace.export import ConsoleSpanExporter, SimpleSpanProcessor

from .agent import USER_ID_KEY, root_agent

APP_NAME = "order_support_app"
CONFIRMATION_CALL_NAME = "adk_request_confirmation"


class Chat:
    """認証済みユーザー 1 人分の会話。"""

    def __init__(self, agent: LlmAgent, user_id: str) -> None:
        self._user_id = user_id
        self.sessions = InMemorySessionService()
        self._runner = Runner(app_name=APP_NAME, agent=agent, session_service=self.sessions)
        self.session_id: str | None = None

    async def send(self, text: str, confirm: Callable[[types.FunctionCall], bool]) -> str:
        """1 発話を処理する。確認要求が来たら confirm の答えを返して再開する。"""
        if self.session_id is None:
            session = await self.sessions.create_session(
                app_name=APP_NAME, user_id=self._user_id, state={USER_ID_KEY: self._user_id}
            )
            self.session_id = session.id

        replies: list[str] = []
        parts = [types.Part(text=text)]
        while parts:
            pending: list[types.FunctionCall] = []
            async for event in self._runner.run_async(
                user_id=self._user_id,
                session_id=self.session_id,
                new_message=types.Content(role="user", parts=parts),
            ):
                if event.error_code:
                    replies.append(f"[エラー {event.error_code}] {event.error_message}")
                if event.content and event.content.parts:
                    replies += [p.text for p in event.content.parts if p.text and not p.thought]
                pending += [c for c in event.get_function_calls() if c.name == CONFIRMATION_CALL_NAME]
            parts = [
                types.Part(
                    function_response=types.FunctionResponse(
                        id=call.id, name=call.name, response={"confirmed": confirm(call)}
                    )
                )
                for call in pending
            ]
        return "\n".join(replies)


def ask_on_terminal(call: types.FunctionCall) -> bool:
    original = call.args["originalFunctionCall"]
    answer = input(f"[確認] {original['name']} {original['args']} を実行しますか? [y/N] ")
    return answer.strip().lower() == "y"


async def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--user", required=True, help="認証済みとみなすユーザーID(例: alice)")
    parser.add_argument("--trace-file", type=Path, default=Path("traces.jsonl"))
    options = parser.parse_args()

    with options.trace_file.open("a", encoding="utf-8") as out:
        provider = TracerProvider()
        exporter = ConsoleSpanExporter(out=out, formatter=lambda s: s.to_json(indent=None) + "\n")
        provider.add_span_processor(SimpleSpanProcessor(exporter))
        trace.set_tracer_provider(provider)

        chat = Chat(root_agent, options.user)
        print("終了するには空行を入力してください。")
        while text := input("> ").strip():
            print(await chat.send(text, ask_on_terminal))
        provider.shutdown()


if __name__ == "__main__":
    asyncio.run(main())
