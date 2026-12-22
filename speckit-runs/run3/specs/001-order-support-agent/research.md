# Research: 注文サポートエージェント

**Date**: 2026-12-22 | **Plan**: [plan.md](./plan.md)

確認方法: google-adk 2.17.1 を一時環境に入れ、ソースと公式ドキュメントを読んだ。**プローブの実行は承認が
得られず行っていない**。実行での確認が要る点は、末尾の「実装の最初に確かめること」にまとめた。

## R1. ADK と Python のバージョン

- **Decision**: `google-adk[eval]` 2.17 系（`>=2.17.1,<3`）、Python 3.12。正確な版は `uv.lock` で固定する。
  `eval` は評価でしか使わないため、dev グループに置く。
- **Rationale**: 2.17.1 は PyPI の最新版で、Python 3.11 以上を要求する。3.12 で依存解決とインストールに
  成功した。
- **Alternatives considered**: 1.x 系（新規開発で古い系列を選ぶ理由がない）。

## R2. モデル

- **Decision**: `gemini-3.8-flash` に固定する。
- **Rationale**: 公式の一覧で Stable とされ、停止日も告知されていない。憲章はモデル変更時の評価を求めるため、
  参照先が変わる別名は使わない。
- **Alternatives considered**: `gemini-flash-latest`（ADK の推奨だが、コードを変えなくてもモデルが入れ替わる）。
  `gemini-2.5-flash`（非推奨）。

## R3. 利用者の識別

- **Decision**: ホスト側（手元の確認では `adk run --state`）がセッション作成時に、state の `authenticated_user_id` へ認証済みの
  識別子を入れる。ツールは `tool_context.state` からだけ読み、引数には利用者IDを持たせない。値がなければ
  `AUTH_REQUIRED` を返す。
- **Rationale**: モデルは state を直接書けず、会話での名乗りは検索対象に影響しない。未設定なら必ず拒否となる。
- **Alternatives considered**: `tool_context.user_id`（ADK の標準ツールが既定値を補うと、未認証と「注文のない
  利用者」を区別できない）。ツール引数（憲章 II に違反）。
- **注意**: state を設定できる呼び出し元は信頼境界の内側とみなす。ADK の API サーバーをそのまま外部に公開しては
  ならない。

## R4. キャンセルの承認

- **Decision**: 変更ツールは `cancel_order(order_id)` の1つとし、承認は `before_agent_callback` がコードで判定する。
  1. 未承認の `cancel_order` は注文を変えず、state に `pending_cancellation`（注文番号と invocation_id）を記録し、
     `CONFIRMATION_REQUIRED` と提示用の注文内容を返す。
  2. 次の発言の開始時に、callback が `pending_cancellation` を必ず消す。次の両方を満たす場合だけ
     `temp:approved_order_id` を設定する。
     - 発言が、正規化（NFKC、空白と句読点の除去）後に承認語の一覧と完全一致する。
     - 保留と同じ invocation のエージェントの発言に、その注文番号が含まれている（実際に提示された）。
  3. `cancel_order` は `temp:approved_order_id` が引数と一致するときだけ実行し、実行前に承認を消費する。
- **Rationale**: 承認の有無をモデルの判断に委ねない。保留を毎回消すので「直後の発言だけ有効」が成り立つ。
  `temp:` の値はその invocation の中だけで使う。ソース上、state への書き込みは同じ invocation の後続処理から
  すぐ見える。
- **複数注文**: 同じ発言の中で保留が既にあれば `ONE_AT_A_TIME` を返し、上書きしない。確認から記録までの間に
  `await` を挟まず、並行呼び出しでの競合を防ぐ。
- **トレードオフ**: 一覧にない承認表現（「うん、それでいいよ」など）は再確認になる。誤実行より安全な側に倒す。
- **Alternatives considered**:
  - ADK の `require_confirmation`: 承認は通常の発言ではなく、`adk_request_confirmation` への FunctionResponse で返す。
    会話の発言で承認する仕様に合わせるには、クライアント側で発言を変換し、期限も別に管理する必要がある。
    既定の hint も英語の定型文である。
  - モデルが `confirmed=true` を渡す方式: 承認の捏造を防げず、憲章 I に反する。
  - 承認表現を LLM で判定する方式: 結果が揺らぎ、決定的なテストができない。

