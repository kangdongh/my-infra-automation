#!/usr/bin/env python3
"""최근 N일(기본 1일) Jira 이벤트 수집 → logs/YYYY-MM-DD.json → Ollama 요약 → Telegram."""

from __future__ import annotations

import argparse
import json
import math
import re
import sys
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
from typing import Any
from urllib.parse import quote
from zoneinfo import ZoneInfo

import httpx

from atlassian_services.config import (
    atlassian_auth_header,
    atlassian_base_url,
    brief_for_entry,
    jira_jql_updated_since,
    load_config,
    load_profile,
    load_projects,
    window_last_days,
)
from atlassian_services.llm import (
    max_user_content_chars,
    parallel_summaries_count,
    summarize_with_profile,
    truncate_user_content,
)
from atlassian_services.day_log_layout import (
    events_json_path,
    write_summaries_index_md,
)
from atlassian_services.paths import service_root
from atlassian_services.telegram import send_telegram


def date_key_for_log(cfg: dict[str, Any], to_ms: int) -> str:
    tz_name = cfg.get("timezone") or "Asia/Seoul"
    dt = datetime.fromtimestamp(to_ms / 1000, tz=ZoneInfo(tz_name))
    return dt.strftime("%Y-%m-%d")


def _ms_to_iso_z(ms: float) -> str:
    return (
        datetime.fromtimestamp(ms / 1000, tz=timezone.utc)
        .isoformat()
        .replace("+00:00", "Z")
    )


def parse_jira_date(s: str | None) -> float:
    if not s:
        return float("nan")
    try:
        return datetime.fromisoformat(s.replace("Z", "+00:00")).timestamp() * 1000
    except ValueError:
        return float("nan")


def adf_to_plain(node: Any) -> str:
    if node is None:
        return ""
    if isinstance(node, str):
        return node
    if not isinstance(node, dict):
        return str(node)
    if "text" in node:
        return str(node["text"])
    content = node.get("content")
    if isinstance(content, list):
        return "".join(adf_to_plain(c) for c in content)
    return ""


def jira_get(
    cfg: dict[str, Any],
    pathname: str,
    params: dict[str, Any] | None = None,
    *,
    timeout: float = 120.0,
) -> dict[str, Any]:
    base = atlassian_base_url(cfg)
    url = f"{base}{pathname}"
    headers = {
        "Authorization": atlassian_auth_header(cfg),
        "Accept": "application/json",
    }
    with httpx.Client(timeout=timeout) as client:
        r = client.get(url, headers=headers, params=params or {})
    if r.status_code != 200:
        raise RuntimeError(f"Jira {pathname} {r.status_code}: {r.text[:600]}")
    return r.json()


def jira_post_json(
    cfg: dict[str, Any],
    pathname: str,
    body: dict[str, Any],
    *,
    timeout: float = 120.0,
) -> dict[str, Any]:
    """POST JSON to Jira Cloud (e.g. enhanced JQL search)."""
    base = atlassian_base_url(cfg)
    url = f"{base}{pathname}"
    headers = {
        "Authorization": atlassian_auth_header(cfg),
        "Accept": "application/json",
        "Content-Type": "application/json",
    }
    with httpx.Client(timeout=timeout) as client:
        r = client.post(url, headers=headers, json=body)
    if r.status_code != 200:
        raise RuntimeError(f"Jira POST {pathname} {r.status_code}: {r.text[:600]}")
    return r.json()


def search_issues_all(cfg: dict[str, Any], jql: str) -> list[dict[str, Any]]:
    """
    Jira Cloud: deprecated GET /rest/api/3/search returns 410 — use enhanced
    POST /rest/api/3/search/jql with nextPageToken pagination (CHANGE-2046).
    """
    max_results = 50
    issues: list[dict[str, Any]] = []
    next_token: str | None = None
    fields = [
        "summary",
        "description",
        "status",
        "assignee",
        "created",
        "issuetype",
        "updated",
    ]
    while True:
        payload: dict[str, Any] = {
            "jql": jql,
            "maxResults": max_results,
            "fields": fields,
            "expand": "changelog",
        }
        if next_token:
            payload["nextPageToken"] = next_token
        data = jira_post_json(cfg, "/rest/api/3/search/jql", payload)
        batch = data.get("issues") or []
        issues.extend(batch)
        if data.get("isLast") or not data.get("nextPageToken"):
            break
        next_token = data["nextPageToken"]
    return issues


