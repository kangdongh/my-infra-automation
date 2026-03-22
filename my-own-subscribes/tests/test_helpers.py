"""Test helpers."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from subscribe_tracker.paths import service_root


def try_load_config() -> dict[str, Any] | None:
    p = service_root() / "config.json"
    if not p.is_file():
        return None
    try:
        return json.loads(p.read_text(encoding="utf-8"))
    except json.JSONDecodeError:
        return None


def is_telegram_configured(cfg: dict[str, Any] | None) -> bool:
    if not cfg:
        return False
    tg = cfg.get("telegram") or {}
    bot = str(tg.get("botToken") or "")
    uid = str(tg.get("userId") or "")
    if "YOUR_" in bot or "YOUR_" in uid or not bot or not uid:
        return False
    return True


def is_ollama_http_configured(cfg: dict[str, Any] | None) -> bool:
    if not cfg:
        return False
    from subscribe_tracker.llm import llm_backend

    if llm_backend(cfg) != "ollama":
        return False
    base = str((cfg.get("ollama") or {}).get("baseUrl") or "").strip()
    return bool(base)
