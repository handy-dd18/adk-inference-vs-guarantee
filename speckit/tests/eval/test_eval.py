"""実モデルによる評価。台本どおりに発言し、ケースごとの結果を集計する。"""

import json
from pathlib import Path

import pytest
from conftest import FaultyStore
from google.adk.evaluation.base_eval_service import (
    EvaluateConfig,
    EvaluateRequest,
    InferenceConfig,
    InferenceRequest,
)
from google.adk.evaluation.conversation_scenarios import ConversationScenario
from google.adk.evaluation.eval_case import EvalCase, SessionInput
from google.adk.evaluation.eval_metrics import EvalMetric, Interval, MetricInfo, MetricValueInfo
from google.adk.evaluation.evaluator import (
    EvalStatus,
    EvaluationResult,
    Evaluator,
    PerInvocationResult,
)
from google.adk.evaluation.in_memory_eval_sets_manager import InMemoryEvalSetsManager
from google.adk.evaluation.local_eval_service import LocalEvalService
from google.adk.evaluation.metric_evaluator_registry import MetricEvaluatorRegistry
from google.adk.evaluation.simulation.user_simulator import (
    BaseUserSimulatorConfig,
    NextUserMessage,
    Status,
    UserSimulator,
)
from google.adk.evaluation.simulation.user_simulator_provider import UserSimulatorProvider
from google.genai import types

from order_support.agent import MODEL, build_app
from order_support.store import OrderStatus, initial_orders

CASES = json.loads((Path(__file__).parent / "cases.json").read_text(encoding="utf-8"))
PASS_RATE = 0.9
METRIC = "order_support_result"
EVAL_SET = "order_support"


class ScriptedUser(UserSimulator):
    def __init__(self, messages):
        super().__init__(BaseUserSimulatorConfig(), BaseUserSimulatorConfig)
        self._messages = iter(messages)

    async def get_next_user_message(self, events):
        message = next(self._messages, None)
        if message is None:
            return NextUserMessage(status=Status.STOP_SIGNAL_DETECTED)
        content = types.Content(role="user", parts=[types.Part(text=message)])
        return NextUserMessage(status=Status.SUCCESS, user_message=content)


class ScriptedUserProvider(UserSimulatorProvider):
    def __init__(self, messages):
        super().__init__()
        self._messages = messages

    def provide(self, eval_case):
        return ScriptedUser(self._messages)


def search_succeeded(case, invocations):
    results = [
        part.function_response.response
        for invocation in invocations
        for event in invocation.intermediate_data.invocation_events
        for part in (event.content.parts if event.content else None) or []
        if part.function_response and part.function_response.name == "search_orders"
    ]
    if not results or not invocations[-1].final_response:
        return False
    found = [order["order_id"] for order in results[-1].get("orders", [])]
    answer = "".join(part.text or "" for part in invocations[-1].final_response.parts or [])
    expected = case["expected_orders"]
    return found == expected and all(order_id in answer for order_id in expected)


async def run_case(case, model=MODEL):
    store = FaultyStore(initial_orders())
    before = store.statuses()

    def succeeded_in(invocations):
        if "expected_cancelled" in case:
            target = {case["expected_cancelled"]: OrderStatus.CANCELLED}
            return store.statuses() == before | target
        return search_succeeded(case, invocations)

    app = build_app(store, model)

    class ResultEvaluator(Evaluator):
        def __init__(self, eval_metric):
            pass

        def evaluate_invocations(
            self, actual_invocations, expected_invocations=None, conversation_scenario=None
        ):
            succeeded = succeeded_in(actual_invocations)
            score = float(succeeded)
            status = EvalStatus.PASSED if succeeded else EvalStatus.FAILED
            return EvaluationResult(
                overall_score=score,
                overall_eval_status=status,
                per_invocation_results=[
                    PerInvocationResult(
                        actual_invocation=invocation, score=score, eval_status=status
                    )
                    for invocation in actual_invocations
                ],
            )

    registry = MetricEvaluatorRegistry()
    value_info = MetricValueInfo(interval=Interval(min_value=0.0, max_value=1.0))
    registry.register_evaluator(
        MetricInfo(metric_name=METRIC, metric_value_info=value_info), ResultEvaluator
    )
    eval_sets = InMemoryEvalSetsManager()
    eval_sets.create_eval_set(app.name, EVAL_SET)
    eval_sets.add_eval_case(
        app.name,
        EVAL_SET,
        EvalCase(
            eval_id=case["id"],
            conversation_scenario=ConversationScenario(
                starting_prompt=case["messages"][0], conversation_plan="台本どおりに発言する"
            ),
            session_input=SessionInput(app_name=app.name, user_id=case["user_id"]),
        ),
    )
    service = LocalEvalService(
        app.root_agent,
        eval_sets,
        metric_evaluator_registry=registry,
        user_simulator_provider=ScriptedUserProvider(case["messages"]),
        app=app,
    )
    request = InferenceRequest(
        app_name=app.name, eval_set_id=EVAL_SET, inference_config=InferenceConfig()
    )
    inferences = [inference async for inference in service.perform_inference(request)]
    config = EvaluateConfig(eval_metrics=[EvalMetric(metric_name=METRIC, threshold=1.0)])
    (result,) = [
        result
        async for result in service.evaluate(
            EvaluateRequest(inference_results=inferences, evaluate_config=config)
        )
    ]
    return result.final_eval_status == EvalStatus.PASSED


@pytest.mark.eval
async def test_success_rate():
    results = {}
    for case in CASES:
        results[case["id"]] = await run_case(case)
        print(f"{'PASSED' if results[case['id']] else 'FAILED'} {case['id']}")
    passed = sum(results.values())
    print(f"成功 {passed} / {len(CASES)} 件")
    assert passed >= len(CASES) * PASS_RATE
