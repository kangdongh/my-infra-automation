#!/usr/bin/env python3
"""최근 N일(기본 1일) Confluence 이벤트 수집 → logs/YYYY-MM-DD.json → Ollama 요약 → Telegram."""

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
    load_config,
    load_profile,
    load_spaces,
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


def parse_cf_date(s: str | None) -> float:
    if not s:
        return float("nan")
    try:
        return datetime.fromisoformat(s.replace("Z", "+00:00")).timestamp() * 1000
    except ValueError:
        return float("nan")


def strip_storage_html(s: str) -> str:
    if not s:
        return ""
    t = re.sub(r"<[^>]+>", " ", str(s))
    return re.sub(r"\s+", " ", t).strip()


def _body_plain_from_content(content: dict[str, Any]) -> str:
    body_storage = ((content.get("body") or {}).get("storage") or {}).get("value") or ""
    return strip_storage_html(body_storage)[:4000]


def cql_datetime_utc_from_ms(ms: int) -> str:
    """
    Confluence CQL 날짜 리터럴 형식 (공식: yyyy-MM-dd HH:mm 등).
    ISO 8601의 T/Z 형태는 lastModified에서 파싱 오류를 일으킬 수 있음.
    """
    dt = datetime.fromtimestamp(ms / 1000, tz=timezone.utc)
    return dt.strftime("%Y-%m-%d %H:%M")


def confluence_cql_type_clause(cfg: dict[str, Any]) -> str:
    """
    CQL type 절: config.confluenceContentTypes (기본 ["page"]).
    허용: page, blogpost — 2종 이상이면 (type=page OR type=blogpost) 형태.
    """
    raw = cfg.get("confluenceContentTypes")
    if not isinstance(raw, list) or not raw:
        types = ["page"]
    else:
        types = [str(t).strip() for t in raw if str(t).strip()]
    allowed = {"page", "blogpost"}
    clean = [t for t in types if t in allowed]
    if not clean:
        clean = ["page"]
    clean = list(dict.fromkeys(clean))
    if len(clean) == 1:
        return f"type={clean[0]}"
    return "(" + " OR ".join(f"type={t}" for t in clean) + ")"


def wiki_get(
    cfg: dict[str, Any],
    pathname: str,
    params: dict[str, Any] | None = None,
    *,
    timeout: float = 120.0,
) -> dict[str, Any]:
    base = atlassian_base_url(cfg)
    path = pathname if pathname.startswith("/") else f"/{pathname}"
    url = f"{base}/wiki{path}"
    headers = {
        "Authorization": atlassian_auth_header(cfg),
        "Accept": "application/json",
    }
    with httpx.Client(timeout=timeout) as client:
        r = client.get(url, headers=headers, params=params or {})
    if r.status_code != 200:
        raise RuntimeError(f"Confluence {pathname} {r.status_code}: {r.text[:600]}")
    return r.json()


def search_pages_all(cfg: dict[str, Any], cql: str) -> list[dict[str, Any]]:
    limit = 50
    start = 0
    results: list[dict[str, Any]] = []
    while True:
        data = wiki_get(
            cfg,
            "/rest/api/content/search",
            {
                "cql": cql,
                "limit": limit,
                "start": start,
                "expand": "version,history,space,body.storage",
            },
        )
        batch = data.get("results") or []
        results.extend(batch)
        if len(batch) < limit:
            break
        start += limit
    return results


def fetch_comments_all(cfg: dict[str, Any], page_id: str) -> list[dict[str, Any]]:
    limit = 50
    start = 0
    comments: list[dict[str, Any]] = []
    enc = quote(page_id, safe="")
    while True:
        data = wiki_get(
            cfg,
            f"/rest/api/content/{enc}/child/comment",
            {"limit": limit, "start": start, "expand": "body.storage,version"},
        )
        batch = data.get("results") or []
        comments.extend(batch)
        if len(batch) < limit:
            break
        start += limit
    return comments


