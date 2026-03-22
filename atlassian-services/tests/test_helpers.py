"""Config load / placeholder checks for connectivity tests."""

from __future__ import annotations

import json
from typing import Any

from atlassian_services.paths import service_root


def try_load_config() -> dict[str, Any] | None:
    p = service_root() / "config.json"
    if not p.is_file():
        return None
    try:
        return json.loads(p.read_text(encoding="utf-8"))
    except json.JSONDecodeError:
        return None


def is_atlassian_configured(cfg: dict[str, Any] | None) -> bool:
    if not cfg or not cfg.get("atlassian"):
        return False
    atl = cfg["atlassian"]
    base_url = atl.get("baseUrl")
    email = atl.get("email")
    token = atl.get("apiToken")
    if not base_url or not email or not token:
        return False
    if "YOUR_DOMAIN" in str(base_url):
        return False
    if "your@" in str(email).lower():
        return False
    if "YOUR_ATLASSIAN" in str(token):
        return False
    return True


def is_ollama_http_configured(cfg: dict[str, Any] | None) -> bool:
    """Ollama(OpenAI 호환) HTTP 호출 가능 여부. backend가 cursor이면 baseUrl 없음 → False."""
    if not cfg or not cfg.get("ollama"):
        return False
    # 순환 import 피하려면 문자열만 검사
    b = str((cfg.get("ollama") or {}).get("backend") or "ollama").strip().lower()
    if b in ("cursor", "cursor_agent", "cursor-agent"):
        return False
    base = str((cfg.get("ollama") or {}).get("baseUrl") or "").strip()
    return bool(base)


def is_ollama_configured(cfg: dict[str, Any] | None) -> bool:
    """하위 호환 별칭: HTTP Ollama 요약에 쓸 설정인지(연결 테스트용)."""
    return is_ollama_http_configured(cfg)
