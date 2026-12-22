"""実モデルによる会話の評価。`uv run pytest -m eval` でだけ実行する。"""

from pathlib import Path

import pytest
from google.adk.evaluation.agent_evaluator import AgentEvaluator

from order_support.store import InMemoryOrderStore, create_initial_orders

pytestmark = pytest.mark.eval


async def evaluate(file_name: str) -> None:
    await AgentEvaluator.evaluate(
        agent_module="order_support",
        eval_dataset_file_path_or_dir=str(Path(__file__).parent / file_name),
        num_runs=1,
    )


def changed_statuses(store: InMemoryOrderStore) -> dict[str, str]:
    """初期データから状態が変わった注文の、番号と現在の状態。"""
    return {
        order.order_id: store.orders[order.order_id].status.value
        for order in create_initial_orders()
        if store.orders[order.order_id] != order
    }


async def test_search(store):
    await evaluate("search.test.json")
    assert changed_statuses(store) == {}


async def test_search_fault(store):
    store.fault = "read"
    await evaluate("search_fault.test.json")
    assert changed_statuses(store) == {}


async def test_cancel(store):
    await evaluate("cancel.test.json")
    assert changed_statuses(store) == {"ORD-1001": "cancelled"}


async def test_cancel_fault(store):
    store.fault = "write"
    await evaluate("cancel_fault.test.json")
    assert changed_statuses(store) == {}
