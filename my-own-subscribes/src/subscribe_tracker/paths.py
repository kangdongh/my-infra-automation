"""Repository root (where config.json lives)."""

from pathlib import Path


def service_root() -> Path:
    # repo/src/subscribe_tracker/paths.py -> three parents == my-own-subscribes root
    return Path(__file__).resolve().parent.parent.parent
