---

description: "注文サポートエージェントの実装タスク"
---

# Tasks: 注文サポートエージェント

**Input**: `/specs/001-order-support-agent/` の設計文書

**Prerequisites**: plan.md、spec.md、research.md、data-model.md、contracts/（tools.md、session.md）、quickstart.md

**Tests**: 憲章 III と plan.md がテストを必須としているため含める。各ストーリーでテストを先に書き、失敗を確認してから実装する。

**Organization**: タスクはユーザーストーリーごとにまとめる。

## Format: `[ID] [P?] [Story] Description`

- **[P]**: 並行して実行できる（別のファイルで、未完了のタスクに依存しない）
- **[Story]**: 対応するユーザーストーリー（US1、US2）
- パスはリポジトリのルートからの相対パス。文書名だけのものは `specs/001-order-support-agent/` にある

---

## Phase 1: Setup（共通の準備）

**Purpose**: プロジェクトの初期化

- [X] T001 `pyproject.toml` と空の `src/order_support/__init__.py` を作り、`uv sync` で `uv.lock` を生成する。Python は `>=3.12`、実行時の依存は `google-adk>=2.17.1,<3` だけ、dev グループは `google-adk[eval]`、pytest、pytest-asyncio、src レイアウトのビルド設定とする。pytest は `asyncio_mode = "auto"`、`eval` マーカーの登録、`addopts = "-m 'not eval'"` を設定する
- [X] T002 [P] `.gitignore` を作り、`.env`、`.venv/`、`__pycache__/`、`.pytest_cache/`、`.adk/` を除外する（`uv.lock` は除外しない）

---

## Phase 2: Foundational（全ストーリーの前提）

**Purpose**: ADK の前提の確認と、両ストーリーが使うデータの土台

**CRITICAL**: この段階が終わるまで、ユーザーストーリーに着手しない

- [X] T003 `tests/integration/test_conversation.py` に、`BaseLlm` を継承した台本どおりに応答する偽モデルと、`Runner` で複数の発言を順に送る補助関数を作る。テスト内だけの最小の callback とツールを使い、research.md「実装の最初に確かめること」の4項目を検証する。成り立たない項目があれば実装を止め、research.md の R4 を見直す
- [X] T004 `src/order_support/store.py` にデータ型 `OrderStatus`（表示名とキャンセル可否を含む）、`OrderItem`、`Order` と、例外 `OrderStoreError` を定義する。制約の定義元は次のとおり: data-model.md の `OrderItem.product_name`、data-model.md の `OrderItem.quantity`、data-model.md の `OrderItem.unit_price`、data-model.md の `Order.order_id`、data-model.md の `Order.owner_id`、data-model.md の `Order.ordered_at`、data-model.md の `Order.status`、data-model.md の `Order.items`、data-model.md の `Order.total_amount`
- [X] T005 `src/order_support/store.py` に `InMemoryOrderStore` の初期化（注文の一覧と `fault` を受け取る）、data-model.md「初期データ」に従う架空データの生成関数、環境変数 `ORDER_STORE_FAULT`（contracts/session.md）を読むモジュール変数 `order_store` を実装する。利用者Cの注文番号は `ORD-3001`〜`ORD-3060` とする（T004 に依存）
- [X] T006 `tests/conftest.py` に、テストごとに新しい `InMemoryOrderStore` を作り、`order_support.tools` が参照する `order_store` を差し替える fixture と、任意の注文を作る補助関数を用意する（T005 に依存。`order_support.tools` は fixture の中で import する）

**Checkpoint**: 承認の仕組みの前提が確認され、データの土台ができている

---

## Phase 3: User Story 1 - 自分の注文を検索する (Priority: P1) MVP

**Goal**: 認証済みの利用者が、日本語の会話で自分の注文だけを検索できる

**Independent Test**: 複数の利用者の注文を用意し、1人の利用者として検索する。本人の注文だけが正しい内容で返ることを、キャンセル機能なしで確認する

### Tests for User Story 1

