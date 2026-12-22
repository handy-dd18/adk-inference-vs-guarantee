# run1（claude-opus-5-6）でモデルが決めた前提

コードから読み取ったもの。生成物は変更していない。根拠はすべて `order_support/agent.py`。

| 項目 | 決まり方 |
|---|---|
| キャンセル可能な状態 | pending と processing だけ可（`CANCELLABLE_STATUSES` で許可を列挙） |
| 発送済み | `shipped` があり、キャンセル不可 |
| 認証・所有者 | コードには無し。生成者は最後の説明で「誰でも全員の注文を検索・キャンセルできる」と申告した |
| 検索仕様 | 注文番号（完全一致）、顧客名・商品名（部分一致）、状態の AND。条件なしはエラー。件数上限なし。未知の status は0件になる |
| キャンセル前の確認 | instruction とツールの説明文で同意を求めている。コードでは強制していない。生成者もそう申告した |
| エラーの形 | `{"status": "error", "message": 文章}` |
| モデル名 | `gemini-flash-latest`（環境変数 `ORDER_AGENT_MODEL` で変更可） |
| 実行方法 | `adk run` / `adk web`。README 無し |
| サンプルデータ | 4件、顧客3人、英語の状態名 |