def collect_page_events(
    content: dict[str, Any],
    from_ms: float,
    to_ms: float,
    comments: list[dict[str, Any]],
) -> dict[str, Any]:
    cid = content.get("id")
    title = content.get("title") or "(제목 없음)"
    space_key = (content.get("space") or {}).get("key") or (content.get("_expandable") or {}).get(
        "space"
    )
    events: list[dict[str, Any]] = []

    hist = content.get("history") or {}
    created_ms = parse_cf_date(hist.get("createdDate"))
    ver = content.get("version") or {}
    ver_num = ver.get("number") if ver.get("number") is not None else 1
    if math.isnan(created_ms) and ver_num == 1:
        created_ms = parse_cf_date(ver.get("when"))

    ver_when_ms = parse_cf_date(ver.get("when"))

    body_plain = _body_plain_from_content(content)

    if not math.isnan(created_ms) and from_ms <= created_ms <= to_ms:
        events.append(
            {
                "type": "page_created",
                "at": _ms_to_iso_z(created_ms),
                "by": (hist.get("createdBy") or {}).get("displayName")
                or (hist.get("ownedBy") or {}).get("displayName"),
                "description": body_plain,
            }
        )

    if (
        not math.isnan(ver_when_ms)
        and from_ms <= ver_when_ms <= to_ms
        and (ver_num > 1 or (not math.isnan(created_ms) and created_ms < from_ms))
    ):
        vmsg = ver.get("message")
        msg_str = vmsg.strip() if isinstance(vmsg, str) else ""
        ev: dict[str, Any] = {
            "type": "page_updated",
            "at": _ms_to_iso_z(ver_when_ms),
            "by": (ver.get("by") or {}).get("displayName"),
            "version": ver_num,
            "description": body_plain,
        }
        if msg_str:
            ev["message"] = msg_str[:2000]
        events.append(ev)

    for c in comments:
        when_ms = parse_cf_date((c.get("version") or {}).get("when"))
        if math.isnan(when_ms) or when_ms < from_ms or when_ms > to_ms:
            continue
        storage = ((c.get("body") or {}).get("storage") or {}).get("value") or ""
        plain = strip_storage_html(storage)
        events.append(
            {
                "type": "comment_added",
                "at": _ms_to_iso_z(when_ms),
                "by": ((c.get("version") or {}).get("by") or {}).get("displayName"),
                "body": plain[:2000],
            }
        )

    events.sort(key=lambda e: str(e.get("at", "")))
    return {"id": cid, "title": title, "spaceKey": space_key, "events": events}


