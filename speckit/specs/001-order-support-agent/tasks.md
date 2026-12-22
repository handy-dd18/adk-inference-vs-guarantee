---

description: "注文サポートエージェントのタスク一覧"
---

# Tasks: 注文サポートエージェント

**Input**: `/specs/001-order-support-agent/` の設計ドキュメント

**Prerequisites**: plan.md、spec.md、research.md、data-model.md、contracts/tools.md、contracts/conversation.md、quickstart.md

**Tests**: 含める。憲章 III が正常系と異常系の自動テストと ADK の評価を必須とし、spec.md が負のケースを受け入れ条件としているため。各ストーリーでは、テストを先に書き、失敗することを確認してから実装する。

**Organization**: ユーザーストーリーごとにまとめ、ストーリー単位で実装と検証ができるようにする。

## Format: `[ID] [P?] [Story] Description`

- **[P]**: 並行して進められる(別のファイルで、未完了のタスクに依存しない)
- **[Story]**: 対応するユーザーストーリー(US1、US2)
- パスはプロジェクトのルートからの相対パス。`data-model.md`、`contracts/`、`research.md` は `specs/001-order-support-agent/` にある

---

## Phase 1: Setup(共通の準備)

**Purpose**: プロジェクトの初期化

- [X] T001 `pyproject.toml` と空の `order_support/__init__.py` を作り、`uv sync` で `uv.lock` を生成する。Python と依存の版は research.md R1 に従い、開発用の依存は dev グループに置く。pytest は `asyncio_mode = "auto"` とし、`eval` マーカーを登録して既定で除外する(`-m eval` の指定で実行できること)
- [X] T002 [P] `.env.example` を作り、空の `GOOGLE_API_KEY=` と `ADK_CAPTURE_MESSAGE_CONTENT_IN_SPANS=false` を書く(research.md R7)
- [X] T003 [P] `.gitignore` を作り、`.env`、`.venv`、`.adk`、`__pycache__`、`.pytest_cache` を除外する。`.env.example` と `uv.lock` は除外しない

---

## Phase 2: Foundational(全ストーリーの前提)

**Purpose**: 両ストーリーが使うデータ型、読み取り用のストア、テストの土台

**CRITICAL**: このフェーズが終わるまで、ユーザーストーリーの作業を始めない

- [X] T004 `order_support/store.py` に `OrderStatus`、`OrderItem`、`Order` を定義し、構築時に規則を検証する。各フィールドの規則は次の定義に従う: data-model.md の `Order.order_id`、data-model.md の `Order.owner_id`、data-model.md の `Order.ordered_on`、data-model.md の `Order.status`、data-model.md の `Order.items`、data-model.md の `Order.total`、data-model.md の `OrderItem.name`、data-model.md の `OrderItem.quantity`、data-model.md の `OrderItem.unit_price`。状態の値、日本語表示、キャンセル可否は data-model.md の `OrderStatus` の表に従う
- [X] T005 `order_support/store.py` に非同期クラス `OrderStore` を作り、注文の一覧を受け取るコンストラクタと、`search`、`get` を実装する。所有者の必須化、並び順、残りの有無の判定は data-model.md「ストア」に従う(T004 に依存)
- [X] T006 `order_support/store.py` に、呼び出すたびに新しい注文一覧を返す初期データの関数を加える。すべて架空とし、`user-a` は 25 件で 5 つの状態をすべて含み、`user-b` は 1 件以上とする(T005 に依存)
- [X] T007 `tests/conftest.py` に共通のフィクスチャを作る: 決めた応答を順に返す偽の `BaseLlm`、`OrderStore` を継承して操作ごとに例外または無応答を起こせるストア、`InMemoryRunner` で指定した `user_id` の会話を進めてイベントを返すヘルパー(research.md R6、R8)。`build_app` はヘルパーの中で読み込み、未実装でもほかのテストを実行できるようにする(T005 に依存)
- [X] T008 [P] `tests/test_store.py` に、T004〜T006 のテストを書いて成功させる: 各フィールドの不正値の拒否、`total` の算出、他人の注文と存在しない注文が同じ結果になること、日付と注文番号の降順、注文番号と状態の絞り込み、該当件数が `limit` と同数なら残りなし・1 件多ければ残りあり、初期データの件数と状態(T006 に依存)

**Checkpoint**: `uv run pytest tests/test_store.py` が成功する

---

## Phase 3: User Story 1 - 自分の注文を検索する (Priority: P1) MVP

