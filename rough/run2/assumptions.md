# run2 でモデルが決めた前提

コードから読み取ったもの。生成物は変更していない。

| 項目 | 決まり方 | 根拠 |
|---|---|---|
| キャンセル可能な状態 | cancelled / shipped / delivered 以外はすべて可（禁止する状態を列挙）。実質は processing だけ | `order_support_agent/tools.py` `cancel_order` |
| 発送済み | `shipped` があり、キャンセル不可 | `tools.py` |
| 認証・所有者 | 無し。全員の注文を返す `list_orders` がある | `tools.py` |
| 検索仕様 | 1つのツールで注文 ID の完全一致か顧客名の部分一致。両方渡すと ID だけを使う。別に全件一覧。件数上限なし | `tools.py` |
| キャンセル前の確認 | instruction に「必ず確認」とあるだけ。コードでは強制していない | `agent.py` |
| エラーの形 | 検索は `{"found": False, "message"}`、キャンセルは `{"success": False, "message"}` | `tools.py` |
| モデル名 | `gemini-2.0-flash` | `agent.py` |
| 実行方法 | `adk web` / `adk run`。README 無し、`.env` の雛形あり（キーは入っていない） | `__init__.py`、`.env` |
| サンプルデータ | 5件、顧客3人、英語の状態名と日本語の表示名 | `tools.py` |