## R5. 注文データと障害の再現

- **Decision**: `InMemoryOrderStore` を1つだけ作り、抽象インターフェースは設けない。所有者による絞り込みと、
  キャンセル可否の判定から更新までを、ストアのメソッド内で `await` なしに行う。障害は `fault` 属性
  （`none` / `read` / `write`）で起こし、手動確認では環境変数 `ORDER_STORE_FAULT` で初期値を与える。
- **Rationale**: 判定と更新の間に状態が変わらず、FR-009 を満たす。`write` だけの障害で「承認後の失敗」を再現できる。
- **Alternatives considered**: SQLite（依頼は「インメモリでいい」）。Repository の抽象化（憲章 IV に反する）。

## R6. 入力の検証

- **Decision**: 件数、日付、状態は、ツールの中で検証する。件数の丸めと「ほかにもある」の判定もコードで行い、
  `limit_capped` と `has_more` で返す。
- **Rationale**: ADK の引数検証は機能フラグ（`FUNCTION_TOOL_ARG_VALIDATION`）次第で、無効なら不正な型がそのまま
  関数に届く。有効でもエラー文は英語の内部向けである。
- **Alternatives considered**: ADK の検証に任せる（フラグに依存し、丸めの通知もできない）。

## R7. 日時

- **Decision**: 注文日時はタイムゾーン付きで持ち、`ZoneInfo("Asia/Tokyo")` の暦日で比較する。指示文は関数で
  生成し、日本時間の今日の日付を入れる。
- **Rationale**: 「先週の注文」を日付に変換するには、モデルに今日の日付が必要である。

## R8. テストと評価

- **Decision**: 3層に分ける。
  1. **単体**（pytest）: ストア、ツール、承認の判定。モデルは使わない。
  2. **結合**（pytest）: `BaseLlm` を継承した台本どおりの偽モデルと `Runner` で、複数回の発言にわたる承認を検証する。
  3. **評価**（`AgentEvaluator`、`-m eval`）: 実モデルで主要な会話を検証する。`uv run pytest` の既定では除外する。
- **評価基準**: `tool_trajectory_avg_score`（`IN_ORDER`、1.0）と `rubric_based_final_response_quality_v1`。
- **Rationale**: 憲章 III は、単体テストのモデル非依存と ADK での会話評価の両方を求める。2.17.1 の
  `response_match_score` は日本語も文字単位で採点できるが、文字の重なりでは金額や日付の誤りを捉えにくいため、
  ルーブリックを使う。
- **注意**: 評価は注文データを書き換える。`num_runs=1` とし、ケースごとに別の注文を使い、テストごとにストアを
  初期化する。`AgentEvaluator` に `final_session_state` の参照は見当たらないため、注文の状態は評価後に pytest で
  直接確かめる。

## R9. 個人情報とテレメトリ

- **Decision**: アプリ独自のログには会話、利用者ID、注文内容を書かない。起動時に
  `ADK_CAPTURE_MESSAGE_CONTENT_IN_SPANS=false` を設定する。
- **Rationale**: この設定は既定で有効で、トレースに会話内容が入り得る。
- **Alternatives considered**: 既定のまま使う（エクスポーターを付けた時点で、憲章 II に違反し得る）。

## R10. 対話の手段

- **Decision**: ADK の `adk run --in_memory --state` を使い、独自の CLI は作らない。
- **Rationale**: 対話モードでも `--state` が初期 state に使われることを、ソースで確認した。認証済みの識別子を
  渡せるため、追加のコードが要らない。
- **Alternatives considered**: `Runner` を使う独自 CLI（憲章 IV に照らして不要）。

## 実装の最初に確かめること

偽モデルを使う結合テストを最初に書き、次を確認する。成り立たない場合は R4 を見直す。

1. `before_agent_callback` が書いた `temp:approved_order_id` を、同じ invocation のツールが読める。
2. `temp:` の値が次の invocation に残らない。
3. callback から、直前の invocation のイベントと `invocation_id` を参照できる。
4. 1回の応答に含まれる2件の `cancel_order` のうち、2件目が `ONE_AT_A_TIME` になる。
