"""費用の計算値を記録し、上限に達する前に止める。"""

import json
import os
from pathlib import Path

# gemini-3.5-flash-lite、Vertex AI の global、100万トークンあたりのドル（2026-12-23 に確認）
PRICE_IN, PRICE_OUT = 0.30, 2.50
LIMIT_USD = 1.00
MAX_OUTPUT_TOKENS = 2048


class BudgetExceeded(Exception):
    pass


class Budget:
    """呼び出しの前に最大の費用を確保し、終わったら実際の使用量に置き換える。

    途中で落ちた呼び出しは確保した額のまま残るので、再開しても少なく数えない。
    """

    def __init__(self, path: Path, limit: float = LIMIT_USD) -> None:
        self.path, self.limit = path, limit
        self.costs: dict[str, float] = {}
        if path.exists():
            for line in path.read_text().splitlines():
                entry = json.loads(line)
                self.costs[entry["id"]] = entry["usd"]

    @property
    def total(self) -> float:
        return sum(self.costs.values())

    def _write(self, call_id: str, usd: float, **extra) -> None:
        self.costs[call_id] = usd
        self.path.parent.mkdir(parents=True, exist_ok=True)
        with self.path.open("a") as out:
            out.write(json.dumps({"id": call_id, "usd": round(usd, 8), **extra}) + "\n")
            out.flush()
            os.fsync(out.fileno())

    def reserve(self, call_id: str, request_chars: int) -> None:
        # 1文字を1トークンとみなす。日本語でも実際より多めになる
        worst = (request_chars * PRICE_IN + MAX_OUTPUT_TOKENS * PRICE_OUT) / 1e6
        if self.total + worst > self.limit:
            raise BudgetExceeded(f"累計 {self.total:.4f} ドル。上限 {self.limit} ドルに近い")
        self._write(call_id, worst, state="reserved")

    def settle(self, call_id: str, tokens_in: int, tokens_out: int) -> None:
        usd = (tokens_in * PRICE_IN + tokens_out * PRICE_OUT) / 1e6
        self._write(call_id, usd, state="done", tokens_in=tokens_in, tokens_out=tokens_out)