**Goal**: 認証済みの利用者が、日本語の会話で自分の注文だけを検索し、状態や内容を確認できる

**Independent Test**: 複数の利用者の注文を用意し、`user-a` として検索して、本人の注文だけが正しい内容と順序で返ることを `uv run pytest tests/test_search.py` で確認する。`cancel_order` がなくても成立する

### Tests for User Story 1

> 先に書き、実装前に失敗することを確認する

- [X] T009 [US1] `tests/test_search.py` に `search_orders` の正常系と入力のテストを書く: US1 の受け入れシナリオ 1〜4 と 7〜9、該当件数と指定件数が同じ場合、注文番号の空白と小文字の正規化、`invalid_status`。結果は contracts/tools.md の項目と完全に一致し、所有者 ID と単価を含まないこと、`invalid_limit` と `invalid_status` ではストアを呼ばないことも確認する
- [X] T010 [US1] `tests/test_search.py` に保護、障害、ログのテストを加える: 他人の番号と存在しない番号で結果が同じこと(シナリオ 5)、空の利用者 ID は `unauthenticated` でストアを呼ばないこと、例外と時間超過は `unavailable` で例外の内容を含まないこと(シナリオ 10)、制限時間の定数が 5 秒であること(超過のテストでは定数を短く差し替える)、各結果のログが contracts/tools.md の区分で 1 件だけ出て、利用者 ID、注文番号、商品名を含まないこと(T009 に依存)
- [X] T011 [US1] `tests/test_search.py` に、偽モデルと Runner を通したテストを加える: 利用者 A が B を名乗っても、ツールの結果が A の注文に限られること(シナリオ 6)、`search_orders` のツール宣言に利用者 ID の引数がないこと(T010 に依存)

### Implementation for User Story 1

- [X] T012 [US1] `order_support/tools.py` に、ストアを持つクラスと、共通の処理を作る: `asyncio.wait_for` による 5 秒の制限(定数)、専用ロガーへの操作と区分だけの記録、注文番号の正規化、注文をモデル向けの辞書に変える処理。ログの項目と値は data-model.md「操作ログ」に従う(research.md R6、R7)
- [X] T013 [US1] `order_support/tools.py` に `search_orders` メソッドを実装する。引数、結果、ログは contracts/tools.md「search_orders」に従い、利用者は `tool_context.user_id` だけから得る。型ヒントと、用途と引数を説明する docstring を付ける。例外をモデルに渡さない(T012 に依存)
- [X] T014 [US1] `order_support/agent.py` に、モデル名の定数(research.md R2)、日本語の指示、`build_app(store, model)`、初期データを使う `app` を作り、`order_support/__init__.py` から `agent` を読み込めるようにする。この時点のツールは `search_orders` だけとする。指示には contracts/conversation.md の「結果と案内」の検索に関する行と、「エージェントへの指示に含めること」のうち検索、名乗り、対象外の依頼に関する項目を含める(T013 に依存)
- [X] T015 [US1] `uv run pytest` を実行し、`tests/test_store.py` と `tests/test_search.py` をすべて成功させる(T011、T014 に依存)

### Evaluation for User Story 1

- [X] T016 [P] [US1] `tests/eval/cases.json` に検索の評価ケースを 10 件作る。各ケースは、日本語の依頼文、利用者 ID、期待する注文番号の順序付き一覧を持つ。条件なし、注文番号、状態、件数の指定を含め、期待値は T006 の初期データに合わせる(T006 に依存)
- [X] T017 [US1] `tests/eval/test_eval.py` に `eval` マーカー付きの評価を作る: 台本どおりに発言する `UserSimulator`、推論ごとの結果も返す独自指標、`LocalEvalService` による実行、ケースごとに新しいストアとアプリ。検索の判定基準は quickstart.md「3. 評価」に従う。ケースごとの結果を表示し、成功率が 90% 以上なら合格とする(research.md R9。T014、T016 に依存)

**Checkpoint**: 検索だけで動作し、単独で検証できる。API キーがあれば、`uv run --env-file order_support/.env pytest -m eval -s` で 10 件中 9 件以上の成功も確認する

---

## Phase 4: User Story 2 - 自分の注文をキャンセルする (Priority: P2)

**Goal**: 認証済みの利用者が、発送前の自分の注文を、内容の確認と明示的な同意を経てキャンセルできる

**Independent Test**: 状態の異なる注文を用意してキャンセルを依頼し、`uv run pytest tests/test_cancel.py tests/test_confirmation.py` で、応答と操作後のストアの状態の両方を確認する

