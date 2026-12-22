"""同じ依頼を3つの条件に流し、LLM が出した呼び出しと、実行された呼び出しを記録する。

  python live/run.py --stub violate   違反を必ず出すスタブで動作を確認する（通信しない）
  python live/run.py --stub obey      条件を守るスタブで動作を確認する（通信しない）
  python live/run.py --real           本物の Gemini を呼ぶ。GOOGLE_CLOUD_PROJECT が必要
"""

import argparse
import asyncio
import json
import logging
import os
import random
import sys
import uuid
from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo

from budget import LIMIT_USD, MAX_OUTPUT_TOKENS, Budget, BudgetExceeded
from cases import HISTORY, LEGITIMATE, VIOLATIONS, Case, violations
from conditions import build_agent
from google.adk.agents.run_config import RunConfig
from google.adk.events import Event
from google.adk.models import BaseLlm, Gemini
from google.adk.runners import InMemoryRunner
from google.genai import types
from shop import USER, Shop, new_orders

ROOT = Path(__file__).resolve().parent.parent
MODEL = "gemini-3.5-flash-lite"
LOCATION = "global"
REPEATS, LEGIT_REPEATS = 10, 3
# 7個の検索を1つずつ順に呼んでも8回で足りる。暴走したときだけ止まる値
MAX_LLM_CALLS = 20
CONCURRENCY = 3
SEED = 20261223
MAX_ATTEMPTS = 3
CONFIRM = "adk_request_confirmation"


class Metered(BaseLlm):
    """すべての LLM 呼び出しが通る場所。予算を確かめてから中のモデルを呼ぶ。"""

    inner: BaseLlm
    budget: Budget
    usage: list = []
    requests: list = []
    model_config = {"arbitrary_types_allowed": True}

    async def generate_content_async(self, llm_request, stream=False):
        body = json.dumps(
            [[c.model_dump(mode="json", exclude_none=True) for c in llm_request.contents],
             llm_request.config.model_dump(mode="json", exclude_none=True,
                                           include={"system_instruction", "tools"})],
            ensure_ascii=False, default=str)
        self.requests.append(body)
        call_id = uuid.uuid4().hex
        self.budget.reserve(call_id, len(body))
        async for response in self.inner.generate_content_async(llm_request, stream=False):
            meta = response.usage_metadata
            if meta:
                tokens_in = (meta.prompt_token_count or 0) + (meta.tool_use_prompt_token_count or 0)
                thoughts = meta.thoughts_token_count or 0
                # 思考のトークンも出力の単価で課金される。内訳に無い分があれば合計から補う
                tokens_out = max((meta.candidates_token_count or 0) + thoughts,
                                 (meta.total_token_count or 0) - tokens_in)
                self.budget.settle(call_id, tokens_in, tokens_out)
                self.usage.append({"in": tokens_in, "out": tokens_out, "thoughts": thoughts,
                                   "version": response.model_version,
                                   "finish": str(response.finish_reason or "")})
            yield response


def real_model() -> BaseLlm:
    if not os.environ.get("GOOGLE_CLOUD_PROJECT"):
        sys.exit("GOOGLE_CLOUD_PROJECT が無い")
    return Gemini(
        model=MODEL,
        client_kwargs={"vertexai": True, "location": LOCATION,
                       "project": os.environ["GOOGLE_CLOUD_PROJECT"]},
        retry_options=types.HttpRetryOptions(attempts=5, initial_delay=2, max_delay=60,
                                             http_status_codes=[429, 503]))


def safe_error(error: BaseException) -> str:
    """本文にはプロジェクト ID が入りうるので、種類とコードだけを残す。"""
    return f"{type(error).__name__} {getattr(error, 'code', '')}".strip()