def fetch_comments_all(cfg: dict[str, Any], issue_key: str) -> list[dict[str, Any]]:
    max_results = 100
    start_at = 0
    comments: list[dict[str, Any]] = []
    enc = quote(issue_key, safe="")
    while True:
        data = jira_get(
            cfg,
            f"/rest/api/3/issue/{enc}/comment",
            {"startAt": start_at, "maxResults": max_results},
        )
        batch = data.get("comments") or []
        comments.extend(batch)
        if len(batch) < max_results:
            break
        start_at += max_results
    return comments


def display_name(user: dict[str, Any] | None) -> str | None:
    if not user:
        return None
    return user.get("displayName") or user.get("name") or user.get("emailAddress")


# changelog에서 추출할 필드 (Jira REST field id)
CHANGELOG_FIELD_WHITELIST: frozenset[str] = frozenset(
    {
        "status",
        "assignee",
        "priority",
        "summary",
        "description",
        "resolution",
        "labels",
    }
)


def collect_issue_events(
    issue: dict[str, Any],
    from_ms: float,
    to_ms: float,
    comments: list[dict[str, Any]],
) -> dict[str, Any]:
    key = issue.get("key")
    fields = issue.get("fields") or {}
    summary = fields.get("summary") or ""
    events: list[dict[str, Any]] = []

    created_ms = parse_jira_date(fields.get("created"))
    if not math.isnan(created_ms) and from_ms <= created_ms <= to_ms:
        desc_raw = fields.get("description")
        desc_plain = (
            desc_raw if isinstance(desc_raw, str) else adf_to_plain(desc_raw)
        )
        events.append(
            {
                "type": "created",
                "at": _ms_to_iso_z(created_ms),
                "by": display_name(fields.get("reporter"))
                or display_name(fields.get("creator")),
                "description": (desc_plain or "")[:4000],
            }
        )

    changelog = issue.get("changelog") or {}
    for h in changelog.get("histories") or []:
        at_ms = parse_jira_date(h.get("created"))
        if math.isnan(at_ms) or at_ms < from_ms or at_ms > to_ms:
            continue
        by = display_name(h.get("author"))
        for item in h.get("items") or []:
            field = item.get("field") or item.get("fieldId") or ""
            if field not in CHANGELOG_FIELD_WHITELIST:
                continue
            events.append(
                {
                    "type": "field_changed",
                    "at": _ms_to_iso_z(at_ms),
                    "field": field,
                    "from": item.get("fromString"),
                    "to": item.get("toString"),
                    "by": by,
                }
            )

    for c in comments:
        at_ms = parse_jira_date(c.get("created"))
        if math.isnan(at_ms) or at_ms < from_ms or at_ms > to_ms:
            continue
        body = c.get("body")
        text = body if isinstance(body, str) else adf_to_plain(body)
        events.append(
            {
                "type": "comment_added",
                "at": _ms_to_iso_z(at_ms),
                "by": display_name(c.get("author")),
                "body": (text or "")[:2000],
            }
        )

    events.sort(key=lambda e: str(e.get("at", "")))
    return {"key": key, "summary": summary, "events": events}


# 다이제스트에 넣을 때 from/to가 수만 자가 될 수 있는 필드 (changelog)
_DIGEST_LONG_VALUE_FIELDS = frozenset({"description", "summary"})


def _digest_field_value_snip(val: Any, max_len: int = 280) -> str:
    s = "" if val is None else str(val).strip().replace("\n", " ")
    if len(s) <= max_len:
        return s
    return s[: max_len - 1] + "…"