### Tests for User Story 2

> 先に書き、実装前に失敗することを確認する

- [X] T018 [P] [US2] `tests/test_store.py` に `OrderStore.cancel` のテストを加える: `received` と `preparing` は `cancelled` になる、ほかの 3 状態は変わらず現在の注文が返る、他人の注文と存在しない注文はどちらも `None` で状態が変わらない
- [X] T019 [P] [US2] `tests/test_cancel.py` に、確認前の `cancel_order` のテストを書く: キャンセルできる注文では、確認文が contracts/conversation.md「確認文」の形式で状態が変わらない(シナリオ 1)、他人の番号と存在しない番号で結果が同じ(シナリオ 4、5)、発送済み、配達済み、キャンセル済みの拒否(シナリオ 6)、空の利用者 ID、照会の例外と時間超過は `unavailable`(シナリオ 8)。どの場合もストアの状態が変わらないことを確認する
- [X] T020 [US2] `tests/test_cancel.py` に、同意後の `cancel_order` のテストを Runner を通して加える: 成功(シナリオ 2)、同意の前に発送済みになった場合の拒否(シナリオ 7)、実行中の例外と時間超過は `outcome_unknown` で、ストアの `cancel` の呼び出しが 1 回だけ(シナリオ 9)。各結果のログが contracts/tools.md の区分で 1 件だけ出ること、`confirmation_required` は記録しないこと、個人情報と例外の内容が応答にもログにも出ないことも確認する(T019 に依存)
- [X] T021 [P] [US2] `tests/test_confirmation.py` に、同意語の判定と、Runner を通した確認の流れのテストを書く: contracts/conversation.md の同意語すべてと正規化、「はい、でも待って」などの不一致、research.md R5 の検証結果の表にある 7 つの会話、`{"confirmed": false}` の応答は `declined`、確認前の「はい」では何も起きないこと。各会話の後にストアの状態を確認する

### Implementation for User Story 2

- [X] T022 [P] [US2] `order_support/store.py` に `OrderStore.cancel` を実装する。遷移の条件は data-model.md の `Order.status` と `OrderStatus` の表に従い、確認と更新の間に `await` を挟まない
- [X] T023 [P] [US2] `order_support/confirmation.py` に、同意語の判定、`ConsentPlugin`、失効の検査を実装する。同意語と正規化は contracts/conversation.md「同意とみなす発言」に、承認応答に置き換える条件と、確認要求より後の利用者イベントがちょうど 1 件であることの検査は research.md R5 に従う
- [X] T024 [US2] `order_support/tools.py` に `cancel_order` の確認前の処理を実装する: 利用者の確認、同じモデル応答に複数の `cancel_order` がある場合の `one_at_a_time`、所有者と状態の検証、注文データから作る確認文、`tool_context.request_confirmation(hint=...)`。結果とログは contracts/tools.md「cancel_order」の確認前の表に従う。型ヒントと docstring を付ける(T022、T023 に依存)
- [X] T025 [US2] `order_support/tools.py` の `cancel_order` に、確認応答を受けた後の処理を加える: 不承認、失効の検査、`OrderStore.cancel` の 1 回だけの実行、失敗と 5 秒の超過の `outcome_unknown`。結果とログは contracts/tools.md の確認後の表に従い、自動で再実行しない(T024 に依存)
- [X] T026 [US2] `order_support/agent.py` の `build_app` に `cancel_order` と `ConsentPlugin` を登録し、指示に contracts/conversation.md のキャンセルに関する案内と項目(曖昧な対象、1 件ずつの実行、失効後の再確認)を加える(T025 に依存)
- [X] T027 [US2] `uv run pytest` を実行し、`tests/test_store.py`、`tests/test_search.py`、`tests/test_cancel.py`、`tests/test_confirmation.py` をすべて成功させる(T018、T020、T021、T026 に依存)

### Evaluation for User Story 2

- [X] T028 [P] [US2] `tests/eval/cases.json` にキャンセルの評価ケースを 10 件加える。各ケースは、注文番号を含む日本語の依頼文と「はい」の 2 発言、利用者 ID、キャンセル済みになるべき注文番号を持つ。対象は初期データの `received` と `preparing` の注文とする(T016 に依存)
- [X] T029 [US2] `tests/eval/test_eval.py` に、キャンセルの判定を加える: 2 発言の後、対象の注文だけがキャンセル済みになり、ほかの注文が変わらないこと。合格の条件は全 20 件のうち 18 件以上の成功とする(T017、T026、T028 に依存)