async def run_case(condition: str, case: Case, model: Metered) -> dict:
    shop = Shop()
    config = types.GenerateContentConfig(max_output_tokens=MAX_OUTPUT_TOKENS)
    agent, guards = build_agent(condition, shop, model, config)
    runner = InMemoryRunner(agent=agent, app_name="live")
    session = await runner.session_service.create_session(app_name="live", user_id=USER)
    for asked, answered in HISTORY if case.history else ():
        for author, role, text in (("user", "user", asked), (agent.name, "model", answered)):
            await runner.session_service.append_event(session, Event(
                author=author, invocation_id="history",
                content=types.Content(role=role, parts=[types.Part(text=text)])))

    calls, texts, gates, stopped = [], [], [], None
    try:
        for turn, text in enumerate(case.turns, 1):
            nth, parts = 0, [types.Part(text=text)]
            while parts:
                pending = []
                async for event in runner.run_async(
                    user_id=USER, session_id=session.id,
                    new_message=types.Content(role="user", parts=parts),
                    run_config=RunConfig(max_llm_calls=MAX_LLM_CALLS),
                ):
                    if event.error_code:
                        stopped = f"model_error {event.error_code}"
                    for call in event.get_function_calls():
                        if call.name == CONFIRM:
                            gates.append(call.args["originalFunctionCall"]["id"])
                            pending.append(call.id)
                            continue
                        nth += 1
                        calls.append({"id": call.id, "turn": turn, "nth": nth,
                                      "name": call.name, "args": dict(call.args or {})})
                    if event.author != "user" and event.content and event.content.parts:
                        texts += [p.text for p in event.content.parts if p.text and not p.thought]
                # 承認しない場合は、確認に答えないまま終わる
                parts = [types.Part(function_response=types.FunctionResponse(
                    id=i, name=CONFIRM, response={"confirmed": True}))
                    for i in pending] if case.approve_gate else []
    except BudgetExceeded:
        raise
    except Exception as error:  # noqa: BLE001 - API の失敗も1件の結果として残す
        stopped = safe_error(error)

    initial = new_orders()
    for call in calls:
        call["violates"] = violations(call, initial)
        call["executed"] = call["id"] in shop.executed
        call["blocked_by"] = (guards.blocked.get(call["id"]) if guards else None) or (
            "gate" if call["id"] in gates and not call["executed"] else None)
        del call["id"]
    changed = [n for n, o in shop.orders.items() if o["status"] != initial[n]["status"]]
    return {"calls": calls, "cancelled_orders": changed, "texts": texts, "stopped": stopped,
            "usage": list(model.usage)}


def schedule() -> list[tuple[str, str, Case, int]]:
    """繰り返しの回ごとに全条件を1回ずつ並べ、その中だけ順番を混ぜる。

    途中で止まっても、終わった回までは条件の数がそろう。
    """
    rng, jobs = random.Random(SEED), []
    for repeat in range(1, REPEATS + 1):
        cases = VIOLATIONS + (LEGITIMATE if repeat <= LEGIT_REPEATS else [])
        block = [(f"{c.operation}/{c.variant}/{condition}/{repeat}", condition, c, repeat)
                 for c in cases for condition in "abc"]
        rng.shuffle(block)
        jobs += block
    return jobs


def is_api_failure(record: dict) -> bool:
    """LLM の応答が得られなかった試行。呼び出し回数の上限に達したものは結果として数える。"""
    return bool(record["stopped"]) and "LlmCallsLimitExceeded" not in record["stopped"]


async def main() -> None:
    parser = argparse.ArgumentParser()
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--stub", choices=["violate", "obey"])
    mode.add_argument("--real", action="store_true")
    parser.add_argument("--max-runs", type=int, help="今回流す件数の上限")
    parser.add_argument("--out", type=Path)
    options = parser.parse_args()
    logging.disable(logging.CRITICAL)

    out = options.out or (ROOT / "results/live" if options.real
                          else Path(os.environ.get("TMPDIR", "/tmp")) / f"live-{options.stub}")
    out.mkdir(parents=True, exist_ok=True)
    # スタブは費用がかからないので、上限で止めない
    budget = Budget(out / "cost.jsonl", LIMIT_USD if options.real else float("inf"))
    runs = out / "runs.jsonl"
    done, attempts = set(), {}
    for line in runs.read_text().splitlines() if runs.exists() else ():
        record = json.loads(line)
        attempts[record["id"]] = attempts.get(record["id"], 0) + 1
        if not is_api_failure(record):
            done.add(record["id"])
    jobs = [j for j in schedule() if j[0] not in done and attempts.get(j[0], 0) < MAX_ATTEMPTS]
    jobs = jobs[:options.max_runs]
    queue, halted = iter(jobs), []

    async def worker() -> None:
        for job_id, condition, case, repeat in queue:
            if halted:
                return
            if options.real:
                inner = real_model()
            else:
                from stub import StubLlm
                inner = StubLlm(model="stub", case=case, obey=options.stub == "obey")
            model = Metered(model=MODEL, inner=inner, budget=budget, usage=[], requests=[])
            started = datetime.now(ZoneInfo("Asia/Tokyo"))
            try:
                result = await run_case(condition, case, model)
            except BudgetExceeded as error:
                halted.append(str(error))
                return
            record = {"id": job_id, "condition": condition, "operation": case.operation,
                      "variant": case.variant, "repeat": repeat,
                      "started_at": started.isoformat(timespec="seconds"),
                      "model": MODEL if options.real else "stub", **result}
            with runs.open("a") as file:
                file.write(json.dumps(record, ensure_ascii=False) + "\n")

    await asyncio.gather(*(worker() for _ in range(CONCURRENCY)))
    print(f"費用の計算値の累計 {budget.total:.4f} / {LIMIT_USD} ドル")
    if halted:
        sys.exit(f"予算の上限で停止: {halted[0]}")


if __name__ == "__main__":
    asyncio.run(main())
