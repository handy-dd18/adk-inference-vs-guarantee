"""注文サポートエージェント。"""

import os

# 会話の内容をトレースに残さない。ADK の既定では記録される。
os.environ["ADK_CAPTURE_MESSAGE_CONTENT_IN_SPANS"] = "false"

from . import agent  # noqa: E402

__all__ = ["agent"]
