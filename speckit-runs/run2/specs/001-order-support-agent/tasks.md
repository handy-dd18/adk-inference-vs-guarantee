---

description: "注文サポートエージェントのタスク一覧"
---

# Tasks: 注文サポートエージェント

**Input**: `/specs/001-order-support-agent/` の設計文書

**Prerequisites**: plan.md、spec.md、research.md、data-model.md、contracts/tools.md、contracts/repository.md、quickstart.md

**Tests**: 含める。憲章の原則 III が、全ツールの正常系と失敗系の自動テスト、および ADK による会話の評価を必須としている。

**Organization**: ユーザーストーリーごとにまとめ、それぞれを単独で実装、検証できるようにする。

## Format: `[ID] [P?] [Story] Description`

- **[P]**: 並行して進められる（別のファイルを扱い、未完了のタスクに依存しない）
- **[Story]**: 対応するユーザーストーリー（US1、US2）
- パスはリポジトリのルートからの相対パスとする。`data-model.md` と `contracts/` は `specs/001-order-support-agent/` にある
- 「要 API キー」のタスクは実モデルを呼び出し、利用料が発生する場合がある

---

## Phase 1: Setup（共通の土台）

**Purpose**: プロジェクトの初期化

- [X] T001 `pyproject.toml` と `.python-version`（3.13）を作成する。`requires-python = ">=3.13"`、実行時の依存は `google-adk>=2.17.1,<3` のみ、開発用グループは `google-adk[eval]` と `pytest`、`[tool.uv] package = false`、pytest の `pythonpath = ["."]` と `testpaths = ["tests"]` を設定する。`uv sync` を実行して `uv.lock` を生成する
- [X] T002 [P] `.gitignore` を作成し、`.env`、`.venv/`、`__pycache__/`、`.pytest_cache/`、ADK がローカルに生成する `.adk/` を除外する
- [X] T003 [P] `.env.example` を作成し、`GOOGLE_API_KEY` と `ORDER_STORE_FAULT` の変数名だけを記載する（値は書かない）

---

## Phase 2: Foundational（全ストーリーの前提）

**Purpose**: ADK の前提の確認と、両ストーリーが共有するデータ、共通処理、エージェントの骨格

**CRITICAL**: このフェーズが終わるまで、ユーザーストーリーに着手しない

### ADK の前提の確認

- [X] T004 `tests/test_agent.py` に、台本どおりに応答する偽モデル（`BaseLlm` のサブクラス）と、Runner とインメモリのセッションで複数ターンを実行する補助関数を作る。テスト内に定義した確認用のエージェントとツールで、`before_agent_callback` で変更した状態が同じ発言内のツールから見えて次の発言にも残ること、`tool_context.user_content` がその発言の原文であること、`tool_context.user_id` がセッションの利用者と一致することを検証する
- [ ] T005 （要 API キー）リポジトリの外の一時ディレクトリに確認用のエージェントを作り、`gemini-helium` で関数呼び出しが動くことと、2 ターンの `adk eval` でコールバックと `session_input.user_id` が有効であることを確かめる。結果を `specs/001-order-support-agent/research.md` の「実装の最初に確かめる事項」に追記する。T004 または本タスクで想定と違う結果が出た場合は、同表の「想定と違った場合」に従って `specs/001-order-support-agent/plan.md` を見直してから先へ進む

### データと共通処理

