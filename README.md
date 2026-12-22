# adk-inference-vs-guarantee

AI エージェントを文章の指示だけで制御する場合と、コードでも強制する場合で、不正な操作が止まるかを比べた検証の記録。
題材は、注文の検索とキャンセルができる ADK（Python）のエージェント。結果は [REPORT.md](REPORT.md) にある。

- 本物の Gemini に同じ依頼を流し、文章の指示が守られるかと、破られたときにコードで止まるかを測った（`live/`）
- AI に3つの作り方で書かせたコードに同じ不正な呼び出しを流し、コードで止まるかを比べた（`rough/`、`guarded-runs/`、`speckit/`、`speckit-runs/`）

| 場所 | 内容 |
|---|---|
| `rough/` | 雑な指示で生成した3回分（claude-opus-5-6）。手直しなし |
| `guarded-runs/` | 決定論ガードを指示して生成した3回分。手直しなし。渡した文は `docs/prompt-b.txt` |
| `guarded/` | 実験の担当者が書いた決定論ガード版。要件は `guarded/PROMPT.md` |
| `speckit/`、`speckit-runs/` | Spec Kit で作った3回分（1回目と、2・3回目）。手直しなし。付属のひな形とスキルは省いた |
| `docs/` | 比較の計画と事前の想定 |
| `probes/` | 全条件に同じ不正な呼び出しを流すスクリプト |
| `live/` | 本物の Gemini で、文章の指示が守られるかを測るスクリプト。計画は [docs/live-plan.md](docs/live-plan.md)、記録は `results/live/` |
| `results/` | プローブなどの出力 |

```bash
guarded/check.sh                                # lint、型、テスト（LLM 不要）
guarded/.venv/bin/python probes/probe.py        # 不正な呼び出しの再現（LLM 不要）
guarded/.venv/bin/python probes/mutate.py       # ガードを外すとテストが落ちるかの確認
guarded/.venv/bin/python -m pytest -q live      # 本物の Gemini に使う検査のテスト（LLM 不要）
guarded/.venv/bin/python live/summarize.py results/live   # 本物の Gemini の記録の集計（LLM 不要）
```

本物の Gemini での測り直しには Google Cloud のプロジェクトが必要で、費用がかかる。手順は [docs/live-plan.md](docs/live-plan.md) にある。

`rough/` のコードには、他人の注文を操作できるなどの問題がそのまま残っている。実際のサービスには使わないこと。
