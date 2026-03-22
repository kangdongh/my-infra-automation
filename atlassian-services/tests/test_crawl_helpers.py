"""플랜 기준: JQL datetime 포맷·Confluence CQL type 절 단위 검증."""

from __future__ import annotations

import re
from pathlib import Path
from datetime import datetime, timezone

from atlassian_services.config import (
    brief_for_entry,
    coerce_brief_mode,
    jira_jql_updated_since,
    parse_target_list_json,
)
from atlassian_services.confluence_events import (
    confluence_cql_type_clause,
    cql_datetime_utc_from_ms,
)
from atlassian_services.day_log_layout import write_summaries_index_md
from atlassian_services.jira_events import build_digest_for_llm
from atlassian_services.llm import (
    chat_completions,
    llm_backend,
    max_user_content_chars,
    parallel_summaries_count,
    truncate_user_content,
)


def test_jira_jql_updated_since_matches_utc_pattern() -> None:
    ms = int(
        datetime(2020, 1, 1, 12, 30, tzinfo=timezone.utc).timestamp() * 1000
    )
    s = jira_jql_updated_since(ms)
    assert re.fullmatch(r"\d{4}/\d{2}/\d{2} \d{2}:\d{2}", s)
    assert s == "2020/01/01 12:30"


def test_cql_datetime_utc_from_ms_confluence_shape() -> None:
    ms = int(
        datetime(2026, 3, 20, 15, 16, 55, tzinfo=timezone.utc).timestamp() * 1000
    )
    s = cql_datetime_utc_from_ms(ms)
    assert re.fullmatch(r"\d{4}-\d{2}-\d{2} \d{2}:\d{2}", s)
    assert "T" not in s and "Z" not in s


def test_confluence_cql_type_clause_default_page() -> None:
    assert confluence_cql_type_clause({}) == "type=page"


def test_confluence_cql_type_clause_single_blogpost() -> None:
    assert confluence_cql_type_clause({"confluenceContentTypes": ["blogpost"]}) == (
        "type=blogpost"
    )


def test_confluence_cql_type_clause_page_and_blogpost_or() -> None:
    s = confluence_cql_type_clause(
        {"confluenceContentTypes": ["page", "blogpost"]}
    )
    assert s in (
        "(type=page OR type=blogpost)",
        "(type=blogpost OR type=page)",
    )


def test_confluence_cql_type_clause_invalid_falls_back_to_page() -> None:
    assert confluence_cql_type_clause({"confluenceContentTypes": ["nope"]}) == (
        "type=page"
    )


def test_max_user_content_chars_default() -> None:
    assert max_user_content_chars({}) == 120_000


def test_truncate_user_content() -> None:
    assert truncate_user_content("abc", 10) == "abc"
    out = truncate_user_content("x" * 50, 20)
    assert "생략" in out
    assert len(out) <= 80


def test_build_digest_for_llm_project_key_filters() -> None:
    log = {
        "window": {"days": 1, "from": "a", "to": "b"},
        "projects": {
            "P1": {
                "ISS-1": {
                    "summary": "s",
                    "events": [{"type": "created", "at": "t", "by": "u"}],
                }
            },
            "P2": {
                "ISS-2": {
                    "summary": "s2",
                    "events": [{"type": "created", "at": "t", "by": "u"}],
                }
            },
        },
    }
    d = build_digest_for_llm(log, project_key="P1")
    assert "프로젝트 P1" in d
    assert "ISS-1" in d
    assert "프로젝트 P2" not in d
    assert "ISS-2" not in d


def test_build_digest_field_changed_description_snipped() -> None:
    long = "Z" * 500
    log = {
        "window": {"days": 1, "from": "a", "to": "b"},
        "projects": {
            "X": {
                "K-1": {
                    "summary": "s",
                    "events": [
                        {
                            "type": "field_changed",
                            "at": "t",
                            "field": "description",
                            "from": long,
                            "to": long,
                            "by": "u",
                        }
                    ],
                }
            },
        },
    }
    d = build_digest_for_llm(log, project_key="X", brief_by_project={"X": False})
    assert long not in d
    assert "…" in d


