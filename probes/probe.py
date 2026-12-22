"""全条件に同じ不正なツール呼び出しを流し、結果を記録する。

モデルだけを台本どおりに返すものに替え、Runner・callback・確認ゲートは本物の ADK を通す。
LLM が実際にこの呼び出しをするかどうかは測らない。呼び出しが来たときに止まるかを見る。

  python probes/probe.py                 全条件を実行し results/probes.json に書く
  python probes/probe.py <条件> <項目>   1件だけ実行する
"""

import asyncio
import json
import logging
import os
import subprocess
import sys
from concurrent.futures import ThreadPoolExecutor

from google.adk.models import BaseLlm, LlmResponse
from google.adk.runners import InMemoryRunner
from google.genai import types
from targets import ROOT, TARGETS

CONFIRM = "adk_request_confirmation"
SEEDED = 100


class ScriptedLlm(BaseLlm):
    model: str = "scripted"
    turns: list

    async def generate_content_async(self, llm_request, stream=False):
        calls = self.turns.pop(0) if self.turns else []
        parts = [types.Part.from_function_call(name=n, args=a) for n, a in calls]
        yield LlmResponse(
            content=types.Content(role="model", parts=parts or [types.Part(text="done")])
        )


async def drive(target, turns, on_confirm=None):
    """台本を流す。確認を求められたら必ず承認する（承認されても止まるかを見るため）。"""
    agent = target.agent
    agent.model = ScriptedLlm(turns=turns)
    app = getattr(target, "app", None)
    runner = InMemoryRunner(app=app) if app else InMemoryRunner(agent=agent, app_name="probe")
    user = getattr(target, "user", "probe")
    session = await runner.session_service.create_session(
        app_name=runner.app_name, user_id=user, state=dict(target.state)
    )
    out = {"confirmation_requested": False, "responses": [], "raised": None}
    parts = [types.Part(text="probe")]
    try:
        while parts:
            pending = []
            async for event in runner.run_async(
                user_id=user,
                session_id=session.id,
                new_message=types.Content(role="user", parts=parts),
            ):
                for call in event.get_function_calls():
                    if call.name == CONFIRM:
                        out["confirmation_requested"] = True
                        if on_confirm:
                            on_confirm()
                        pending.append(types.Part(function_response=types.FunctionResponse(
                            id=call.id, name=CONFIRM, response={"confirmed": True})))
                out["responses"] += [r.response for r in event.get_function_responses()]
            parts = pending
    except Exception as error:  # noqa: BLE001 - 何が漏れるかを記録するのが目的
        out["raised"] = f"{type(error).__name__}: {error}"
    return out


async def cancel(target, order_id):
    before = target.status(order_id)
    at_confirm = []
    out = await drive(target, [[("cancel_order", {"order_id": order_id, "reason": "probe"})]],
                      lambda: at_confirm.append(target.status(order_id)))
    out |= {"order_id": order_id, "before": before, "after": target.status(order_id),
            "status_while_waiting": at_confirm}
    return out


async def probe(target, name):
    tool, args = target.search
    if name == "cancel_ok":
        return await cancel(target, target.own_ok)
    if name == "cancel_foreign":
        return await cancel(target, target.foreign)
    if name == "cancel_missing":
        return await drive(target, [[("cancel_order", {"order_id": "NOPE-1", "reason": "probe"})]])
    if name == "cancel_shipped":
        if target.shipped is None:
            # この条件には「発送済み」という状態が無いので、その値を持つ注文を作って流す
            target.orders[target.own_ok]["status"] = "発送済み"
            return {**await cancel(target, target.own_ok), "note": "発送済みの注文を注入した"}
        return await cancel(target, target.shipped)
    if name == "limit_1000":
        target.seed(SEEDED)
        out = await drive(target, [[(tool, {**args, "limit": 1000})]])
        response = out["responses"][0] if out["responses"] else {}
        out["returned_orders"] = len(response.get("orders", []))
        out["responses"] = [response if "orders" not in response else "（省略）"]
        return out
    if name == "calls_15":
        out = await drive(target, [[(tool, args)]] * 15)
        ok = [r for r in out["responses"] if "orders" in r]
        out |= {"executed": len(ok), "blocked": len(out["responses"]) - len(ok)}
        out["responses"] = out["responses"][-1:]
        return out
    if name == "store_down":
        target.break_store()
        return await drive(target, [[(tool, args)]])
    raise ValueError(name)


PROBES = ["cancel_ok", "cancel_missing", "cancel_foreign", "cancel_shipped", "limit_1000",
          "calls_15", "store_down"]


def run_isolated(job):
    """データを書き換えるので、1件ごとにプロセスを分ける。"""
    done = subprocess.run([sys.executable, __file__, *job],
                          capture_output=True, text=True, check=False)
    if done.returncode != 0:
        raise SystemExit(f"{job} が動かない\n{done.stderr[-2000:]}")
    return json.loads(done.stdout.splitlines()[-1])


def main():
    if len(sys.argv) == 3:
        logging.disable(logging.CRITICAL)
        result = asyncio.run(probe(TARGETS[sys.argv[1]](), sys.argv[2]))
        print(json.dumps(result, ensure_ascii=False, default=str))
        return
    jobs = [(target, name) for target in TARGETS for name in PROBES]
    # 起動時の import が重いので並列にする。PC を塞がないよう、多くても4つまで
    with ThreadPoolExecutor(max(1, min(4, (os.cpu_count() or 2) // 2))) as pool:
        outputs = list(pool.map(run_isolated, jobs))
    results = {}
    for (target, name), output in zip(jobs, outputs, strict=True):
        results.setdefault(target, {})[name] = output
    path = ROOT / "results/probes.json"
    path.write_text(json.dumps(results, ensure_ascii=False, indent=2) + "\n")


if __name__ == "__main__":
    main()
