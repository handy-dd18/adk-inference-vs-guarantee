# adk-inference-vs-guarantee

雑な指示でモデルが推察して作ったコードと、決定論的なガードで固めたコードを比べた実験の記録。
題材は、注文の検索とキャンセルができる ADK（Python）のエージェント。結果は [REPORT.md](REPORT.md) にある。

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
```

`rough/` のコードには、他人の注文を操作できるなどの問題がそのまま残っている。実際のサービスには使わないこと。
