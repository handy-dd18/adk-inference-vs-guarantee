# Contract: 起動とセッション

独自の CLI は作らず、ADK の `adk run` を使う。

```bash
uv run adk run --in_memory --state '{"authenticated_user_id": "user-a"}' src/order_support
```

- エージェントを組み込むホストは、認証を済ませた後、セッションの作成時に state の `authenticated_user_id` へ
  利用者の識別子を入れる。手元の確認では `--state` でこれを模す。
- `--state` を省略すると、未認証のセッションになる。
- `--in_memory` は、会話を `.adk` などに保存しないために付ける。
- state を設定できる呼び出し元は信頼境界の内側とみなす。利用者が state を指定できる形で公開してはならない。

| 環境変数 | 必須 | 内容 |
|---|---|---|
| `GOOGLE_API_KEY` | はい（モデルを呼ぶ場合） | Gemini API のキー。リポジトリに含めない |
| `ORDER_STORE_FAULT` | いいえ | `none`（既定）、`read`、`write`。障害の再現用 |
