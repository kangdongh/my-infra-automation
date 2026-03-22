"""Load config.json, profile.md, projects/spaces JSON; Atlassian auth helpers."""

from __future__ import annotations

import base64
import json
import sys
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from atlassian_services.paths import service_root


def coerce_brief_mode(raw: Any) -> bool:
    """
    brief 값 공통 해석: 루트 기본값 또는 각 entry의 brief 필드.
    True/False, 문자열 on/off·true/false 등. 알 수 없으면 True(슬림).
    """
    if raw is True:
        return True
    if raw is False:
        return False
    if isinstance(raw, str):
        s = raw.strip().lower()
        if s in ("on", "true", "1", "yes"):
            return True
        if s in ("off", "false", "0", "no"):
            return False
    return True


def brief_for_entry(entry: dict[str, Any], file_default_brief: bool) -> bool:
    """
    항목에 brief가 없으면 file_default_brief(파일 루트 기본).
    있으면 entry['brief']만 coerce.
    """
    if "brief" not in entry:
        return file_default_brief
    return coerce_brief_mode(entry.get("brief"))


def parse_target_list_json(data: Any, *, label: str) -> tuple[list[dict[str, Any]], bool]:
    """
    배열(레거시) 또는 { "brief": ..., "entries": [...] }.
    반환 (entries, file_default_brief): 항목에 brief 생략 시 쓰는 루트 기본값.
    배열 루트면 file_default_brief=True.
    """
    if isinstance(data, list):
        return data, True
    if isinstance(data, dict):
        entries = data.get("entries")
        if not isinstance(entries, list):
            print(
                f"{label}: 객체 루트일 때 entries 배열이 필요합니다.",
                file=sys.stderr,
            )
            sys.exit(1)
        brief = coerce_brief_mode(data.get("brief", True))
        return entries, brief
    print(f"{label}: JSON은 배열 또는 {{brief, entries}} 객체여야 합니다.", file=sys.stderr)
    sys.exit(1)


def load_config() -> dict[str, Any]:
    p = service_root() / "config.json"
    if not p.is_file():
        print(
            "config.json 없음. config.example.json 복사 후 atlassian / telegram / ollama 값을 채우세요.",
            file=sys.stderr,
        )
        sys.exit(1)
    return json.loads(p.read_text(encoding="utf-8"))


def load_profile() -> str:
    p = service_root() / "profile.md"
    if not p.is_file():
        return ""
    return p.read_text(encoding="utf-8")


def load_projects() -> tuple[list[dict[str, Any]], bool]:
    """(entries, file_default_brief). 항목별 brief 생략 시 사용."""
    p = service_root() / "projects.json"
    if not p.is_file():
        print("projects.json 없음.", file=sys.stderr)
        sys.exit(1)
    data = json.loads(p.read_text(encoding="utf-8"))
    return parse_target_list_json(data, label="projects.json")


def load_spaces() -> tuple[list[dict[str, Any]], bool]:
    """(entries, file_default_brief). 항목별 brief 생략 시 사용."""
    p = service_root() / "spaces.json"
    if not p.is_file():
        print("spaces.json 없음.", file=sys.stderr)
        sys.exit(1)
    data = json.loads(p.read_text(encoding="utf-8"))
    return parse_target_list_json(data, label="spaces.json")


def _utc_iso_ms(ms: int) -> str:
    """UTC ISO string with millisecond precision (aligned with JS Date.toISOString)."""
    dt = datetime.fromtimestamp(ms / 1000, tz=timezone.utc)
    return dt.strftime("%Y-%m-%dT%H:%M:%S") + f".{dt.microsecond // 1000:03d}Z"


def window_last_days(days: int = 1) -> dict[str, Any]:
    """
    실행 시점 기준 최근 N일 구간 [from, to] (UTC, 밀리초).
    days=1 이면 기존 24시간 윈도우와 동일.
    """
    if days < 1:
        raise ValueError("days는 1 이상이어야 합니다.")
    if days > 365:
        raise ValueError("days는 365 이하로 제한합니다.")
    to_ms = int(datetime.now(timezone.utc).timestamp() * 1000)
    from_ms = to_ms - days * 24 * 60 * 60 * 1000
    return {
        "fromMs": from_ms,
        "toMs": to_ms,
        "from": _utc_iso_ms(from_ms),
        "to": _utc_iso_ms(to_ms),
        "days": days,
    }


def window_24h() -> dict[str, Any]:
    """하위 호환: 최근 1일."""
    return window_last_days(1)


def jira_jql_updated_since(from_ms: int) -> str:
    """
    Jira JQL `updated >= "..."` 하한용 문자열.
    윈도우 시작(from_ms)과 정합되도록 UTC 기준 yyyy/MM/dd HH:mm.
    (Cloud JQL datetime 형식 — 사이트 타임존과 무관하게 UTC로 고정)
    """
    dt = datetime.fromtimestamp(from_ms / 1000, tz=timezone.utc)
    return dt.strftime("%Y/%m/%d %H:%M")


def atlassian_base_url(cfg: dict[str, Any]) -> str:
    return str(cfg.get("atlassian", {}).get("baseUrl") or "").rstrip("/")


def atlassian_auth_header(cfg: dict[str, Any]) -> str:
    atl = cfg.get("atlassian") or {}
    email = atl.get("email")
    token = atl.get("apiToken")
    if not email or not token:
        raise ValueError("config.atlassian.email / apiToken 필요")
    raw = f"{email}:{token}".encode("utf-8")
    return "Basic " + base64.b64encode(raw).decode("ascii")
