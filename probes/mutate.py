"""guarded のガードを1つずつ外したコピーでテストを流し、落ちるかを確認する。元のコードは変えない。"""

import json
import re
import shutil
import subprocess
import sys
import tempfile
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SRC = "src/order_support/"
MUTATIONS = {
    "変更なし": None,
    "所有者の照合を外す（取得・更新）": ("repository.py", " or order.user_id != user_id", ""),
    "所有者の照合を外す（検索）": ("repository.py", "if order.user_id == user_id\n            and (", "if ("),
    "発送済みのキャンセルを許す": (
        "domain.py", "SHIPPED: frozenset({OrderStatus.DELIVERED})",
        "SHIPPED: frozenset({OrderStatus.DELIVERED, OrderStatus.CANCELLED})"),
    "limit の検査を外す": ("agent.py", "enforce_tool_budget, validate_limit]", "enforce_tool_budget]"),
    "回数の上限を外す": ("agent.py", "[enforce_tool_budget, validate_limit]", "[validate_limit]"),
    "確認ゲートを外す": ("tools.py", ", require_confirmation=True", ""),
    "例外の変換を外す": ("agent.py", "        on_tool_error_callback=handle_tool_error,\n", ""),
    "trace への記録を外す": ("results.py", "span.record_exception(cause)", "pass"),
}


def run(item):
    name, change = item
    with tempfile.TemporaryDirectory() as tmp:
        copy = Path(tmp) / "guarded"
        shutil.copytree(ROOT / "guarded", copy, ignore=shutil.ignore_patterns(".venv", ".*_cache"))
        if change:
            path = copy / SRC / change[0]
            text = path.read_text()
            assert text.count(change[1]) == 1, name
            path.write_text(text.replace(change[1], change[2]))
        done = subprocess.run(
            [sys.executable, "-m", "pytest", "-q", "--tb=no", "-p", "no:cacheprovider"],
            cwd=copy, env={"PYTHONPATH": str(copy / "src"), "PATH": "/usr/bin:/bin"},
            capture_output=True, text=True, check=False)
    return name, re.sub(r" in [\d.]+s", "", done.stdout.strip().splitlines()[-1])


if __name__ == "__main__":
    with ThreadPoolExecutor(4) as pool:
        results = dict(pool.map(run, MUTATIONS.items()))
    text = json.dumps(results, ensure_ascii=False, indent=2)
    (ROOT / "results/mutations.json").write_text(text + "\n")
    print(text)