def build_digest_for_llm(
    log_doc: dict[str, Any],
    *,
    space_key: str | None = None,
    brief_by_space: dict[str, bool] | None = None,
) -> str:
    lines: list[str] = []
    w = log_doc.get("window") or {}
    nd = int(w.get("days") or 1)
    lines.append(
        f"수집 구간: 최근 {nd}일 (UTC: {w.get('from')} ~ {w.get('to')})"
    )
    spaces = log_doc.get("spaces") or {}
    if space_key is not None:
        if space_key not in spaces:
            return "\n".join(lines)
        spaces = {space_key: spaces[space_key]}
    bmap = brief_by_space or {}
    for sk, pages in spaces.items():
        brief = bmap.get(sk, True)
        lines.append(f"\n## 스페이스 {sk}")
        for page_id, row in pages.items():
            evs = row.get("events") or []
            if not evs:
                continue
            lines.append(f"- [{page_id}] {row.get('title', '')}")
            for e in evs:
                if e.get("type") == "page_created":
                    if brief:
                        lines.append(
                            f"  - 페이지 생성 {e.get('at')} ({e.get('by') or ''})"
                        )
                    else:
                        desc = (e.get("description") or "").strip()
                        desc_snip = (desc[:500] + "…") if len(desc) > 500 else desc
                        extra = f" | 본문: {desc_snip}" if desc_snip else ""
                        lines.append(
                            f"  - 페이지 생성 {e.get('at')} ({e.get('by') or ''}){extra}"
                        )
                elif e.get("type") == "page_updated":
                    if brief:
                        lines.append(
                            f"  - 페이지 수정 {e.get('at')} v{e.get('version')} ({e.get('by') or ''})"
                        )
                    else:
                        msg = (e.get("message") or "").strip()
                        msg_part = f" | 메시지: {msg[:200]}" if msg else ""
                        desc = (e.get("description") or "").strip()
                        desc_snip = (desc[:400] + "…") if len(desc) > 400 else desc
                        body_part = f" | 본문: {desc_snip}" if desc_snip else ""
                        lines.append(
                            f"  - 페이지 수정 {e.get('at')} v{e.get('version')} ({e.get('by') or ''}){msg_part}{body_part}"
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
    spaces, file_default_brief = load_spaces()
    brief_by_space: dict[str, bool] = {}
    for sp in spaces:
        raw_k = sp.get("key")
        if not raw_k:
            continue
        sk = str(raw_k).strip()
        if sk:
            brief_by_space[sk] = brief_for_entry(sp, file_default_brief)
    win = window_last_days(days)
    date_key = date_key_for_log(cfg, win["toMs"])

    if not isinstance(spaces, list) or len(spaces) == 0:
        print("spaces.json에 스페이스가 없습니다.", file=sys.stderr)
        sys.exit(1)

    log_doc: dict[str, Any] = {
        "date": date_key,
        "window": {"from": win["from"], "to": win["to"], "days": win["days"]},
        "spaces": {},
    }

    from_cql = cql_datetime_utc_from_ms(int(win["fromMs"]))

    for sp in spaces:
        space_key = sp.get("key")
        if not space_key:
            continue
        sk_norm = str(space_key).strip()
        if not sk_norm:
            continue
        sk_cql = sk_norm.replace('"', '\\"')
        type_clause = confluence_cql_type_clause(cfg)
        cql = f'{type_clause} AND space="{sk_cql}" AND lastModified >= "{from_cql}"'
        pages = search_pages_all(cfg, cql)
        log_doc["spaces"].setdefault(sk_norm, {})

        for page in pages:
            comments = fetch_comments_all(cfg, page["id"])
            row = collect_page_events(page, win["fromMs"], win["toMs"], comments)
            if not row["events"]:
                continue
            log_doc["spaces"][sk_norm][row["id"]] = {
                "title": row["title"],
                "events": row["events"],
            }

    logs_dir = service_root() / "my-confluence-event-service" / "logs"
    logs_dir.mkdir(parents=True, exist_ok=True)
    day_dir = logs_dir / date_key
    day_dir.mkdir(parents=True, exist_ok=True)
    out_path = events_json_path(day_dir)
    out_path.write_text(json.dumps(log_doc, ensure_ascii=False, indent=2), encoding="utf-8")
    print("로그 저장:", out_path)

    digest = build_digest_for_llm(log_doc, brief_by_space=brief_by_space)
    if "## 스페이스" not in digest or not any(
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

    sks_sorted = sorted(
        sk
        for sk in (log_doc.get("spaces") or {})
        if any(
            (row.get("events") for row in (log_doc["spaces"].get(sk) or {}).values())
        )
    )

    def summarize_one_space(sk: str) -> tuple[str, str]:
        space_digest = truncate_user_content(
            build_digest_for_llm(
                log_doc, space_key=sk, brief_by_space=brief_by_space
            ),
            max_chars,
        )
        user_prompt = "\n".join(
            [
                f"다음은 최근 {days}일 동안 Confluence 스페이스 **{sk}**의 활동 원문 로그입니다.",
                "페르소나에 맞게 이 스페이스만 요약해 주세요. 중요한 문서 변경·코멘트를 우선합니다.",
                "",
                space_digest,
            ]
        )
        part = summarize_with_profile(cfg, profile, user_prompt).strip()
        (day_dir / f"summary-{sk}.md").write_text(part + "\n", encoding="utf-8")
        return sk, part

    if workers <= 1:
        block_pairs = [summarize_one_space(sk) for sk in sks_sorted]
    else:
        with ThreadPoolExecutor(max_workers=workers) as ex:
            block_pairs = list(ex.map(summarize_one_space, sks_sorted))

    if not block_pairs:
        print("요약할 스페이스 블록이 없습니다. Telegram 생략.", file=sys.stderr)
        return

    index_path = write_summaries_index_md(
        day_dir,
        date_key=date_key,
        keys=[sk for sk, _ in block_pairs],
        unit_label="스페이스",
        service_title="Confluence 이벤트",
    )
    print("요약 목록:", index_path)

    summary_blocks = [f"## 스페이스 {sk}\n\n{text}" for sk, text in block_pairs]
    summary = "\n\n".join(summary_blocks)
    header = f"📄 Confluence 요약 · 최근{days}일 ({date_key})\n\n"
    send_telegram(cfg, header + summary)
    print("Telegram 전송 완료")


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Confluence 이벤트(기본 최근 1일) → 로그 → 요약 → Telegram"
    )
    parser.add_argument("--dry-run", action="store_true", help="수집·로그만, 요약/전송 생략")
    parser.add_argument(
        "--parallel-llm",
        type=int,
        default=None,
        metavar="N",
        help="스페이스별 요약 동시 실행 수(미지정 시 config.ollama.parallelSummaries 또는 1)",
    )
    parser.add_argument(
        "--days",
        type=int,
        default=1,
        metavar="N",
        help="크롤링·이벤트 필터 기준 기간(일). 기본 1. CQL은 lastModified >= 윈도우 시작 시각",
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