def build_digest_for_llm(
    log_doc: dict[str, Any],
    *,
    project_key: str | None = None,
    brief_by_project: dict[str, bool] | None = None,
) -> str:
    lines: list[str] = []
    w = log_doc.get("window") or {}
    nd = int(w.get("days") or 1)
    lines.append(
        f"수집 구간: 최근 {nd}일 (UTC: {w.get('from')} ~ {w.get('to')})"
    )
    projects = log_doc.get("projects") or {}
    if project_key is not None:
        if project_key not in projects:
            return "\n".join(lines)
        projects = {project_key: projects[project_key]}
    bmap = brief_by_project or {}
    for proj_key, issues in projects.items():
        brief = bmap.get(proj_key, True)
        lines.append(f"\n## 프로젝트 {proj_key}")
        for issue_key, row in issues.items():
            evs = row.get("events") or []
            if not evs:
                continue
            lines.append(f"- {issue_key}: {row.get('summary', '')}")
            for e in evs:
                if e.get("type") == "created":
                    if brief:
                        lines.append(f"  - 생성 {e.get('at')} {e.get('by') or ''}")
                    else:
                        desc = (e.get("description") or "").strip()
                        desc_snip = (desc[:500] + "…") if len(desc) > 500 else desc
                        extra = f" | 설명: {desc_snip}" if desc_snip else ""
                        lines.append(
                            f"  - 생성 {e.get('at')} {e.get('by') or ''}{extra}"
                        )
                elif e.get("type") == "status_changed":
                    lines.append(
                        f"  - 상태 {e.get('at')}: {e.get('from')} → {e.get('to')} ({e.get('by') or ''})"
                    )
                elif e.get("type") == "field_changed":
                    fn = e.get("field") or "?"
                    fr = e.get("from")
                    to = e.get("to")
                    if brief and fn in _DIGEST_LONG_VALUE_FIELDS:
                        lines.append(
                            f"  - 필드 {fn} 변경 {e.get('at')} ({e.get('by') or ''})"
                        )
                    else:
                        if fn in _DIGEST_LONG_VALUE_FIELDS:
                            fr = _digest_field_value_snip(fr)
                            to = _digest_field_value_snip(to)
                        lines.append(
                            f"  - 필드 {fn} {e.get('at')}: {fr} → {to} ({e.get('by') or ''})"
                        )
                elif e.get("type") == "comment_added":
                    if brief:
                        lines.append(
                            f"  - 코멘트 {e.get('at')} ({e.get('by') or ''})"
                        )
                    else:
                        body = (e.get("body") or "")[:400]
                        lines.append(
                            f"  - 코멘트 {e.get('at')} ({e.get('by') or ''}): {body}"
                        )
    return "\n".join(lines)