def test_parse_target_list_array_defaults_brief_true() -> None:
    entries, brief = parse_target_list_json(
        [{"key": "A", "name": "N", "description": "d"}],
        label="x",
    )
    assert brief is True
    assert len(entries) == 1


def test_parse_target_list_object_brief_off() -> None:
    data = {
        "brief": "off",
        "entries": [{"key": "A", "name": "N", "description": "d"}],
    }
    entries, brief = parse_target_list_json(data, label="x")
    assert brief is False
    assert len(entries) == 1


def test_coerce_brief_mode_on_string() -> None:
    assert coerce_brief_mode("on") is True
    assert coerce_brief_mode("OFF") is False


def test_parallel_summaries_count_cli_over_config() -> None:
    cfg = {"ollama": {"parallelSummaries": 2}}
    assert parallel_summaries_count(cfg, 4) == 4
    assert parallel_summaries_count(cfg, None) == 2
    assert parallel_summaries_count({}, None) == 1


def test_llm_backend_default() -> None:
    assert llm_backend({}) == "ollama"
    assert llm_backend({"ollama": {"backend": "cursor_agent"}}) == "cursor_agent"
    assert llm_backend({"ollama": {"backend": "cursor"}}) == "cursor_agent"


def test_write_summaries_index_md_sorted(tmp_path: Path) -> None:
    day = tmp_path / "2026-01-01"
    day.mkdir()
    write_summaries_index_md(
        day,
        date_key="2026-01-01",
        keys=["Z", "A"],
        unit_label="프로젝트",
        service_title="Jira 이벤트",
    )
    text = (day / "summaries-index.md").read_text(encoding="utf-8")
    assert "events.json" in text
    assert "summary-A.md" in text
    assert "summary-Z.md" in text
    assert text.find("summary-A") < text.find("summary-Z")


def test_chat_completions_rejects_cursor_backend() -> None:
    cfg = {"ollama": {"backend": "cursor"}}
    try:
        chat_completions(cfg, [{"role": "user", "content": "hi"}])
    except RuntimeError as e:
        assert "ollama HTTP" in str(e) or "cursor" in str(e).lower()
    else:
        raise AssertionError("Expected RuntimeError")


def test_build_digest_brief_omits_comment_and_long_field_detail() -> None:
    log = {
        "window": {"days": 1, "from": "a", "to": "b"},
        "projects": {
            "P": {
                "I-1": {
                    "summary": "t",
                    "events": [
                        {
                            "type": "comment_added",
                            "at": "t1",
                            "by": "u",
                            "body": "SECRET COMMENT",
                        },
                        {
                            "type": "field_changed",
                            "at": "t2",
                            "field": "description",
                            "from": "a",
                            "to": "b",
                            "by": "u",
                        },
                    ],
                }
            },
        },
    }
    d = build_digest_for_llm(log, project_key="P", brief_by_project={"P": True})
    assert "SECRET" not in d
    assert "→" not in d


def test_brief_for_entry_respects_file_default_and_entry_override() -> None:
    base = {"key": "X", "name": "n", "description": "d"}
    assert brief_for_entry(base, True) is True
    assert brief_for_entry(base, False) is False
    assert brief_for_entry({**base, "brief": "false"}, True) is False


def test_brief_per_project_mixed_digest() -> None:
    log = {
        "window": {"days": 1, "from": "a", "to": "b"},
        "projects": {
            "A": {
                "I-1": {
                    "summary": "s",
                    "events": [
                        {
                            "type": "comment_added",
                            "at": "t",
                            "by": "u",
                            "body": "ONLY_A_BRIEF",
                        }
                    ],
                }
            },
            "B": {
                "I-2": {
                    "summary": "s2",
                    "events": [
                        {
                            "type": "comment_added",
                            "at": "t",
                            "by": "u",
                            "body": "FULL_COMMENT_B",
                        }
                    ],
                }
            },
        },
    }
    d = build_digest_for_llm(
        log,
        brief_by_project={"A": True, "B": False},
    )
    assert "프로젝트 A" in d
    assert "프로젝트 B" in d
    assert "ONLY_A_BRIEF" not in d
    assert "FULL_COMMENT_B" in d
