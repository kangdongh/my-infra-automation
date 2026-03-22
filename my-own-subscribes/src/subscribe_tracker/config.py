"""Load config.json, subscriptions.json, profile.md."""

from __future__ import annotations

import json
import sys
from pathlib import Path
from typing import Any

from subscribe_tracker.paths import service_root


def load_config() -> dict[str, Any]:
    p = service_root() / "config.json"
    if not p.is_file():
        print(
            f"config.json 없음: {p}\nconfig.example.json을 복사해 채우세요.",
            file=sys.stderr,
        )
        sys.exit(1)
    return json.loads(p.read_text(encoding="utf-8"))


def subscriptions_path() -> Path:
    return service_root() / "subscriptions.json"


def load_subscriptions() -> list[dict[str, Any]]:
    p = subscriptions_path()
    if not p.is_file():
        print(
            f"subscriptions.json 없음: {p}\nsubscriptions.example.json을 복사하세요.",
            file=sys.stderr,
        )
        sys.exit(1)
    data = json.loads(p.read_text(encoding="utf-8"))
    subs = data.get("subscriptions")
    if not isinstance(subs, list):
        print("subscriptions.json에 subscriptions 배열이 필요합니다.", file=sys.stderr)
        sys.exit(1)
    return subs


def load_profile() -> str:
    p = service_root() / "profile.md"
    if not p.is_file():
        return ""
    return p.read_text(encoding="utf-8")
