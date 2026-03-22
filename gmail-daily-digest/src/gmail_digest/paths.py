"""Repository root (where config.json lives)."""

from pathlib import Path


def service_root() -> Path:
    # repo/src/gmail_digest/paths.py -> three parents up == repo root
    return Path(__file__).resolve().parent.parent.parent