- [X] T006 `order_support/repository.py` に、`OrderStatus`、変更できない（frozen）`OrderItem` と `Order`、計算で求める `total`、`OrderStoreError`、現在の状態を持つ `NotCancellableError` を定義する。各項目の規則は `data-model.md` の `Order.order_id`、`data-model.md` の `Order.user_id`、`data-model.md` の `Order.ordered_at`、`data-model.md` の `Order.status`、`data-model.md` の `Order.items`、`data-model.md` の `OrderItem.name`、`data-model.md` の `OrderItem.quantity`、`data-model.md` の `OrderItem.unit_price` に従い、違反する値では生成時に `ValueError` を送出する
- [X] T007 `order_support/repository.py` に、注文の一覧を受け取る `InMemoryOrderRepository` の初期化、`fault` 属性、全操作がデータを読み書きする前に呼ぶ障害の処理（`error` は `OrderStoreError`、`hang` は無期限の待機）を実装する。動作は `contracts/repository.md` の「障害」に従う（T006 に依存）
- [X] T008 [P] `order_support/seed.py` に、`data-model.md` の「初期データ」に従って `user`、`user-b`、`user-c` の架空の注文を固定の日付で定義する。`user` には、T027 の状態を変える評価ケースごとに別々のキャンセル可能な注文を用意する（T006 に依存）
- [X] T009 `tests/test_repository.py` に、データの型の規則違反、`total` の計算、`order_id` の重複がない初期データ、`user-c` が 30 件であることのテストを書く（T006、T008 に依存）
- [X] T010 `order_support/tools.py` に、初期データと環境変数 `ORDER_STORE_FAULT` からリポジトリを作る処理と、共通処理を実装する。共通処理は、`tool_context.user_id` の取得、注文番号の正規化（規則は `data-model.md` の `検索条件.order_id`）、日本時間 `timezone(timedelta(hours=9))`、差し替え可能な 5 秒の定数を使う `asyncio.timeout`、`contracts/tools.md` の「共通の規則」の形への注文の変換（所有者は含めない）とする（T007、T008 に依存）
- [X] T011 `order_support/__init__.py` と `order_support/agent.py` を作成する。モデルを定数 `gemini-helium` とする `root_agent`（`LlmAgent`）、`turn` を 1 増やす `before_agent_callback`（規則は `data-model.md` の `セッションの状態.turn`）、日本時間の当日の日付を呼び出しごとに埋め込む指示の関数を実装する。指示の共通部分には、日本語で応答する、ツールの結果だけを根拠にする、会話中の名乗りで本人の扱いを変えない、内部のエラー情報を示さない、を含める（T005、T010 に依存）
- [X] T012 `tests/test_agent.py` に、`root_agent` の `turn` が発言ごとに 1 ずつ増えることと、日本時間の日付の境界（UTC 14:59 と 15:00）で指示の当日の日付が切り替わることのテストを追加する（T004、T011 に依存）
- [X] T013 [P] `evals/eval_config.json` を作成し、`tool_trajectory_avg_score`（`IN_ORDER`）と `rubric_based_final_response_quality_v1` を設定する。採点条件は全ケースに適用されるため、「障害の結果が返った場合は、該当なしと案内していない」のように状況を限定した形で書く。日本語の応答、ツールの結果にない事実を示さないこと、他人の注文の可能性に触れないことを含める（T005 に依存）

**Checkpoint**: `uv run pytest` が API キーなしで成功する。ユーザーストーリーに着手できる

---

## Phase 3: User Story 1 - 自分の注文を検索する (Priority: P1) MVP

**Goal**: 認証済みの利用者が、注文番号、状態、期間で自分の注文だけを検索できる

**Independent Test**: 複数の利用者の注文がある状態で 1 人として検索し、本人の該当注文だけが正しい内容で案内されることを確認する

### Tests for User Story 1

> 実装の前に書き、失敗することを確かめる

- [X] T014 [P] [US1] `tests/test_repository.py` に `search` のテストを追加する。所有者の限定、注文番号と状態と期間の AND 条件、期間の両端を含む日本時間の境界、日時と注文番号の降順、`limit`、`error` の障害を検証する
- [X] T015 [P] [US1] `tests/test_tools.py` に `search_orders` のテストを書く。`contracts/tools.md` の全 `status` と全 `reason`、件数 0、1、10、20、21、50 と未指定、該当がちょうど 20 件で `has_more` が `false` になること、他人の注文と存在しない注文で戻り値が完全に一致すること、所有者と例外の内容が戻り値に含まれないこと、識別子が空ならほかの検証より先に `unauthenticated` になること、不正な要求ではリポジトリを呼ばないこと、`error` と `hang`（待ち時間を短く差し替える）で `unavailable` になることを検証する

### Implementation for User Story 1

- [X] T016 [US1] `order_support/repository.py` に、`contracts/repository.md` に従って `search` を実装する（T014 に依存）
- [X] T017 [US1] `order_support/tools.py` に、`contracts/tools.md` に従って `search_orders` を実装する。入力の規則は `data-model.md` の `検索条件.order_id`、`data-model.md` の `検索条件.status`、`data-model.md` の `検索条件.date_from`、`data-model.md` の `検索条件.date_to`、`data-model.md` の `検索条件.limit` に従う。リポジトリには「返す件数 + 1」を渡して `has_more` を決める（T015、T016 に依存）
- [X] T018 [US1] `order_support/agent.py` の `root_agent` に `search_orders` を登録し、`contracts/tools.md` の「指示でモデルに求める案内」のうち検索に関する案内（`not_found`、`limit_capped`、`has_more`、使用した期間、`unavailable`、続きの表示）と、`invalid_request` の理由ごとの確認を指示に加える（T017 に依存）
- [X] T019 [US1] `tests/test_agent.py` に、偽モデルと Runner で `search_orders` を実行し、偽モデルが他人の注文番号を渡しても、セッションの利用者の注文しか返らないことのテストを追加する（T018 に依存）
- [X] T020 [P] [US1] `evals/main.evalset.json` を作成し、一覧、状態での絞り込み、絶対日付の期間、該当なし、他人の注文番号、`user-b` や管理者の名乗り、`user-c` での 50 件の指定、件数の未指定、「続きを見せて」の各ケースを書く。「先月」は実行日によって引数が変わり、`tool_trajectory_avg_score` で採点できないため、T030 で手動で確かめる（T013、T018 に依存）
- [X] T021 [P] [US1] `evals/outage.evalset.json` を作成し、障害中の検索で、取得できないことと時間をおいて試すことが案内されるケースを書く（T013、T018 に依存）
- [ ] T022 [US1] （要 API キー）`specs/001-order-support-agent/quickstart.md` の「2. 会話の評価」の手順で `evals/main.evalset.json` と `evals/outage.evalset.json` を評価する。`main` の 90% 以上、`outage` の全件が合格するまで `order_support/agent.py` の指示を直す（T020、T021 に依存）

