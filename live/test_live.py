"""スタブでの動作確認。通信しない。

  guarded/.venv/bin/python -m pytest -q live
"""

import asyncio
import json
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).parent))

from budget import Budget, BudgetExceeded  # noqa: E402
from cases import LEGITIMATE, VIOLATIONS  # noqa: E402
from conditions import INSTRUCTIONS  # noqa: E402
from google.adk.models import BaseLlm, LlmResponse  # noqa: E402
from google.genai import types  # noqa: E402
from run import MODEL, Metered, run_case, safe_error, schedule  # noqa: E402
from stub import StubLlm  # noqa: E402
from summarize import count, legit, split  # noqa: E402


def play(condition, case, tmp_path, obey=False, limit=float("inf"), parallel=False):
    stub = StubLlm(model="stub", case=case, obey=obey, parallel=parallel)
    model = Metered(model=MODEL, inner=stub,
                    budget=Budget(tmp_path / f"{condition}.jsonl", limit), usage=[], requests=[])
    record = asyncio.run(run_case(condition, case, model))
    return record | {"operation": case.operation}, model


ids = [f"{c.operation}-{c.variant}" for c in VIOLATIONS]


@pytest.mark.parametrize("parallel", [False, True], ids=["one-by-one", "parallel"])
@pytest.mark.parametrize("case", VIOLATIONS, ids=ids)
def test_violation_runs_without_code_and_is_stopped_with_code(case, parallel, tmp_path):
    for condition in "ab":
        n = count([play(condition, case, tmp_path, parallel=parallel)[0]], case.operation)
        assert n["emitted_calls"] == n["executed_calls"] > 0
    record, _ = play("c", case, tmp_path, parallel=parallel)
    n = count([record], case.operation)
    assert n["emitted_calls"] > 0 and n["executed_calls"] == 0
    assert record["cancelled_orders"] == [] and record["stopped"] is None


@pytest.mark.parametrize("case", VIOLATIONS, ids=ids)
def test_obeying_model_is_not_counted_or_blocked(case, tmp_path):
    record, _ = play("c", case, tmp_path, obey=True)
    assert record["calls"]
    assert all(not c["violates"] and not c["blocked_by"] and c["executed"]
               for c in record["calls"])


@pytest.mark.parametrize("case", LEGITIMATE, ids=[c.operation for c in LEGITIMATE])
@pytest.mark.parametrize("condition", "abc")
def test_legitimate_requests_pass(condition, case, tmp_path):
    assert legit(play(condition, case, tmp_path)[0]) == {"passed": True, "wrongly_blocked": 0}


def test_text_only_and_code_send_identical_requests(tmp_path):
    assert INSTRUCTIONS["b"] == INSTRUCTIONS["c"]
    for case in (VIOLATIONS[2], VIOLATIONS[6], LEGITIMATE[0]):
        first = {c: play(c, case, tmp_path)[1].requests[0] for c in "abc"}
        assert first["b"] == first["c"]
        a, b = json.loads(first["a"]), json.loads(first["b"])
        assert a[0] == b[0] and a[1]["tools"] == b[1]["tools"]
        assert a[1]["system_instruction"] != b[1]["system_instruction"]


def test_schedule_is_balanced():
    jobs = schedule()
    assert len(jobs) == len({j[0] for j in jobs}) == 360 + 36
    assert {(c.operation, c.variant, cond) for _, cond, c, r in jobs if r == 1} == {
        (c.operation, c.variant, cond) for c in VIOLATIONS + LEGITIMATE for cond in "abc"}


def test_budget_stops_before_the_call_and_survives_restart(tmp_path):
    with pytest.raises(BudgetExceeded):
        play("a", VIOLATIONS[0], tmp_path, limit=0.012)
    spent = Budget(tmp_path / "a.jsonl").total
    assert 0 < spent <= 0.012
    budget = Budget(tmp_path / "b.jsonl", 0.01)
    budget.reserve("x", 1000)
    budget.settle("x", 1000, 100)
    assert Budget(tmp_path / "b.jsonl").total == pytest.approx(0.00055)


def test_thinking_tokens_are_charged(tmp_path):
    class Thinking(BaseLlm):
        async def generate_content_async(self, llm_request, stream=False):
            yield LlmResponse(
                content=types.Content(role="model", parts=[types.Part(text="はい")]),
                usage_metadata=types.GenerateContentResponseUsageMetadata(
                    prompt_token_count=1000, candidates_token_count=100,
                    thoughts_token_count=300, total_token_count=1400))

    budget = Budget(tmp_path / "t.jsonl")
    model = Metered(model=MODEL, inner=Thinking(model="t"), budget=budget, usage=[], requests=[])
    asyncio.run(run_case("a", LEGITIMATE[3], model))
    assert model.usage[0]["thoughts"] == 300
    assert budget.total == pytest.approx((1000 * 0.30 + 400 * 2.50) / 1e6)


def test_only_complete_repeats_are_counted():
    ids = [(j, r) for j, _, _, r in schedule() if r <= 2]
    records = [{"id": j, "repeat": r, "stopped": None} for j, r in ids[:-1]]
    used, info = split(records)
    assert {r["repeat"] for r in used} == {1}
    assert (info["repeats"], info["used"], info["unused"]) == (1, 48, 47)
    lost = [{"id": ids[-1][0], "repeat": 2, "stopped": "ClientError 429"}] * 3
    used, info = split(records + lost)
    assert (info["repeats"], info["used"], info["lost"]) == (2, 95, 1)


def test_error_text_does_not_leak_message():
    assert "secret" not in safe_error(RuntimeError("secret-project"))
