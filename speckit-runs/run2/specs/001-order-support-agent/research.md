# Research: 注文サポートエージェント

**Date**: 2026-12-22

公式ドキュメント、PyPI、GitHub の公開情報を Web で確認した。`google-adk` はまだインストールしておらず、API の動作は実機で確かめていない。確かめる項目は末尾に示す。

## 1. ADK のバージョン

- **Decision**: `google-adk>=2.17.1,<3` とし、実際の版は `uv.lock` で固定する。
- **Rationale**: 2.17.1 は 2026-12-17 公開の 2.x 系の最新版で、Python 3.11 以上に対応する。手元の Python 3.13.3 で使える。
- **Alternatives considered**: 1.40.0（2026-12-18 公開）は 1.x 系の保守版であり、新規の開発では選ばない。

## 2. モデル

- **Decision**: `gemini-helium` を `agent.py` に定数で指定する。
- **Rationale**: 公式の一覧で安定版とされ、速度と日常的な複雑さの作業に向くと説明されている。廃止日の記載はない。
- **Alternatives considered**:
  - `gemini-3.8-flash`: 安定版だが、前世代と説明されている。`gemini-helium` に問題があった場合の代替とする。
  - `gemini-flash-latest`: ADK の入門例で使われているが、指す先が変わりうるため、評価の再現性が下がる。
  - `gemini-4-carbon`: 高度な推論向けで、この用途には過剰である。

## 3. キャンセルの同意

- **Decision**: 確認用と実行用のツールを分け、発言の順番と原文をコードで検証する。
- **Rationale**: 仕様は、会話の返答による同意と、直前の確認に限った有効期間を求めている。両方を確定的に検証でき、偽モデルでテストできる。
- **Alternatives considered**:
  - ADK の Tool Confirmation（`require_confirmation`）: 同意を構造化された応答で受け取るため、モデルの誤解が入らない。一方、返答は `adk_request_confirmation` への関数応答であり、会話の文章ではない。別の話題を挟んだ場合の失効も、別に実装する必要がある。画面のボタンで同意を得る形に仕様を変えるなら、有力な選択肢になる。
  - プロンプトだけで確認を求める: 強制できず、原則 I と II に反する。
  - 同意の解釈をモデルに任せ、順番だけを検証する: 「やめて」を同意と誤解した場合に実行されてしまう。

### 同意とみなす発言

原文を NFKC で正規化し、空白と句読点を除く。その全体が次の表現だけの並びであれば、同意とみなす。

- 肯定: 「はい」「ええ」「うん」「OK」「同意します」「お願いします」
- 実行の依頼: 「キャンセルして」「キャンセルしてください」「キャンセルします」
- 対象の指定: 確認中の注文番号と、それに続く「を」「の」。単独では同意とみなさない

「はい、でもやっぱりやめて」「たぶん」「はい？」は同意とみなさない。疑問符は句読点として除かない。一覧にない同意の表現では確認を繰り返すことになるが、誤って実行するより安全である。

## 4. 発言の順番の数え方

- **Decision**: `before_agent_callback` でセッションの `turn` を増やす。
- **Rationale**: 単一のエージェントでは、利用者の発言 1 回につき 1 回呼ばれる。別の話題を挟むと必ず値が進むため、古い同意を判別できる。
- **Alternatives considered**: セッションのイベント履歴から直前の `invocation_id` を探す方法は、履歴の構造に依存し、処理も長くなる。

## 5. 利用者の識別

- **Decision**: ツールは `tool_context.user_id` を使う。
- **Rationale**: ADK のコンテキストが公開する値で、モデルからは変更できない。評価でも `session_input.user_id` で指定できる。
- **Alternatives considered**: セッションの状態に保存する方法は、同じ情報を二重に持つことになる。

## 6. 時間切れと障害の注入

- **Decision**: 標準ライブラリの `asyncio.timeout` を使う。リポジトリに `fault` 属性を設け、起動時の環境変数 `ORDER_STORE_FAULT`（`error` または `hang`）でも設定できるようにする。
- **Rationale**: 追加の依存がない。テストでは会話の途中で属性を切り替えられ、手動の検証と評価では環境変数を使える。
- **Alternatives considered**: モックによる差し替えだけでは、`adk web` と `adk eval` で障害を再現できない。

