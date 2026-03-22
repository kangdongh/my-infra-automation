"""Load config.json, profile.md; merge per-account filter overrides."""

from __future__ import annotations

import json
import sys
from pathlib import Path
from typing import Any

from gmail_digest.paths import service_root


def load_config() -> dict[str, Any]:
    p = service_root() / "config.json"
    if not p.is_file():
        print(
            "config.json 없음. config.example.json 복사 후 oauth·telegram·accounts를 채우세요.",
            file=sys.stderr,
        )
        sys.exit(1)
    return json.loads(p.read_text(encoding="utf-8"))


def load_profile() -> str:
    p = service_root() / "profile.md"
    if not p.is_file():
        return ""
    return p.read_text(encoding="utf-8")


def merge_filter(
    global_filter: dict[str, Any],
    account_override: dict[str, Any] | None,
) -> dict[str, Any]:
    """계정별 filter 블록이 있으면 글로벌 위에 얕은 병합."""
    out = dict(global_filter)
    if isinstance(account_override, dict):
        for k, v in account_override.items():
            out[k] = v
    return out


def resolve_token_path(token_file: str) -> Path:
    p = Path(token_file)
    if p.is_absolute():
        return p.resolve()
    return (service_root() / p).resolve()


def load_accounts(cfg: dict[str, Any]) -> list[dict[str, Any]]:
    raw = cfg.get("accounts")
    if not isinstance(raw, list) or len(raw) == 0:
        print("config.accounts에 최소 1개 계정이 필요합니다.", file=sys.stderr)
        sys.exit(1)
    out: list[dict[str, Any]] = []
    for i, item in enumerate(raw):
        if not isinstance(item, dict):
            print(f"accounts[{i}]는 객체여야 합니다.", file=sys.stderr)
            sys.exit(1)
        label = item.get("label")
        tf = item.get("tokenFile")
        if not isinstance(label, str) or not label.strip():
            print(f"accounts[{i}].label은 비어 있지 않은 문자열이어야 합니다.", file=sys.stderr)
            sys.exit(1)
        if not isinstance(tf, str) or not tf.strip():
            print(f"accounts[{i}].tokenFile은 비어 있지 않은 문자열이어야 합니다.", file=sys.stderr)
            sys.exit(1)
        out.append(item)
    return out


def parallel_accounts_count(cfg: dict[str, Any], cli_override: int | None) -> int:
    """계정별 Gmail 수집 동시 실행 수. CLI가 있으면 우선."""
    if cli_override is not None:
        return max(1, min(int(cli_override), 32))
    v = (cfg.get("ollama") or {}).get("parallelAccounts")
    if isinstance(v, int) and v >= 1:
        return min(v, 32)
    return 4
