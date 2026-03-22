"""config.merge_filter, parallel_accounts_count."""

from __future__ import annotations

from gmail_digest.config import merge_filter, parallel_accounts_count


def test_merge_filter_override() -> None:
    base = {"mode": "days", "days": 1, "queryExtra": "in:inbox"}
    ov = {"maxPerAccount": 500, "queryExtra": "in:inbox -category:promotions"}
    m = merge_filter(base, ov)
    assert m["days"] == 1
    assert m["maxPerAccount"] == 500
    assert "promotions" in m["queryExtra"]


def test_merge_filter_none() -> None:
    base = {"a": 1}
    assert merge_filter(base, None) == base


def test_parallel_accounts_count() -> None:
    cfg = {"ollama": {"parallelAccounts": 2}}
    assert parallel_accounts_count(cfg, None) == 2
    assert parallel_accounts_count(cfg, 8) == 8
    assert parallel_accounts_count({}, None) == 4
