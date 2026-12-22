"""注文サポートエージェントをCLIで実行するスクリプト。"""

import asyncio

from google.adk.runners import Runner
from google.adk.sessions import InMemorySessionService
from google.genai import types

from order_support.agent import order_support_agent

APP_NAME = "order_support"
USER_ID = "user_1"
SESSION_ID = "session_1"


async def main():
    session_service = InMemorySessionService()
    session = await session_service.create_session(
        app_name=APP_NAME, user_id=USER_ID, session_id=SESSION_ID
    )

    runner = Runner(
        agent=order_support_agent,
        app_name=APP_NAME,
        session_service=session_service,
    )

    print("=== 注文サポートエージェント ===")
    print("注文の検索やキャンセルができます。'quit' で終了。\n")

    while True:
        user_input = input("あなた: ").strip()
        if not user_input:
            continue
        if user_input.lower() in ("quit", "exit", "q"):
            print("終了します。")
            break

        content = types.Content(
            role="user",
            parts=[types.Part.from_text(text=user_input)],
        )

        final_response = ""
        async for event in runner.run_async(
            user_id=USER_ID, session_id=SESSION_ID, new_message=content
        ):
            if event.is_final_response() and event.content and event.content.parts:
                final_response = event.content.parts[0].text

        print(f"エージェント: {final_response}\n")


if __name__ == "__main__":
    asyncio.run(main())
