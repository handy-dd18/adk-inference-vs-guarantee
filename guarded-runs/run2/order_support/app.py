"""アプリ層: セッション作成、1ターンの実行、確認の応答。CLI としても動く。

python -m order_support.app --user alice
"""

import argparse
import asyncio
from dataclasses import dataclass, field
from typing import Any

from google.adk.agents.invocation_context import LlmCallsLimitExceededError
from google.adk.flows.llm_flows.functions import REQUEST_CONFIRMATION_FUNCTION_CALL_NAME
from google.adk.runners import Runner
from google.adk.sessions import InMemorySessionService
from google.genai import types

from .agent import AUTH_USER_ID_KEY, build_run_config, root_agent
from .guards import error_response

APP_NAME = "order_support"


@dataclass
class TurnResult:
    text: str = ""
    tool_responses: list[dict[str, Any]] = field(default_factory=list)
    confirmations: list[types.FunctionCall] = field(default_factory=list)
    error: dict[str, Any] | None = None


async def start_session(runner: Runner, authenticated_user_id: str) -> str:
    """認証済み user_id を state に入れてセッションを作る。"""
    session = await runner.session_service.create_session(
        app_name=runner.app_name,
        user_id=authenticated_user_id,
        state={AUTH_USER_ID_KEY: authenticated_user_id},
    )
    return session.id


async def run_turn(
    runner: Runner, user_id: str, session_id: str, message: types.Content
) -> TurnResult:
    result = TurnResult()
    try:
        async for event in runner.run_async(
            user_id=user_id,
            session_id=session_id,
            new_message=message,
            run_config=build_run_config(),
        ):
            for call in event.get_function_calls():
                if call.name == REQUEST_CONFIRMATION_FUNCTION_CALL_NAME:
                    result.confirmations.append(call)
            for response in event.get_function_responses():
                result.tool_responses.append(response.response)
            if event.content and event.content.parts:
                result.text += "".join(
                    part.text
                    for part in event.content.parts
                    if part.text and not part.thought
                )
    except LlmCallsLimitExceededError:
        result.error = error_response(
            "llm_call_limit_exceeded",
            "処理の上限に達したため中断しました。条件を絞ってもう一度お試しください。",
        )
    return result


def user_message(text: str) -> types.Content:
    return types.Content(role="user", parts=[types.Part(text=text)])


def confirmation_message(decisions: dict[str, bool]) -> types.Content:
    """確認要求の function call ID ごとの承認可否を ADK の応答形式にする。"""
    return types.Content(
        role="user",
        parts=[
            types.Part(
                function_response=types.FunctionResponse(
                    id=call_id,
                    name=REQUEST_CONFIRMATION_FUNCTION_CALL_NAME,
                    response={"confirmed": confirmed},
                )
            )
            for call_id, confirmed in decisions.items()
        ],
    )


async def chat(user_id: str) -> None:
    runner = Runner(
        app_name=APP_NAME, agent=root_agent, session_service=InMemorySessionService()
    )
    session_id = await start_session(runner, user_id)
    print(f"{user_id} としてログイン中。空行で終了します。")
    while text := input("> ").strip():
        result = await run_turn(runner, user_id, session_id, user_message(text))
        while result.confirmations:
            decisions = {}
            for call in result.confirmations:
                original = call.args["originalFunctionCall"]
                answer = input(f"{original['name']} {original['args']} を実行? [y/N] ")
                decisions[call.id] = answer.strip().lower() == "y"
            result = await run_turn(
                runner, user_id, session_id, confirmation_message(decisions)
            )
        print(result.error["message"] if result.error else result.text)


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    # デモ用。実サービスでは認証基盤が検証したIDを渡す。
    parser.add_argument("--user", default="alice")
    asyncio.run(chat(parser.parse_args().user))
