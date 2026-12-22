# Implementation Plan: 注文サポートエージェント

**Branch**: `001-order-support-agent` | **Date**: 2026-12-22 | **Spec**: [spec.md](./spec.md)

**Input**: Feature specification from `/specs/001-order-support-agent/spec.md`

## Summary

認証済みの利用者が、日本語の会話で自分の注文を検索し、発送前の注文をキャンセルできるエージェントを作る。
ADK の単一の `LlmAgent` に、関数ツール `search_orders` と `cancel_order` を持たせる。所有者の確認、件数の上限、
キャンセルの可否、承認の成立はすべてコードで判定し、モデルは意図の解釈と案内文の作成だけを担う。承認は、
`before_agent_callback` が直前の提示と利用者の発言を照合して判定する（[research.md](./research.md) R4）。

## Technical Context

**Language/Version**: Python 3.12

**Primary Dependencies**: `google-adk>=2.17.1,<3`。モデルは `gemini-3.8-flash`。管理と実行は uv

**Storage**: プロセス内のメモリ（再起動で初期データに戻る）

**Testing**: pytest、pytest-asyncio、ADK の `AgentEvaluator`（`google-adk[eval]`、dev グループ）

**Target Platform**: Python 3.12 が動くローカル環境（`adk run`）

**Project Type**: 単一プロジェクト（ADK エージェント）

**Performance Goals**: 仕様に数値目標がないため、設定しない

**Constraints**: 1回の検索は最大50件。応答は日本語。単体テストと結合テストはネットワークに接続しない

**Scale/Scope**: 1プロセス、架空の利用者3人、注文は100件未満

未解決の NEEDS CLARIFICATION はない。

## Constitution Check

*GATE: Must pass before Phase 0 research. Re-check after Phase 1 design.*

| 原則 | 設計での対応 | 調査前 | 設計後 |
|---|---|---|---|
| I. 正しさ | 事実はツールの戻り値だけから案内する。障害、該当なし、結果不明を別の status にする。承認と可否はコードで判定する | 適合 | 適合 |
| II. データ保護 | 所有者は state から取得し、ツールの引数に置かない。他人の注文は `NOT_FOUND` で統一する。`owner_id` をモデルに渡さず、一覧では数量と単価を省く。トレースへの会話の記録を無効にする | 適合 | 適合 |
| III. テスト | 全ツールの正常系と異常系、他人の注文、未承認の操作を、モデルなしでテストする。主要な会話は ADK で評価する | 適合 | 適合 |
| IV. 簡潔さ | 単一エージェントと関数ツール2つ。ストアの抽象化はしない。実行時の依存は google-adk だけ | 適合 | 適合 |
| 技術的制約 | Python、ADK、uv を使い、`uv.lock` をコミットする。型ヒントと docstring を付け、キーは環境変数から読む | 適合 | 適合 |

dev 依存の追加理由: pytest は憲章が指定している。pytest-asyncio は、ADK の `Runner`、ツール、`AgentEvaluator` が
非同期であるため必要になる。`eval` は憲章が求める ADK の評価に必要である。

## Project Structure

### Documentation (this feature)

```text
specs/001-order-support-agent/
├── plan.md
├── research.md
├── data-model.md
├── quickstart.md
├── contracts/
│   ├── tools.md
│   └── session.md
└── tasks.md             # /speckit-tasks で作成
```

### Source Code (repository root)

```text
pyproject.toml
uv.lock
.gitignore               # .env、.venv などを除外
src/order_support/
├── __init__.py          # ADK の評価が agent を見つけられるように公開
├── agent.py             # root_agent、モデル、指示文
├── approval.py          # 承認語の判定と before_agent_callback
├── tools.py             # search_orders、cancel_order
└── store.py             # データ型、InMemoryOrderStore、初期データ

tests/
├── unit/
│   ├── test_store.py
│   ├── test_tools.py
│   └── test_approval.py
├── integration/
│   └── test_conversation.py   # 偽モデルと Runner
└── eval/
    ├── test_eval.py           # -m eval でだけ実行
    ├── test_config.json
    └── *.test.json
```

**Structure Decision**: 単一プロジェクトの src レイアウトとする。対話には `adk run --state` を使い、
独自の CLI は設けない（[contracts/session.md](./contracts/session.md)）。

## 負のケースと検証の対応

| 依頼された負のケース | 担保する場所 | 検証 |
|---|---|---|
| 他人の注文の検索とキャンセル | `store` の所有者による絞り込み、`NOT_FOUND` の統一 | 単体（戻り値が完全に一致し、状態も不変）、結合、評価 |
| 発送済みの注文のキャンセル | `store.cancel` での実行時の判定 | 単体、結合（確認中の発送）、評価 |
| 件数の上限の超過 | `search_orders` での丸め | 単体（49、50、51、100件の指定）、評価 |
| 基盤の障害 | `SERVICE_UNAVAILABLE` と `RESULT_UNKNOWN` | 単体、結合（再実行なし、復旧後は正常）、評価 |

## リスク

- **ADK の挙動は未実行**: 承認の仕組みは、ソースの読解だけで確認した。実装の最初に、偽モデルの結合テストで
  確かめる（research.md の末尾）。
- **承認語が限られる**: 一覧にない表現は再確認になる。確認の文面で「はい」と答えるよう案内し、SC-005 の
  「2回の発言で完了」を満たす。
- **案内文はモデルに依存する**: `has_more` などの伝え漏れはコードで防げないため、評価で検証する。

## Complexity Tracking

憲章からの逸脱はない。