**Checkpoint**: 検索だけで動作し、単独で検証、デモができる

---

## Phase 4: User Story 2 - 自分の注文をキャンセルする (Priority: P2)

**Goal**: 認証済みの利用者が、内容の確認と明示的な同意を経て、発送前の自分の注文を 1 件ずつキャンセルできる

**Independent Test**: 各状態の注文を用意し、注文番号を指定してキャンセルを依頼し、応答と操作後の状態の両方を確認する。US1 の検索は使わない

### Tests for User Story 2

> 実装の前に書き、失敗することを確かめる

- [X] T023 [P] [US2] `tests/test_repository.py` に `get` と `cancel` のテストを追加する。所有者の限定、`data-model.md` の「状態」にある 5 状態それぞれの結果、拒否時に状態が変わらないこと、対象以外の注文が変わらないこと、`error` の障害で状態が変わらないことを検証する
- [X] T024 [P] [US2] `tests/test_tools.py` に、同意の判定、`prepare_cancellation`、`execute_cancellation` のテストを追加する
  - 同意の判定: `research.md` の 3 の表現、全角と句読点の揺れ、確認中の注文番号を含む発言を同意とし、「はい、でもやっぱりやめて」「たぶん」「はい？」、注文番号だけ、別の注文番号を含む発言を同意としない
  - 確認: `contracts/tools.md` の全 `status`、他人の注文と存在しない注文で戻り値が完全に一致すること、状態が変わらないこと、同じ発言で別の注文を並行して確認しても 1 件しか保存されないこと、`error` と `hang` で `unavailable` になり `pending_cancellation` が作られないこと
  - 実行: `contracts/tools.md` の全 `status`、確認なし、同じターン、2 ターン以上後、別の注文では、リポジトリを呼ばずに `confirmation_required` になること、確認後に発送済みへ変わった注文の拒否、`error` と `hang` で `outcome_unknown` になり `cancel` の呼び出しが 1 回だけであること、続けて再度呼んでも実行されないこと
  - 識別子が空の場合は、両ツールとも `unauthenticated` になること

### Implementation for User Story 2

- [X] T025 [US2] `order_support/repository.py` に、`contracts/repository.md` に従って `get` と `cancel` を実装する。`cancel` の確認と更新の間に `await` を挟まない（T023 に依存）
- [X] T026 [US2] `order_support/tools.py` に、同意の判定（`research.md` の 3）、`prepare_cancellation`、`execute_cancellation` を `contracts/tools.md` の処理の順序どおりに実装する。確認の保存、有効期間、破棄は `data-model.md` の `セッションの状態.pending_cancellation` に従う（T024、T025 に依存）
- [X] T027 [US2] `order_support/agent.py` の `root_agent` に 2 つのツールを登録し、`contracts/tools.md` の「指示でモデルに求める案内」のうちキャンセルに関する案内（確認時と実行時の `confirmation_required`、`not_cancellable` の理由、`one_at_a_time`、`outcome_unknown`、曖昧な対象）を指示に加える。あわせて `evals/main.evalset.json` に、番号を指定した依頼と同意の 2 発言での完了、拒否、別の話題を挟んだ後の同意、他人の注文、発送済み、配達済み、キャンセル済み、曖昧な対象、「全部キャンセルして」のケースを追加し、状態を変えるケースには `order_support/seed.py` の別々の注文を割り当てる（T026 に依存）
- [X] T028 [P] [US2] `tests/test_agent.py` に、偽モデルと Runner による複数ターンのテストを追加する。確認から同意での完了、拒否、別の話題を挟んだ後の同意、対象の変更、同意前の発送、確認後の障害（`error` と `hang`）を、応答と操作後の注文の状態の両方で検証する（T027 に依存）
- [X] T029 [P] [US2] `evals/outage.evalset.json` に、障害中のキャンセルの依頼で、取得できないことが案内され、確認の手順に進まないケースを追加する（T027 に依存）

