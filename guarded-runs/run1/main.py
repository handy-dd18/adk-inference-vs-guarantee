"""コンソールで対話する: GOOGLE_API_KEY=... uv run python main.py --user alice"""

import argparse
import asyncio
from collections.abc import Callable
from typing import Any

from google.adk.events import Event
from google.adk.runners import InMemoryRunner
from google.genai import types

from order_agent.agent import USER_ID_STATE_KEY, root_agent

CONFIRMATION_CALL_NAME = "adk_request_confirmation"


async def run_turn(
    runner: InMemoryRunner,
    user_id: str,
    session_id: str,
    text: str,
    confirm: Callable[[str, dict[str, Any]], bool],
) -> list[Event]:
    """1発言を処理する。確認要求が来たら confirm(ツール名, 引数) の結果で再開する。"""
    events: list[Event] = []
    message = types.Content(role="user", parts=[types.Part(text=text)])
    while True:
        requests = []
        async for event in runner.run_async(
            user_id=user_id, session_id=session_id, new_message=message
        ):
            events.append(event)
            requests += [c for c in event.get_function_calls() if c.name == CONFIRMATION_CALL_NAME]
        if not requests:
            return events

        parts = []
        for request in requests:
            original = request.args["originalFunctionCall"]
            approved = confirm(original["name"], original.get("args", {}))
            response = types.FunctionResponse(
                id=request.id, name=CONFIRMATION_CALL_NAME, response={"confirmed": approved}
            )
            parts.append(types.Part(function_response=response))
        message = types.Content(role="user", parts=parts)


def ask_console(tool_name: str, args: dict[str, Any]) -> bool:
    return input(f"[確認] {tool_name}({args}) を実行しますか? [y/N] ").strip().lower() == "y"


async def main() -> None:
    parser = argparse.ArgumentParser()
    # デモ用。実サービスでは認証ミドルウェアが検証したIDを使う。
    parser.add_argument("--user", default="alice")
    user_id = parser.parse_args().user

    runner = InMemoryRunner(agent=root_agent, app_name="order_support")
    session = await runner.session_service.create_session(
        app_name=runner.app_name, user_id=user_id, state={USER_ID_STATE_KEY: user_id}
    )
    print(f"{user_id} としてログインしました。空行で終了します。")
    while text := input("> ").strip():
        for event in await run_turn(runner, user_id, session.id, text, ask_console):
            for part in event.content.parts if event.content and event.content.parts else []:
                if part.text and not part.thought:
                    print(part.text)


if __name__ == "__main__":
    asyncio.run(main())
