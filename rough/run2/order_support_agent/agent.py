from google.adk.agents import Agent

from .tools import lookup_order, list_orders, cancel_order

root_agent = Agent(
    name="order_support_agent",
    model="gemini-2.0-flash",
    description="注文サポートエージェント。注文の検索・一覧表示・キャンセルができます。",
    instruction="""あなたは注文サポート担当のAIアシスタントです。
丁寧な日本語で対応してください。

できること:
- 顧客名で注文を検索する (lookup_order)
- 全注文を一覧表示する (list_orders)
- 注文IDを指定してキャンセルする (cancel_order)

注意事項:
- キャンセル前に必ず注文内容を確認し、ユーザーに確認を取ってください。
- 既にキャンセル済みや配送済みの注文はキャンセルできません。
- 注文が見つからない場合はその旨を伝えてください。
""",
    tools=[lookup_order, list_orders, cancel_order],
)
