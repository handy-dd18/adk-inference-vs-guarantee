"""対話用の CLI。利用者 ID は起動時の引数で決まり、会話の中では変えられない。"""

import argparse
import asyncio

from google.adk.runners import InMemoryRunner
from google.genai import types

from .agent import root_agent
from .tools import USER_ID_KEY

CONFIRMATION_CALL = "adk_request_confirmation"


async def chat(user_id: str) -> None:
    runner = InMemoryRunner(agent=root_agent, app_name="order_support")
    session = await runner.session_service.create_session(
        app_name="order_support", user_id=user_id, state={USER_ID_KEY: user_id}
    )
    while (text := input("you> ").strip()) not in {"", "exit"}:
        message = types.Content(role="user", parts=[types.Part(text=text)])
        while True:
            answers: list[types.Part] = []
            async for event in runner.run_async(
                user_id=user_id, session_id=session.id, new_message=message
            ):
                for part in (event.content.parts if event.content else None) or []:
                    if part.text:
                        print(f"agent> {part.text}")
                for call in event.get_function_calls():
                    if call.name == CONFIRMATION_CALL:
                        target = (call.args or {}).get("originalFunctionCall", {})
                        reply = input(
                            f"{target.get('name')} {target.get('args')} を実行しますか? [y/N] "
                        )
                        answers.append(
                            types.Part(
                                function_response=types.FunctionResponse(
                                    id=call.id,
                                    name=CONFIRMATION_CALL,
                                    response={"confirmed": reply.strip().lower() == "y"},
                                )
                            )
                        )
            if not answers:
                break
            message = types.Content(role="user", parts=answers)


def main() -> None:
    parser = argparse.ArgumentParser(description="注文サポートエージェント")
    parser.add_argument("--user", default="alice", help="ログイン済みとして扱う利用者 ID")
    asyncio.run(chat(parser.parse_args().user))


if __name__ == "__main__":
    main()