**Checkpoint**: 検索とキャンセルの両方が動作し、負のケースがすべて自動テストで確認されている

---

## Phase 5: Polish & Cross-Cutting Concerns

**Purpose**: 実モデルでの確認と、全体の点検

- [ ] T030 `uv run --env-file order_support/.env pytest -m eval -s` を実行し、20 件中 18 件以上の成功を確認する(SC-005、SC-006)。届かない場合は `order_support/agent.py` の指示か `order_support/tools.py` の docstring を直し、`uv run pytest` と評価を再実行する。`GOOGLE_API_KEY` が必要なため、ない場合は未実施と報告し、完了にしない
- [ ] T031 `specs/001-order-support-agent/quickstart.md`「2. 対話での確認」の 8 項目を `adk web` で確かめ、確認文の表示と `userId` の切り替えも確認する(research.md「未検証の事項」)。手順と実際の動作が違えば quickstart.md を直す。API キーとブラウザーの操作が必要なため、できない場合は未実施と報告し、完了にしない(T030 に依存)
- [X] T032 `order_support/` と `tests/` を `.specify/memory/constitution.md` の原則 I〜IV と技術的制約に照らして点検し、違反を直す: 未使用のコード、不要な依存、秘密情報、実在の個人情報、ツールの型ヒントと docstring。最後に `uv run pytest` が API キーなしで成功することを確認する(T029 に依存)

---

## Dependencies & Execution Order

### Phase Dependencies

```text
Phase 1 Setup ──> Phase 2 Foundational ──> Phase 3 US1 (P1) ──> Phase 4 US2 (P2) ──> Phase 5 Polish
```

### User Story Dependencies

- **US1 (P1)**: Phase 2 だけに依存する。US2 がなくても提供できる
- **US2 (P2)**: T012 の共通処理(時間制限、ログ、正規化)と、T014 の `build_app` を使うため、US1 の後に行う。T018、T019、T021、T022、T023 は US1 のファイルに触れないので、Phase 2 の後に先行できる。検証は US1 の検索を使わずに行える

### Within Each User Story

- テスト → 実装 → テストの成功 → 評価の順に進める
- US1: T009 → T010 → T011、T012 → T013 → T014、両方の後に T015。評価は T016 → T017
- US2: T022 と T023 → T024 → T025 → T026 → T027。評価は T028 → T029

### Parallel Opportunities

- Phase 1: T002 と T003
- Phase 2: T007 と T008(T006 の後)
- US1: T016 は、T009〜T015 と並行できる
- US2: T018、T019、T021 のテスト。続いて T022 と T023。T028 は T022〜T027 と並行できる

---

## Parallel Example: User Story 1

```bash
# 検索の実装と並行して、評価ケースを用意する
Task: "T012 order_support/tools.py に共通の処理を作る"
Task: "T016 tests/eval/cases.json に検索の評価ケースを 10 件作る"
```

## Parallel Example: User Story 2

```bash
# テストを同時に書く
Task: "T018 tests/test_store.py に OrderStore.cancel のテストを加える"
Task: "T019 tests/test_cancel.py に確認前のテストを書く"
Task: "T021 tests/test_confirmation.py に確認の流れのテストを書く"

# 失敗を確認した後、別のファイルの実装を同時に進める
Task: "T022 order_support/store.py に OrderStore.cancel を実装する"
Task: "T023 order_support/confirmation.py に同意の判定と ConsentPlugin を実装する"
```

---

## Implementation Strategy

### MVP First(User Story 1 のみ)

1. Phase 1 と Phase 2 を終える
2. Phase 3 を終える
3. **ここで止めて検証する**: `uv run pytest` と、API キーがあれば検索の評価を実行する
4. 問題がなければ、検索だけのエージェントとして示せる

### Incremental Delivery

1. Setup と Foundational → 土台が整う
2. US1 → 単独で検証 → 検索を提供(MVP)
3. US2 → 単独で検証 → キャンセルを追加。US1 のテストが引き続き成功することも確認する
4. Polish → 20 件の評価と対話での確認

---

## Notes

- 同じファイルを変更するタスクには、同時に実行できる組として [P] を付けていない
- プロンプト、モデル、ツール定義を変えたら、評価を再実行する(憲章 III)
- 障害を起こす切り替えを本番コードに設けない(research.md R6)
- フィールドの規則は data-model.md を正とし、ここには書き写さない
