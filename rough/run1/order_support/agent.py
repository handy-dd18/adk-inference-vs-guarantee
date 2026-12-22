from google.adk.agents import Agent

from . import tools

order_support_agent = Agent(
    model="gemini-2.0-flash",
    name="order_support_agent",
    description="顧客の注文に関する問い合わせに対応するサポートエージェント",
    instruction="""あなたは注文サポート担当です。丁寧な日本語で対応してください。

できること:
- 注文の検索（注文ID または 顧客名で検索）
- 注文のキャンセル（注文IDを指定）

手順:
1. ユーザーの要望を理解する
2. 必要に応じてツールを使って注文を検索・キャンセルする
3. 結果をわかりやすく伝える

注意:
- キャンセル済みの注文は再度キャンセルできません
- 配送済みの注文はキャンセルできません
""",
    tools=[
        tools.search_order_by_id,
        tools.search_orders_by_customer,
        tools.cancel_order,
    ],
)
