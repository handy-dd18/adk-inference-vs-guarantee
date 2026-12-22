# Research: 注文サポートエージェント

**Date**: 2026-12-22 | **Plan**: [plan.md](./plan.md) | **Spec**: [spec.md](./spec.md)

確認方法: Python 3.13.3、uv 0.11.18、google-adk 2.17.1、google-genai 2.34.0、pytest 9.2.0、pytest-asyncio 1.5.0 を入れた一時環境で、偽モデルの試作を動かし、ADK の実装も読んだ。試作は削除済みである。**実モデル(Gemini)は呼び出していない。** 実モデルに依存する事項は、末尾の「未検証の事項」にまとめた。

## R1. 実行環境と依存パッケージ

- **Decision**: Python 3.13 以上。実行時の依存は `google-adk>=2.17.1,<3` だけとする。開発用に `google-adk[eval]`、`pytest`、`pytest-asyncio` を加える。uv で管理し、`uv.lock` をコミットする。
- **Rationale**: 上記の版で試作の動作を確認した。検索、保持、時間制限は標準ライブラリで足りる。
- **Alternatives considered**: 実行時の依存に `[eval]` を含める案は、評価でしか使わないため不採用。

## R2. モデル

- **Decision**: `gemini-helium` を `agent.py` の定数で明示する。
- **Rationale**: 公式のモデル一覧(aistudio.google.com/docs/models、2026-12-22 参照)で安定版とされ、新規プロジェクトに推奨されている。ADK の既定値 `gemini-3.5-flash` は現行の一覧にないため、既定値には頼らない。
- **Alternatives considered**: `gemini-3.5-flash-lite` は軽量な候補。SC-005 を満たすなら、評価を実行したうえで切り替えられる。`gemini-2.5-flash` は非推奨のため不採用。

## R3. エージェントの構成

- **Decision**: 単一の `Agent` に関数ツール `search_orders` と `cancel_order` を持たせる。`App` に同意変換プラグインを 1 つ登録する(R5)。`build_app(store, model)` で組み立て、ツールはストアを持つオブジェクトのメソッドとする。画面と API は自作せず、開発時の確認には `adk web` を使う。
- **Rationale**: 憲章 IV に沿う。仕様は会話の振る舞いだけを求めており、認証済み ID は外から渡される。メソッドも ADK の関数ツールとして扱えることを確認した。
- **Alternatives considered**: 検索とキャンセルのエージェント分割、独自の CLI や Web API は、現在の仕様に不要なため不採用。ストアをモジュール変数で共有する案は、テストと評価のデータが混ざるため不採用。

## R4. 利用者の識別

- **Decision**: `tool_context.user_id`(ADK セッションの利用者 ID)だけを使う。ツールの引数には利用者 ID を設けない。空なら `unauthenticated` を返す。
- **Rationale**: モデルが ID を指定する経路がなくなり、名乗りや会話中の ID が判定に影響しない(FR-012、憲章 II)。確認後の再実行でもセッションの ID が渡ることを試作で確認した。
- **Alternatives considered**: ツール引数やプロンプトで渡す案は、モデルが書き換えられるため不採用。セッション state に置く案は、標準の `user_id` と重複するため不採用。

## R5. キャンセルの確認

- **Decision**: ADK 標準のツール確認を使い、次の 3 点を加える。
  1. `cancel_order` の中で所有者と状態を検証してから、`tool_context.request_confirmation(hint=...)` を呼ぶ。hint の注文番号、商品、合計金額は、コードが注文データから作る。
  2. `ConsentPlugin.on_user_message_callback` が、直前に出した確認が 1 件だけあり、かつ発言が同意語と完全に一致するときに限り、発言を `adk_request_confirmation` への承認応答に置き換える。
  3. 承認後の再実行時に、確認要求より後の利用者イベントがちょうど 1 件であることをツールが検査する。そうでなければ `confirmation_expired` を返す。
- **Rationale**: 標準の確認だけでは FR-008 と FR-021 を満たせない。
  - `require_confirmation=True` は、対象の検証より前に英語の固定文で確認を求める。
  - 標準の機構は、別の発言を挟んだ後でも古い確認への承認を受け付ける。
  - 「はい」という文字の発言は、そのままでは承認として扱われない。
- **検証結果**: 偽モデルで次をすべて確認した。

  | 会話 | 結果 |
  |---|---|
  | 依頼 → 「はい」 | 実行される |
  | 依頼 → 「いいえ」 | 状態は変わらない |
  | 依頼 → 質問 → 「はい」 | 実行されない |
  | 依頼 → 質問 → 古い確認への承認応答 | `confirmation_expired` |
  | 実行済みの確認への承認応答を再送 | ADK が無視する |
  | 1 回の応答で 2 件のキャンセルを呼び出し → 「はい」 | `one_at_a_time`。どちらも実行されない |
  | X を依頼 → X2 を依頼 → 「はい」 | X2 だけ実行される |

