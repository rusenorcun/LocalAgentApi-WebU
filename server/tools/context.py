"""Arac calistirma baglami (kullanici/sohbet). background_task, run_agent_turn'u
calistirmadan once set eder; ayni asyncio gorevi icinde araclar okur."""
from contextvars import ContextVar

tool_context: ContextVar[dict | None] = ContextVar("tool_context", default=None)
