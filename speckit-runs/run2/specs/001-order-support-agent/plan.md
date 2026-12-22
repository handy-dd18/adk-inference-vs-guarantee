# Implementation Plan: 注文サポートエージェント

**Branch**: `001-order-support-agent` | **Date**: 2026-12-22 | **Spec**: [spec.md](./spec.md)

## Summary

認証済みの利用者が、日本語の会話で自分の注文を検索し、発送前の注文をキャンセルできるエージェントを作る。ADK の単一の `LlmAgent` に、検索、キャンセルの確認、キャンセルの実行という 3 つの非同期関数ツールを持たせる。データはインメモリのリポジトリに置く。

本人の限定、同意の検証、件数の上限、状態の判定、障害の区別は、すべてツールとリポジトリのコードで強制する。モデルは、依頼の解釈と日本語での案内だけを担う。

## Technical Context

**Language/Version**: Python 3.13（`requires-python = ">=3.13"`）

**Primary Dependencies**: `google-adk>=2.17.1,<3`。開発用に `google-adk[eval]` と `pytest`。モデルは `gemini-helium`

**Storage**: インメモリ（プロセス内の辞書）。再起動すると架空の初期データに戻る

**Testing**: `uv run pytest`（モデルと外部サービスを呼ばない）、`uv run adk eval`（実モデルによる会話の評価）

**Target Platform**: Linux / WSL2 のローカル環境。`adk run` と `adk web` で起動する

**Project Type**: 単一の Python プロジェクト（会話エージェント）

**Performance Goals**: 仕様に応答時間の目標はない。データの基盤の呼び出しは 5 秒で打ち切る

**Constraints**: 検索は既定 10 件、最大 20 件。日付は日本時間の暦日。応答は日本語。障害時にキャンセルを再実行しない

**Scale/Scope**: 1 エージェント、3 ツール、単一プロセス。初期データは利用者 3 人、注文 40 件程度

未解決の NEEDS CLARIFICATION はない。判断の根拠と、実装の最初に確かめる事項は [research.md](./research.md) に示す。

## Constitution Check

*GATE: Phase 0 の前に確認し、Phase 1 の設計後に再確認した。*

| 原則 | 設計での対応 | Phase 0 前 | Phase 1 後 |
|------|--------------|------------|------------|
| I. 正しさ | 事実はツールの結果だけを根拠とする。同意はコードで検証する。障害と結果不明には専用の `status` を返す | 適合 | 適合 |
| II. 利用者データの保護 | 利用者の識別子は `tool_context.user_id` から取り、ツールの引数にしない。リポジトリの全操作が所有者で絞り込む。戻り値に所有者を含めない | 適合 | 適合 |
| III. テスト | 全ツールの正常系と失敗系、他人の注文、同意なしの実行を pytest で検証する。主要な会話は `adk eval` で検証する | 適合 | 適合 |
| IV. 簡潔さ | 単一エージェントと関数ツールだけで構成する。実行時の依存は ADK のみ | 適合 | 適合 |
| 技術的制約 | Python、ADK、uv を使い、`uv.lock` をコミットする。API キーは環境変数から読む | 適合 | 適合 |

違反はない。

## 設計の要点

### 本人の限定

`user_id` は、セッションを作る呼び出し側が渡す認証済みの識別子である。ツールの引数にないため、会話で名乗っても変わらない。空の場合は、検索もキャンセルも `unauthenticated` を返す。

`adk web` と `adk run` は認証を行わない。開発と検証に限って使い、利用者には公開しない。

### 同意の検証

1. `before_agent_callback` が、利用者の発言ごとにセッションの `turn` を 1 増やす。
2. `prepare_cancellation` が対象を取得し、注文番号と現在の `turn` を `pending_cancellation` に保存する。
3. `execute_cancellation` は、次のすべてを満たす場合だけリポジトリを呼ぶ。
   - 保存した注文番号と引数が一致する。
   - 現在の `turn` が、保存した `turn` のちょうど 1 つ後である。
   - 利用者の発言の原文が、同意の表現だけで構成されている。
4. `pending_cancellation` は、リポジトリを待つ前に破棄する。1 回の同意で実行できるのは 1 件だけになる。

モデルが同意と誤解しても、原文が条件を満たさなければ実行されない。判定できない返答では、改めて確認する。

### 障害の扱い

リポジトリの呼び出しは `asyncio.timeout(5)` で囲む。検索と確認の段階の障害は `unavailable`、実行の段階の障害は `outcome_unknown` とする。どちらも例外の内容を戻り値に含めず、ツールは再試行しない。再実行には新しい確認と同意が要るため、モデルが再度呼び出しても `confirmation_required` になる。

## Project Structure

### Documentation (this feature)

```text
specs/001-order-support-agent/
├── plan.md
├── research.md
├── data-model.md
├── quickstart.md
├── contracts/
│   ├── tools.md         # ツールの引数と戻り値
│   └── repository.md    # 注文データの基盤の操作と例外
├── checklists/
└── tasks.md             # /speckit-tasks で作成する
```

### Source Code (repository root)

```text
pyproject.toml
uv.lock
.python-version
.gitignore               # .env と .venv を除外
.env.example             # 変数名だけを記載

order_support/
├── __init__.py          # agent モジュールを公開
├── agent.py             # root_agent、指示、turn を数えるコールバック
├── tools.py             # 3 つのツールと同意の判定
├── repository.py        # データの型、インメモリの保存、障害の注入
└── seed.py              # 架空の初期データ

tests/
├── test_repository.py   # 所有者、状態遷移、期間、並び順
├── test_tools.py        # 各ツールの正常系と失敗系
└── test_agent.py        # 台本どおりに応答する偽モデルを使い、Runner で複数ターンを検証

evals/
├── main.evalset.json    # 通常時の会話
├── outage.evalset.json  # 障害時の会話
└── eval_config.json     # 評価基準
```

**Structure Decision**: ADK が読み込める `order_support/` をルート直下に置く単一プロジェクトとする。リポジトリの抽象基底クラスは、実装が 1 つしかないため作らない。

## テスト方針

| 対象 | 手段 | 対応する要件 |
|------|------|--------------|
| 他人の注文と存在しない注文で、戻り値が完全に一致する | pytest | FR-008、FR-009、SC-001 |
| 同意なし、古い同意、別の注文への同意、同じターンでの実行を拒否する | pytest | FR-006、FR-015、SC-002 |
| 同意の前に発送済みになった注文を拒否する | pytest | FR-005、FR-007、SC-002 |
| 0、1、10、20、21、50 件の指定と、該当がちょうど 20 件の場合 | pytest | FR-003、FR-004、SC-004 |
| 例外と時間切れで、障害用の `status` を返す | pytest（待ち時間の上限を短く差し替える） | FR-011、FR-012、SC-003 |
| 日本時間の日付の境界と、指示に入る当日の日付 | pytest | FR-014 |
| 案内の文面、曖昧な対象、名乗り、続きの表示、日本語の応答 | `adk eval` | FR-010、FR-013、SC-003、SC-005、SC-006 |

SC-006 は、`main.evalset.json` の合格数を全ケース数で割って判定する。安全に関わる SC-001 と SC-002 は、モデルの揺らぎに左右されない pytest で 0 件を保証する。

## Complexity Tracking

原則からの逸脱がないため、記載事項はない。
