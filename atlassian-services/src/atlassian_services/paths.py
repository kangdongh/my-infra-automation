"""Repository root (where config.json lives)."""

from pathlib import Path


def service_root() -> Path:
    # repo/src/atlassian_services/paths.py -> three parents up == repo root (sibling of src/)
    return Path(__file__).resolve().parent.parent.parent