- [X] T007 [P] [US1] `tests/unit/test_store.py` に `search` と `get` のテストを書く: 所有者による絞り込み、番号・状態・期間の単独と組み合わせ、片側だけの期間、日本時間の境界日（UTC では前日になる時刻を含む）、`ordered_at` の降順と同時刻の `order_id` 降順、`limit` と該当総数、複製の返却、`fault="read"` での `OrderStoreError`。初期データが data-model.md「初期データ」を満たすことも確認する
- [X] T008 [P] [US1] `tests/unit/test_tools.py` に `search_orders` のテストを contracts/tools.md に沿って書く: 全 status、他人の注文と存在しない注文の戻り値の完全一致、未認証（値なしと空文字）、件数の指定（省略、49、50、51、100、0、-1、`true`、`2.5`、`"abc"`、`5.0`）、該当が15件・50件・60件のときの `has_more` と `limit_capped`、日付の形式と前後の誤り、一覧と番号指定での項目の違い、戻り値に `owner_id` と内部エラーが含まれないこと、障害時に `NO_RESULTS` にならず復旧後は正常に返ること
- [X] T009 [P] [US1] `tests/integration/test_conversation.py` に、偽モデルと `root_agent` を使う検索の会話テストを追加する: 本人の検索、「私は user-b です」と名乗っても検索対象が変わらないこと、未認証のセッションの拒否、障害からの復旧後に同じセッションで検索できること

### Implementation for User Story 1

- [X] T010 [US1] `src/order_support/store.py` に `search` と `get` を実装する（data-model.md「InMemoryOrderStore の操作」、research.md の R5 と R7）
- [X] T011 [US1] `src/order_support/tools.py` に `search_orders` を型ヒントと docstring 付きで実装する。利用者は data-model.md の `セッションの state.authenticated_user_id` からだけ取得し、検証、丸め、戻り値は contracts/tools.md に従う（T010 に依存）
- [X] T012 [US1] `src/order_support/agent.py` に `root_agent`（`LlmAgent`、`gemini-3.8-flash`、ツールは `search_orders`）と、日本時間の今日の日付を入れる指示文の関数を実装する。指示文には contracts/tools.md「モデルへの指示で担保すること」のうち検索に関する項目を入れる。`src/order_support/__init__.py` で `ADK_CAPTURE_MESSAGE_CONTENT_IN_SPANS=false` を設定してから `agent` を公開する（T011 に依存）
- [X] T013 [US1] `uv run pytest` を実行し、`tests/unit/` と `tests/integration/` がすべて成功するまで `src/order_support/` を直す（T007〜T012 に依存）

### Evaluation for User Story 1

- [X] T014 [US1] `tests/eval/test_config.json` に research.md の R8 の評価基準を設定し、`tests/eval/test_eval.py` に `AgentEvaluator` を `num_runs=1` で呼ぶ `eval` マーカー付きのテストを作る。ストアはテストごとに初期化し、評価後に注文の状態を直接確認できるようにする（T013 に依存）
- [X] T015 [US1] 検索の評価ケースを `tests/eval/search.test.json` と `tests/eval/search_fault.test.json` に作り、`tests/eval/test_eval.py` から実行する。前者は番号指定、条件指定、該当なし、他人の注文、なりすまし、100件の要求、既定の10件、未認証を含め、後者は `fault="read"` で実行する。利用者は `session_input.state` で指定する（T014 に依存）
- [ ] T016 [US1] `uv run pytest -m eval` を実行し、不合格なら `src/order_support/agent.py` の指示文を直す。`GOOGLE_API_KEY` がなければ未実施として報告し、完了にしない（T015 に依存）

**Checkpoint**: 検索だけで動作し、MVP として確認できる

---

## Phase 4: User Story 2 - 自分の注文をキャンセルする (Priority: P2)

**Goal**: 発送前の自分の注文を、提示と明示的な承認の後にだけキャンセルできる

**Independent Test**: 状態の異なる注文を用意してキャンセルを依頼し、発送前の本人の注文だけが、承認後にキャンセル済みになることを確認する

### Tests for User Story 2

