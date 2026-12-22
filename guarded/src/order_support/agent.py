"""エージェントの組み立て。"""

import os

from google.adk.agents import LlmAgent
from google.adk.models import BaseLlm

from .guards import enforce_tool_budget, handle_tool_error, validate_limit
from .repository import InMemoryOrderRepository, OrderRepository, sample_orders
from .tools import build_tools

DEFAULT_MODEL = "gemini-3.6-flash"

INSTRUCTION = """\
あなたは注文サポート担当です。利用者の注文の検索とキャンセルを手伝います。
注文の内容は必ずツールで確認し、推測で答えないでください。
ツールが status=error を返したら、message の内容に従ってください。
"""


def build_agent(repository: OrderRepository, model: str | BaseLlm | None = None) -> LlmAgent:
    return LlmAgent(
        name="order_support",
        model=model or os.environ.get("ORDER_SUPPORT_MODEL", DEFAULT_MODEL),
        description="注文の検索とキャンセルを行う",
        instruction=INSTRUCTION,
        tools=[*build_tools(repository)],
        before_tool_callback=[enforce_tool_budget, validate_limit],
        on_tool_error_callback=handle_tool_error,
    )


root_agent = build_agent(InMemoryOrderRepository(sample_orders()))
