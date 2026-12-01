from __future__ import annotations

import logquill
from src.utils.config import get_settings


def _resolve_level(level_name: str | None) -> logquill.Level:
    if not level_name:
        return logquill.Level.INFO
    normalized = level_name.strip().upper()
    if normalized == "WARNING":
        normalized = "WARN"
    return getattr(logquill.Level, normalized, logquill.Level.INFO)


def get_agent_logger(agent_name: str) -> logquill.Logger:
    try:
        settings = get_settings()
        level = _resolve_level(getattr(settings, "log_level", "INFO"))
    except Exception:
        level = logquill.Level.INFO

    return logquill.Logger(
        name=agent_name,
        level=level,
        transports=[logquill.ConsoleTransport()],
    )