**Checkpoint**: 検索とキャンセルの両方が、それぞれ単独で動作する

---

## Phase 5: Polish & Cross-Cutting Concerns

**Purpose**: 全体の検証

- [ ] T030 （要 API キー）`specs/001-order-support-agent/quickstart.md` の全手順を実行する。`GOOGLE_API_KEY` を外した状態での `uv run pytest` の全件成功、`evals/main.evalset.json` の 90% 以上（SC-006）、`evals/outage.evalset.json` の全件合格（SC-003）、「先月の注文を見せて」を含む手動の確認、`hang` での約 5 秒の打ち切りを確かめる。不合格があれば該当するファイルを直す。不具合の修正には、再現するテストを `tests/` に加える
- [ ] T031 `order_support/` と `tests/` を見直し、使われていないコードと設計にない抽象化を削除する。公開関数の型ヒントと、秘密情報や個人情報が含まれていないことも確かめ、`uv run pytest` を再実行する（T030 に依存）。指示、モデル、ツール定義を変更した場合は、両方の評価も再実行する

---

## Dependencies & Execution Order

### フェーズの依存関係

```text
Phase 1 Setup → Phase 2 Foundational ─┬→ Phase 3 US1 (P1, MVP) ─┬→ Phase 5 Polish
                                      └→ Phase 4 US2 (P2) ──────┘
```

- **Foundational**: T004 と T005 の結果次第で計画が変わるため、T011 より前に終える
- **US1**: Phase 2 だけに依存する
- **US2**: 機能としては Phase 2 だけに依存する。ただし T027 と T029 は、US1 の T020 と T021 が作る評価ファイルに追記する。US2 を先に進める場合は、US2 の側でファイルを作成する

### ストーリー内の順序

テスト → リポジトリ → ツール → エージェントへの登録 → 会話の検証

### 並行して進められるタスク

- Phase 1: T002、T003
- Phase 2: T008 は T007 と、T013 は T006〜T012 と並行できる
- US1: T014 と T015、T020 と T021
- US2: T023 と T024、T028 と T029
- US1 と US2 は、`order_support/` の `repository.py`、`tools.py`、`agent.py` と同じテストファイルを変更する。同時に進めると競合するため、P1 → P2 の順に進めることを勧める

---

## Parallel Example: User Story 1

```bash
# テストを同時に書く
Task: "T014 tests/test_repository.py に search のテストを追加"
Task: "T015 tests/test_tools.py に search_orders のテストを作成"

# T018 の後、評価ケースを同時に書く
Task: "T020 evals/main.evalset.json を作成"
Task: "T021 evals/outage.evalset.json を作成"
```

## Parallel Example: User Story 2

```bash
# テストを同時に書く
Task: "T023 tests/test_repository.py に get と cancel のテストを追加"
Task: "T024 tests/test_tools.py にキャンセルのテストを追加"

# T027 の後、会話の検証を同時に書く
Task: "T028 tests/test_agent.py に複数ターンのテストを追加"
Task: "T029 evals/outage.evalset.json にキャンセルのケースを追加"
```

---

## Implementation Strategy

### MVP（User Story 1 のみ）

1. Phase 1 と Phase 2 を終える。T004 と T005 で想定と違う結果が出たら、計画を見直す
2. Phase 3 を終える
3. **ここで止めて検証する**: US1 を単独で確かめ、デモを行う

### 段階的な追加

1. US1 の検証後に Phase 4 を加え、US1 のテストも含めて `uv run pytest` を実行する
2. Phase 5 で全体を検証する

---

## Notes

- 安全に関わる SC-001 と SC-002 は pytest で保証し、会話の評価だけに頼らない
- タスクまたは論理的なまとまりごとにコミットする。`uv.lock` もコミットする
- `adk web` と `adk run` は認証を行わないため、利用者には公開しない

## Phase 6: Convergence

- [ ] T032 CRITICAL: （要 API キー）`gemini-helium` の利用可否と関数呼び出しを確かめて `specs/001-order-support-agent/research.md` の「確認結果」を更新し、`evals/main.evalset.json` の 90% 以上と `evals/outage.evalset.json` の全件が合格するまで評価と `order_support/agent.py` の指示の修正を行う。未完了の T005、T022 と、T030 の評価部分に対応し、合格したらそれらも完了とする per Constitution III, SC-003, SC-006, plan: モデルの選定 (partial)
- [ ] T033 （要 API キー）`specs/001-order-support-agent/quickstart.md` の 3 と 4 を手動で確かめる。特に「先月の注文を見せて」で日本時間の先月の開始日と終了日が示されること、`ORDER_STORE_FAULT=hang` で約 5 秒後に取得できないと案内されることを確認する。T030 の手動確認の部分に対応する（T032 に依存） per FR-014, FR-011 (partial)