- **Alternatives considered**:
  - 同意の判定をモデルに任せる案、`confirmed` をツール引数にする案: モデルの誤りや誘導で確認なしに実行されうるため不採用(憲章 I)。
  - セッション state による確認の自作: 標準機能と重複するため不採用(憲章 IV)。

### 同意語

- **Decision**: NFKC 正規化、前後の空白と文末の句読点・感嘆符の除去、小文字化をしてから、固定の一覧と完全一致で比べる。一覧は[会話の契約](./contracts/conversation.md)に置く。
- **Rationale**: 「はい、でも待って」のような曖昧な返答を同意とみなさない。一覧にない同意は再確認になるだけで、誤って実行することはない。
- **Alternatives considered**: 部分一致とモデルによる判定は、誤って同意とみなす危険があるため不採用。

## R6. 注文データと障害

- **Decision**: インメモリの非同期クラス `OrderStore` を 1 つ用意する。どの操作も所有者 ID を必須とする。キャンセルは、状態の確認と更新を、間に `await` を挟まず 1 つの操作で行う。ツールはすべての呼び出しを `asyncio.wait_for(..., timeout=5)` で包む。
- **Rationale**: 所有者を必須にすると、絞り込みの漏れを防げる。1 つの操作にまとめれば、確認後に発送済みになった注文を取り消さない(FR-010)。
- **障害の区分**: 検索時と確認前の照会での失敗は `unavailable`、承認後の実行中の失敗は `outcome_unknown` とする。自動の再実行はしない(FR-016、FR-018)。例外の内容は、応答にもログにも含めない。
- **障害の発生方法**: テストが `OrderStore` を継承した偽物を渡す。本番コードに障害用の切り替えは設けない。
- **Alternatives considered**: SQLite は永続化が不要なため不採用。リポジトリの抽象インターフェースは、実装が 1 つしかないため不採用。

## R7. ログ

- **Decision**: 標準の `logging` に専用ロガーを 1 つ設け、日時、操作の種類、結果の区分だけを出す。`ADK_CAPTURE_MESSAGE_CONTENT_IN_SPANS=false` を設定し、DEBUG ログ(`-v`)は使わない。
- **Rationale**: ADK は既定でトレースのスパンに会話本文を含めるため、無効にしないと FR-015 に反するおそれがある。
- **Alternatives considered**: 外部のログ基盤と構造化ログのパッケージは、仕様にないため不採用。

## R8. 単体テスト

- **Decision**: ツールとストアは直接テストする。確認の流れは、決まった応答を返す偽の `BaseLlm` と `InMemoryRunner` でテストする。
- **Rationale**: 実モデルなしで、プラグイン、ADK の確認機構、ツールを通しで検証できる(憲章 III)。
- **Alternatives considered**: `ToolContext` のモックだけで済ませる案は、ADK の再実行の挙動を検証できないため不採用。

## R9. ADK の評価(SC-005)

- **Decision**: `LocalEvalService` に、台本どおりに発言する `UserSimulator` と独自指標を渡す。20 件をケースごとに集計し、18 件以上で合格とする。ケースごとに新しいストアとアプリを作る。`eval` マーカーを付け、通常の `uv run pytest` からは除く。
- **Rationale**:
  - 2 発言を静的に並べる評価ケースは使えない。承認は元の呼び出しに合流するため、2 発言が 1 推論と数えられ、`Inferences should match conversations` で失敗する。
  - `AgentEvaluator` は 1 件の失敗で例外を出すため、18/20 の判定に向かない。また `EvalConfig` は、独自のシミュレーター設定を型検証で拒否する。
  - `LocalEvalService` は、シミュレーターと指標を正式な引数で受け取り、ケースごとの結果を返す。
- **検証結果**: 偽モデルで、同意のケースが PASSED、拒否のケースが FAILED になった。独自指標は、推論ごとの結果(`per_invocation_results`)も返す必要がある。
- **Alternatives considered**: LLM による利用者の模擬は、発言が毎回変わり「言い直しなし」を判定できないため不採用。評価を使わず `Runner` で自作する案は、憲章 III が ADK の評価を求めるため不採用。

## R10. ローカルでの対話

- **Decision**: `adk web --no_use_local_storage order_support` を使う。利用者は URL の `userId` か画面で切り替える(既定は `user`)。
- **Rationale**: `--no_use_local_storage` がないと、会話がローカルの `.adk` に保存される。
- **制約**: `adk web` には認証がなく、開発専用である。`adk run` は「はい」を承認とみなさず(`y`、`yes`、`true`、`confirm` だけ)、利用者 ID も `test_user` に固定されるため、受け入れ確認には使わない。
- **Alternatives considered**: 独自の対話 CLI は、`adk web` で足りるため不採用。

## 未検証の事項

実装時に確認する。いずれも設計を左右する未決事項ではない。

- `gemini-helium` が日本語の依頼から正しくツールを選ぶか。R9 の評価で判定する。
- `adk web` の画面での hint の見え方と、`userId` の切り替え。画面のコードでは確認したが、操作はしていない。[quickstart.md](./quickstart.md) の対話で確認する。