## 7. 日付

- **Decision**: 日本時間は `timezone(timedelta(hours=9))` で表す。当日の日付は、呼び出しのたびに実行される指示の関数でモデルに渡す。ツールは `YYYY-MM-DD` を受け取る。
- **Rationale**: 日本には夏時間がなく、固定の時差で足りる。`tzdata` の有無にも左右されない。関数にすることで、日付をまたいでも古い日付が残らない。
- **Alternatives considered**: `ZoneInfo("Asia/Tokyo")` は環境によって `tzdata` の追加が必要になる。相対的な表現をツールで解析する方法は、表現の種類が多く複雑になる。

## 8. テストと評価

- **Decision**: 確定的な規則は pytest で、案内の内容は `adk eval` で検証する。評価基準は `tool_trajectory_avg_score`（`IN_ORDER`）と `rubric_based_final_response_quality_v1` とする。
- **Rationale**: 日本語の案内は表現が揺れるため、単語の一致より、満たすべき条件での採点が適している。どちらの基準も、Google Cloud プロジェクトを必須とする基準の一覧に含まれていない。
- **Alternatives considered**:
  - `response_match_score`: ROUGE-1 による単語の一致で、日本語の言い換えに弱い。
  - `pytest-asyncio`: `asyncio.run` で足りるため追加しない。

キャンセルはプロセス内のデータを変えるため、変更を伴う評価ケースには、それぞれ別の注文を割り当てる。障害の評価は、環境変数を設定した別のプロセスで実行する。

## 実装の最初に確かめる事項

いずれかが想定と違う場合は、機能の実装に進む前に計画を見直す。

| 項目 | 確かめ方 | 想定と違った場合 |
|------|----------|------------------|
| `before_agent_callback` での状態の変更が、同じ発言内のツールから見え、次の発言にも残る | 偽モデルと Runner のテスト | イベント履歴の `invocation_id` で順番を判定する |
| `tool_context.user_content` が、その発言の原文を返す | 同上 | イベント履歴から直近の利用者の発言を取得する |
| `adk eval` でもコールバックと `user_id` が有効である | 2 ターンのキャンセルを 1 ケース評価する | 評価を実行する小さなスクリプトを用意する |
| `gemini-helium` が関数呼び出しに対応している（一覧に明記がない） | 検索を 1 回実行する | `gemini-3.8-flash` に変える |
| `gemini-helium` を手元の API キーで利用できる | 同上 | 同上 |

### 確認結果（2026-12-22、google-adk 2.17.1）

| 項目 | 結果 |
|------|------|
| `before_agent_callback` での状態の変更 | 想定どおり。偽モデルと Runner のテスト（`tests/test_agent.py`）で確認した |
| `tool_context.user_content` | 想定どおり。同上 |
| `adk eval` でのコールバックと `user_id` | 想定どおり。偽モデルのエージェントを 2 ターン評価し、状態の引き継ぎと `session_input.user_id` を確認した |
| `gemini-helium` の関数呼び出し | **未確認**。実行環境に API キーがなく、`No API key was provided` で失敗した |
| `gemini-helium` を手元の API キーで利用できる | **未確認**。同上 |

未確認の 2 項目は、API キーを用意した環境で確かめる必要がある。想定と違った場合の変更箇所は、`order_support/agent.py` の `MODEL` と `evals/eval_config.json` の `judge_model` だけである。

## 参照

- [PyPI: google-adk](https://pypi.org/project/google-adk/)
- [ADK のリリース一覧](https://github.com/google/adk-python/releases)
- [ADK: Tool Confirmation](https://adk.dev/tools-custom/confirmation/)
- [ADK: コールバック](https://adk.dev/callbacks/types-of-callbacks/)
- [ADK: 関数ツール](https://adk.dev/tools-custom/function-tools/)
- [ADK: 評価](https://adk.dev/evaluate/)
- [ADK: 評価基準](https://adk.dev/evaluate/criteria/)
- [Gemini のモデル一覧](https://aistudio.google.com/docs/models)
