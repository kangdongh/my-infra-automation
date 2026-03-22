"""Persistent seen item ids per subscription."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from subscribe_tracker.paths import service_root


def state_dir() -> Path:
    d = service_root() / "state"
    d.mkdir(parents=True, exist_ok=True)
    return d


def state_path(sub_id: str) -> Path:
    safe = "".join(c if c.isalnum() or c in "-_" else "_" for c in sub_id.strip())
    return state_dir() / f"{safe}.json"


def load_state(sub_id: str) -> set[str]:
    p = state_path(sub_id)
    if not p.is_file():
        return set()
    try:
        data = json.loads(p.read_text(encoding="utf-8"))
    except json.JSONDecodeError:
        return set()
    seen = data.get("seen_ids")
    if not isinstance(seen, list):
        return set()
    return {str(x) for x in seen}


def save_state(sub_id: str, seen_ids: set[str]) -> None:
    p = state_path(sub_id)
    p.write_text(
        json.dumps({"seen_ids": sorted(seen_ids)}, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )


def items_not_in_seen(all_items: list[Any], seen: set[str]) -> list[Any]:
    return [it for it in all_items if getattr(it, "item_id", None) not in seen]