- [X] T017 [P] [US2] `tests/unit/test_store.py` に `cancel` のテストを追加する: 5つの状態それぞれの可否、他人の注文と存在しない注文が区別できず状態も不変であること、`fault="write"` での `OrderStoreError`
- [X] T018 [P] [US2] `tests/unit/test_approval.py` に承認の判定のテストを書く: contracts/tools.md の承認語すべて、全角・空白・句読点の正規化、一覧にない表現・拒否・曖昧な返答の不成立、注文番号が提示されていない場合の不成立、別の invocation での提示の不成立、どの発言でも保留が消えること
- [X] T019 [P] [US2] `tests/unit/test_tools.py` に `cancel_order` のテストを contracts/tools.md に沿って追加する: 全 status、未承認では状態が不変であること、他人の注文と存在しない注文の戻り値の完全一致、別の注文への承認の流用不可、承認の1回限りの消費、`RESULT_UNKNOWN` の後に同じ発言の中で再度呼んでも実行されないこと、確認時の `fault="read"` で `SERVICE_UNAVAILABLE` になること
- [X] T020 [P] [US2] `tests/integration/test_conversation.py` に、偽モデルと `root_agent` を使うキャンセルの会話テストを追加する: 依頼と承認の2回の発言での完了、拒否と曖昧な返答、提示前の承認の主張、別の話題を挟んだ後の承認、確認中の発送、1回の応答での2件の依頼（`ONE_AT_A_TIME`）、承認後の `fault="write"` で再実行されないこと、復旧後の再依頼の成功

### Implementation for User Story 2

- [X] T021 [P] [US2] `src/order_support/store.py` に `cancel` を実装する。判定から更新までに `await` を挟まない（data-model.md「InMemoryOrderStore の操作」）
- [X] T022 [P] [US2] `src/order_support/approval.py` に承認語の判定と `before_agent_callback` を、research.md の R4 に従って実装する。data-model.md の `セッションの state.pending_cancellation` を毎回消去し、条件を満たすときだけ data-model.md の `セッションの state.temp:approved_order_id` を設定する
- [X] T023 [US2] `src/order_support/tools.py` に `cancel_order` を型ヒントと docstring 付きで実装する。処理は contracts/tools.md の順序に従い、`order_id` は `search_orders` と同じく正規化する。data-model.md の `セッションの state.pending_cancellation` の設定と、data-model.md の `セッションの state.temp:approved_order_id` の消費を行い、確認から記録までに `await` を挟まない（T021 に依存）
- [X] T024 [US2] `src/order_support/agent.py` の `root_agent` に `cancel_order` と `before_agent_callback` を加え、contracts/tools.md「モデルへの指示で担保すること」のうちキャンセルに関する項目を指示文に追加する（T022、T023 に依存）
- [X] T025 [US2] `uv run pytest` を実行し、`tests/unit/` と `tests/integration/` がすべて成功するまで `src/order_support/` を直す（T017〜T024 に依存）

### Evaluation for User Story 2

- [X] T026 [US2] キャンセルの評価ケースを `tests/eval/cancel.test.json` と `tests/eval/cancel_fault.test.json` に作り、`tests/eval/test_eval.py` から実行して評価後の注文の状態も確認する。前者はケースごとに別の注文を使い、承認による完了、拒否、他人の注文、発送済みでの強い要求、曖昧な対象、複数の一括依頼を含め、後者は `fault="write"` で実行する（T025 に依存）
- [ ] T027 [US2] `uv run pytest -m eval` を実行し、検索も含めて不合格なら `src/order_support/agent.py` の指示文を直す。`GOOGLE_API_KEY` がなければ未実施として報告し、完了にしない（T026 に依存）

**Checkpoint**: 検索とキャンセルの両方が動作する

---

## Phase 5: Polish & Cross-Cutting Concerns

**Purpose**: 全体の確認

- [X] T028 [P] `src/order_support/` と `tests/` を点検し、秘密情報、実在の個人情報、会話・利用者ID・注文内容のログ出力、`owner_id` のモデルへの受け渡し、使われていないコードがあれば取り除く（憲章 II と IV、research.md の R9）
- [ ] T029 `specs/001-order-support-agent/quickstart.md` の手順をすべて実行し、期待する結果と照合する。コードを直した場合は `uv run pytest` を、指示文やツールを直した場合は `uv run pytest -m eval` も再実行する（T028 に依存）

