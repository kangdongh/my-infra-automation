"""config.json 로드·플레이스홀더 검사 (연결 테스트용)."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from gmail_digest.config import resolve_token_path
from gmail_digest.paths import service_root


def try_load_config() -> dict[str, Any] | None:
    p = service_root() / "config.json"
    if not p.is_file():
        return None
    try:
        return json.loads(p.read_text(encoding="utf-8"))
    except json.JSONDecodeError:
        return None


def is_gmail_oauth_configured(cfg: dict[str, Any] | None) -> bool:
    """OAuth 클라이언트가 예시가 아닌 실제 값인지."""
    if not cfg:
        return False
    oauth = cfg.get("oauth") or {}
    cid = oauth.get("clientId")
    sec = oauth.get("clientSecret")
    if not isinstance(cid, str) or not cid.strip():
        return False
    if not isinstance(sec, str) or not sec.strip():
        return False
    if "YOUR_CLIENT_ID" in cid or "YOUR_CLIENT_SECRET" in sec:
        return False
    if cid.strip().startswith("YOUR_") or sec.strip().startswith("YOUR_"):
        return False
    return True


def account_token_paths(cfg: dict[str, Any]) -> list[tuple[str, Path]]:
    """(label, 절대 token 경로). accounts 형식이 잘못되면 빈 리스트."""
    raw = cfg.get("accounts")
    if not isinstance(raw, list):
        return []
    out: list[tuple[str, Path]] = []
    for item in raw:
        if not isinstance(item, dict):
            continue
        tf = item.get("tokenFile")
        if not isinstance(tf, str) or not tf.strip():
            continue
        label = str(item.get("label") or "?").strip() or "?"
        out.append((label, resolve_token_path(tf)))
    return out


def is_gmail_accounts_api_ready(cfg: dict[str, Any] | None) -> bool:
    """OAuth 실값 + accounts마다 토큰 파일 존재."""
    if not is_gmail_oauth_configured(cfg):
        return False
    pairs = account_token_paths(cfg or {})
    if not pairs:
        return False
    for _label, path in pairs:
        if not path.is_file():
            return False
    return True
