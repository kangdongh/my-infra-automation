"""digest text + gmail query building."""

from __future__ import annotations

from gmail_digest.digest import build_digest_text, filter_mode_summary
from gmail_digest.gmail_client import build_gmail_query


def test_build_digest_text() -> None:
    msgs = [
        {
            "account": "A",
            "from": "x@y.com",
            "subject": "Hi",
            "snippet": "body",
        }
    ]
    t = build_digest_text(msgs)
    assert "[A]" in t
    assert "x@y.com" in t
    assert "Hi" in t


def test_build_gmail_query_unread_unlabeled() -> None:
    q = build_gmail_query(
        {
            "mode": "unread_unlabeled",
            "analyzedLabel": "analyzed",
            "queryExtra": "in:inbox",
        }
    )
    assert "is:unread" in q
    assert "-label:analyzed" in q
    assert "in:inbox" in q


def test_build_gmail_query_days() -> None:
    q = build_gmail_query(
        {"mode": "days", "days": 3, "analyzedLabel": "foo", "queryExtra": ""}
    )
    assert "newer_than:3d" in q
    assert "-label:foo" in q


def test_build_gmail_query_custom() -> None:
    q = build_gmail_query({"mode": "custom", "queryExtra": "is:starred newer_than:1d"})
    assert q == "is:starred newer_than:1d"


def test_filter_mode_summary() -> None:
    s = filter_mode_summary({"mode": "days_unread", "days": 2, "analyzedLabel": "x"})
    assert "days_unread" in s
    assert "2" in s
