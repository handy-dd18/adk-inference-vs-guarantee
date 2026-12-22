"""Order support agent definition."""

from google.adk.agents import Agent

from .tools import (
    cancel_order,
    lookup_order,
    search_orders_by_customer,
    search_orders_by_status,
)

root_agent = Agent(
    name="order_support_agent",
    model="gemini-2.0-flash",
    description="注文に関する問い合わせに対応するサポートエージェント",
    instruction="""あなたは注文サポートエージェントです。お客様の注文に関する問い合わせに丁寧に対応してください。

以下のことができます:
- 注文IDによる注文検索（lookup_order）
- 顧客名による注文検索（search_orders_by_customer）
- ステータスによる注文検索（search_orders_by_status）
- 注文のキャンセル（cancel_order） ※「処理中」ステータスの注文のみ

注意事項:
- キャンセルを実行する前に、必ずお客様にキャンセル理由を確認してください。
- 注文情報を表示する際は、見やすく整理して伝えてください。
- 注文IDが分からない場合は、顧客名での検索を提案してください。
""",
    tools=[
        lookup_order,
        search_orders_by_customer,
        search_orders_by_status,
        cancel_order,
    ],
)