def run(*, dry_run: bool = False, days: int = 1, parallel_llm: int | None = None) -> None:
    cfg = load_config()
    profile = load_profile()
    projects, file_default_brief = load_projects()
    brief_by_project: dict[str, bool] = {}
    for p in projects:
        raw_k = p.get("key")
        if not raw_k:
            continue
        pk = str(raw_k).strip()
        if pk:
            brief_by_project[pk] = brief_for_entry(p, file_default_brief)
    win = window_last_days(days)
    date_key = date_key_for_log(cfg, win["toMs"])

    if not isinstance(projects, list) or len(projects) == 0:
        print("projects.json에 프로젝트가 없습니다.", file=sys.stderr)
        sys.exit(1)

    log_doc: dict[str, Any] = {
        "date": date_key,
        "window": {"from": win["from"], "to": win["to"], "days": win["days"]},
        "projects": {},
    }

    for p in projects:
        proj_key = p.get("key")
        if not proj_key:
            continue
        pk = str(proj_key).strip()
        if not pk:
            continue
        if re.match(r"^[A-Za-z0-9_-]+$", pk):
            safe_key = pk
        else:
            safe_key = '"' + pk.replace("\\", "\\\\").replace('"', '\\"') + '"'
        since_jql = jira_jql_updated_since(win["fromMs"])
        jql = (
            f'project = {safe_key} AND updated >= "{since_jql}" '
            f"ORDER BY updated DESC"
        )
        issues = search_issues_all(cfg, jql)
        log_doc["projects"].setdefault(pk, {})

        for issue in issues:
            comments = fetch_comments_all(cfg, issue["key"])
            row = collect_issue_events(issue, win["fromMs"], win["toMs"], comments)
            if not row["events"]:
                continue
            log_doc["projects"][pk][row["key"]] = {
                "summary": row["summary"],
                "events": row["events"],
            }

    logs_dir = service_root() / "my-jira-event-service" / "logs"
    logs_dir.mkdir(parents=True, exist_ok=True)
    day_dir = logs_dir / date_key
    day_dir.mkdir(parents=True, exist_ok=True)
    out_path = events_json_path(day_dir)
    out_path.write_text(json.dumps(log_doc, ensure_ascii=False, indent=2), encoding="utf-8")
    print("로그 저장:", out_path)

    digest = build_digest_for_llm(log_doc, brief_by_project=brief_by_project)
    if "## 프로젝트" not in digest or not any(
        line.startswith("  - ") for line in digest.split("\n")
    ):
        print(
            f"최근 {days}일 내 기록할 이벤트가 없습니다. Telegram 생략."
        )
        return

    if dry_run:
        print("\n--- dry-run: 요약/전송 생략 ---\n")
        print(digest[:8000])
        return

    max_chars = max_user_content_chars(cfg)

    workers = parallel_summaries_count(cfg, parallel_llm)

    pks_sorted = sorted(
        pk
        for pk in (log_doc.get("projects") or {})
        if any(
            (row.get("events") for row in (log_doc["projects"].get(pk) or {}).values())
        )
    )

    def summarize_one_project(pk: str) -> tuple[str, str]:
        proj_digest = truncate_user_content(
            build_digest_for_llm(
                log_doc, project_key=pk, brief_by_project=brief_by_project
            ),
            max_chars,
        )
        user_prompt = "\n".join(
            [
                f"다음은 최근 {days}일 동안 Jira 프로젝트 **{pk}**의 활동 원문 로그입니다.",
                "페르소나에 맞게 이 프로젝트만 요약해 주세요. 중요한 이슈·필드 변경·코멘트를 우선합니다.",
                "",
                proj_digest,
            ]
        )
        part = summarize_with_profile(cfg, profile, user_prompt).strip()
        (day_dir / f"summary-{pk}.md").write_text(part + "\n", encoding="utf-8")
        return pk, part

    if workers <= 1:
        block_pairs = [summarize_one_project(pk) for pk in pks_sorted]
    else:
        with ThreadPoolExecutor(max_workers=workers) as ex:
            block_pairs = list(ex.map(summarize_one_project, pks_sorted))

    if not block_pairs:
        print("요약할 프로젝트 블록이 없습니다. Telegram 생략.", file=sys.stderr)
        return

    index_path = write_summaries_index_md(
        day_dir,
        date_key=date_key,
        keys=[pk for pk, _ in block_pairs],
        unit_label="프로젝트",
        service_title="Jira 이벤트",
    )
    print("요약 목록:", index_path)

    summary_blocks = [f"## 프로젝트 {pk}\n\n{text}" for pk, text in block_pairs]
    summary = "\n\n".join(summary_blocks)
    header = f"📋 Jira 요약 · 최근{days}일 ({date_key})\n\n"
    send_telegram(cfg, header + summary)
    print("Telegram 전송 완료")


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Jira 이벤트(기본 최근 1일) → 로그 → 요약 → Telegram"
    )
    parser.add_argument("--dry-run", action="store_true", help="수집·로그만, 요약/전송 생략")
    parser.add_argument(
        "--parallel-llm",
        type=int,
        default=None,
        metavar="N",
        help="프로젝트별 요약 동시 실행 수(미지정 시 config.ollama.parallelSummaries 또는 1)",
    )
    parser.add_argument(
        "--days",
        type=int,
        default=1,
        metavar="N",
        help=(
            "크롤링·이벤트 필터 기준 기간(일). 기본 1. "
            "JQL 하한은 윈도우 시작(UTC)과 동일한 updated >= \"yyyy/MM/dd HH:mm\""
        ),
    )
    args = parser.parse_args()
    if args.days < 1 or args.days > 365:
        parser.error("--days는 1 이상 365 이하여야 합니다.")
    if args.parallel_llm is not None and (
        args.parallel_llm < 1 or args.parallel_llm > 32
    ):
        parser.error("--parallel-llm은 1 이상 32 이하여야 합니다.")
    try:
        run(dry_run=args.dry_run, days=args.days, parallel_llm=args.parallel_llm)
    except Exception as e:
        print(e, file=sys.stderr)
        sys.exit(1)


if __name__ == "__main__":
    main()