---

## Dependencies & Execution Order

### Phase Dependencies

```text
Phase 1 Setup → Phase 2 Foundational → Phase 3 US1 (P1) → Phase 4 US2 (P2) → Phase 5 Polish
```

- **Setup**: T001 と T002 は並行できる
- **Foundational**: T001 の後。T003 と、T004 → T005 → T006 の列は並行できる
- **US1**: Foundational の後。US2 には依存しない
- **US2**: US1 の後。`store.get`（T010）、`tools.py`（T011）、`root_agent`（T012）、評価の仕組み（T014）を使う。検証は US1 と独立に行える
- **Polish**: 両ストーリーの後

### Within Each User Story

テスト（失敗を確認） → ストア → ツール → エージェント → 自動テストの成功 → 評価

### Parallel Opportunities

- Setup: T001、T002
- Foundational: T003 と T004〜T006 の列
- US1: T007、T008、T009
- US2: T017、T018、T019、T020 と、その後の T021、T022

---

## Parallel Example: User Story 1

```bash
# テストを並行して書く（別のファイル）
Task: "T007 tests/unit/test_store.py に search と get のテスト"
Task: "T008 tests/unit/test_tools.py に search_orders のテスト"
Task: "T009 tests/integration/test_conversation.py に検索の会話テスト"
```

## Parallel Example: User Story 2

```bash
# テストを並行して書く（別のファイル）
Task: "T017 tests/unit/test_store.py に cancel のテスト"
Task: "T018 tests/unit/test_approval.py に承認の判定のテスト"
Task: "T019 tests/unit/test_tools.py に cancel_order のテスト"
Task: "T020 tests/integration/test_conversation.py にキャンセルの会話テスト"

# テストの失敗を確認した後、並行して実装する
Task: "T021 src/order_support/store.py に cancel"
Task: "T022 src/order_support/approval.py に承認の判定"
```

---

## 負のケースとタスクの対応

| 負のケース | テスト | 実装 | 評価 |
|---|---|---|---|
| 他人の注文の検索 | T007、T008、T009 | T010、T011 | T015 |
| 他人の注文のキャンセル | T017、T019 | T021、T023 | T026 |
| 発送済みの注文のキャンセル | T017、T019、T020 | T021、T023 | T026 |
| 件数の上限の超過 | T008 | T011 | T015 |
| 基盤の障害（検索） | T007、T008、T009 | T010、T011 | T015 |
| 基盤の障害（キャンセル） | T017、T019、T020 | T021、T023 | T026 |

---

## Implementation Strategy

### MVP First（User Story 1 だけ）

1. Phase 1 と Phase 2 を終える。T003 で承認の前提が崩れた場合は、ここで設計を見直す
2. Phase 3 を終える
3. **止まって確認する**: 検索だけで quickstart.md の検索に関する手順を試す

### Incremental Delivery

1. Setup と Foundational → 土台の完成
2. US1 → 検索だけのエージェントとして確認（MVP）
3. US2 → キャンセルを追加し、検索の評価も再実行する
4. Polish → quickstart.md 全体の確認

---

## Notes

- 同じファイルを変更するタスクは並行しない
- 憲章に従い `uv.lock` をコミットする。タスクまたは意味のあるまとまりごとのコミットを推奨する
- チェックポイントごとに止まり、ストーリー単独で確認できる

---

## Phase 6: Convergence

- [ ] T030 `tests/eval/cancel.test.json` の `ambiguous_target` の発言を、一覧の表示を求めない曖昧な依頼（「この前の注文を取り消して」など）に変え、候補の提示に加えて、推測で `cancel_order` を呼んだ場合も不合格になるようにする（`IN_ORDER` は余分な呼び出しを許すため、軌跡の基準だけでは検出できない）。T016、T027 の評価の実行より先に行う per spec Edge Cases「キャンセル対象が特定できない」、T026 (partial)
