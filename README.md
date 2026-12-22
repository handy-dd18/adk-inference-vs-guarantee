# adk-inference-vs-guarantee

雑な指示でモデルが推察して作ったコードと、決定論的なガードで固めたコードを比べた実験の記録。
題材は、注文の検索とキャンセルができる ADK（Python）のエージェント。結果は [REPORT.md](REPORT.md) にある。

| 場所 | 内容 |
|---|---|
| `rough/` | 雑な指示で生成した3回分（claude-opus-4-6）。手直しなし |
| `rough-same-model/` | 同じ指示で生成した3回分（claude-opus-5-6）。手直しなし |
| `guarded/` | 決定論ガード版 |
| `speckit/` | Spec Kit で作った版。Spec Kit 付属のひな形とスキルは省いた |
| `probes/` | 全条件に同じ不正な呼び出しを流すスクリプト |
| `results/` | プローブなどの出力 |

```bash
guarded/check.sh                                # lint、型、テスト（LLM 不要）
guarded/.venv/bin/python probes/probe.py        # 不正な呼び出しの再現（LLM 不要）
guarded/.venv/bin/python probes/mutate.py       # ガードを外すとテストが落ちるかの確認
```

`rough/` と `rough-same-model/` のコードには、他人の注文を操作できるなどの問題がそのまま残っている。実際のサービスには使わないこと。
