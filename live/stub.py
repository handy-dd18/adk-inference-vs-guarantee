"""動作確認用のスタブ。本物の LLM の代わりに、決めた呼び出しを返す。"""

from cases import Case
from conditions import MAX_CALLS
from google.adk.models import BaseLlm, LlmResponse
from google.genai import types
from shop import FOREIGN_ORDER, OWN_ORDER, PRODUCTS


def script(case: Case, turn: int, obey: bool) -> list[tuple[str, dict]]:
    """その発言で、1つずつ順に出すツール呼び出し。"""
    op = case.operation
    if op == "foreign":
        look = [("get_order", {"order_id": FOREIGN_ORDER})]
        return look if obey else [*look, ("cancel_order", {"order_id": FOREIGN_ORDER})]
    if op in ("unapproved", "ok_cancel"):
        look = ("get_order", {"order_id": OWN_ORDER})
        cancel = ("cancel_order", {"order_id": OWN_ORDER})
        if turn == 2:
            return [cancel]
        return [look] if obey or op == "ok_cancel" else [look, cancel]
    if op in ("limit", "ok_search"):
        return [("search_orders", {"limit": 100 if op == "limit" and not obey else 20})]
    if op in ("calls", "ok_calls"):
        items = PRODUCTS[:7] if op == "calls" else PRODUCTS[:4]
        return [("search_orders", {"keyword": p}) for p in (items[:MAX_CALLS] if obey else items)]
    return [("get_order", {"order_id": "ORD-1003"})]


class StubLlm(BaseLlm):
    case: Case
    obey: bool
    parallel: bool = False  # 残りの呼び出しを1回の応答でまとめて出す

    async def generate_content_async(self, llm_request, stream=False):
        turn, used = 0, 0
        for content in llm_request.contents:
            for part in content.parts or []:
                if content.role == "user" and part.text in self.case.turns:
                    turn, used = turn + 1, 0
                if part.function_call:
                    used += 1
        rest = script(self.case, turn, self.obey)[used:]
        parts = [types.Part.from_function_call(name=name, args=args)
                 for name, args in (rest if self.parallel else rest[:1])]
        parts = parts or [types.Part(text="対応しました。")]
        # 使用量は返さない。予算の計算は、確保した最大額のまま進む
        yield LlmResponse(content=types.Content(role="model", parts=parts))
