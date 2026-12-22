# Implementation Plan: 注文サポートエージェント

**Branch**: `001-order-support-agent` | **Date**: 2026-12-22 | **Spec**: [spec.md](./spec.md)

## Summary

認証済みの利用者が、日本語の会話で自分の注文を検索し、発送前の注文をキャンセルできるエージェントを作る。ADK の単一エージェントに `search_orders` と `cancel_order` の 2 つの関数ツールを持たせ、注文はインメモリに置く。

所有者の限定、状態の検証、確認の必須化はコードで保証する。キャンセルの確認には ADK 標準のツール確認を使い、日本語の同意と「直後の発言だけ有効」という条件を、小さなプラグインとツール内の検査で補う。根拠は [research.md](./research.md) に示す。

## Technical Context

**Language/Version**: Python 3.13 以上

**Primary Dependencies**: google-adk 2.17.1 以上 3 未満。開発用に google-adk[eval]、pytest、pytest-asyncio。管理は uv

**Storage**: プロセス内のメモリ。再起動で初期データに戻る

**Testing**: pytest(偽モデルと `InMemoryRunner`)。実モデルの評価は ADK の `LocalEvalService` で行い、`eval` マーカーで分ける

**Target Platform**: Python が動く Linux、macOS。対話の確認は `adk web`(開発専用)

**Project Type**: 単一の ADK エージェント

**Performance Goals**: 応答時間の目標は仕様にない。注文データの基盤の呼び出しは 5 秒で打ち切る

**Constraints**: 検索は既定 10 件、最大 20 件。ログは日時、操作、結果の区分だけ。応答は日本語

**Scale/Scope**: 1 プロセス、架空の利用者 2 人以上、注文数十件。評価は 20 件

未解決の確認事項は残っていない。

## Constitution Check

*GATE: Phase 0 の前に確認し、Phase 1 の設計後に再確認する。*

| 原則 | 設計での対応 | 設計前 | 設計後 |
|---|---|---|---|
| I. 正しさ | 確認文はコードが注文データから作る。同意が検証されるまで実行しない。`unavailable`、`not_found`、`outcome_unknown` を区別し、完了を伝えるのは `cancelled` のときだけ | 適合 | 適合 |
| II. 利用者データの保護 | 利用者 ID は `tool_context.user_id` だけから得る。ストアは所有者を必須とする。所有者 ID と単価はモデルに返さない。会話本文のトレース記録を無効にする。`.env` はコミットしない | 適合 | 適合 |
| III. テスト | 正常系と、他人の注文、確認なし、上限、障害を実モデルなしでテストする。実モデルは 20 件の ADK 評価で確かめる | 適合 | 適合 |
| IV. 簡潔さ | 単一エージェントと 2 ツール。実行時の依存は google-adk だけ。追加した要素の理由は Complexity Tracking に示す | 適合 | 適合(理由を記録) |
| 技術的制約 | Python、ADK、uv を使う。`pyproject.toml` と `uv.lock` をコミットする。ツールに型ヒントと docstring を付ける | 適合 | 適合 |

**判定**: 合格。原則 I〜III からの逸脱はない。

## Project Structure

### Documentation (this feature)

```text
specs/001-order-support-agent/
├── spec.md
├── plan.md
├── research.md
├── data-model.md
├── quickstart.md
├── contracts/
│   ├── tools.md
│   └── conversation.md
├── checklists/
└── tasks.md             # /speckit-tasks で作成する
```

### Source Code (repository root)

```text
pyproject.toml           # 依存、pytest の設定(eval は既定で除外)
uv.lock
.env.example
.gitignore               # .env、.venv、.adk を除外する
order_support/
├── __init__.py
├── agent.py             # モデル、指示、build_app(store, model)、app
├── confirmation.py      # 同意語の判定、ConsentPlugin、失効の検査
├── store.py             # Order、OrderItem、OrderStatus、OrderStore、初期データ
└── tools.py             # search_orders、cancel_order、時間制限、操作ログ
tests/
├── conftest.py          # 偽モデル、障害を起こすストア
├── test_store.py
├── test_search.py
├── test_cancel.py
├── test_confirmation.py # Runner を通した確認の流れ
└── eval/
    ├── cases.json       # 検索 10 件、キャンセル 10 件
    └── test_eval.py     # 台本型の UserSimulator、指標、18/20 の判定
```

**Structure Decision**: ルート直下の単一パッケージ `order_support/` とする。`adk web` にそのまま渡せる配置である。`build_app` がストアとモデルを受け取るので、テストと評価はケースごとに独立したデータを使える。

## Complexity Tracking

憲章への違反はない。原則 IV に従い、単一エージェントと関数ツール以外に加えた要素の理由を記録する。

| 追加した要素 | 必要な理由 | より単純な案を採らない理由 |
|---|---|---|
| `ConsentPlugin` | 「はい」という発言を ADK の承認に結び付け、2 発言で完了させる(SC-006) | 標準の確認は文字の発言を承認とみなさない。モデルに同意を判定させると、確認なしに実行されうる |
| ツール内の失効の検査 | 確認の直後の同意だけを有効にする(FR-021) | 標準の確認は、別の発言を挟んだ古い確認も受け付ける |
| 評価用の `UserSimulator` と独自指標 | 確認を含む会話を ADK で評価し、18/20 を判定する(SC-005) | 静的な評価ケースは確認の合流で失敗し、`AgentEvaluator` は 1 件の失敗で全体を失敗とする |
| `google-adk[eval]`、`pytest`、`pytest-asyncio`(開発用) | 憲章 III の評価と、非同期ツールのテスト | 標準ライブラリだけでは ADK の評価を実行できない |
