"""Fetch subscriptions, detect new items, summarize, Telegram."""

from __future__ import annotations

import argparse
import logging
import sys
from datetime import datetime
from functools import partial
from pathlib import Path
from typing import Any
from zoneinfo import ZoneInfo

import httpx

from subscribe_tracker.config import load_config, load_profile, load_subscriptions
from subscribe_tracker.llm import max_user_content_chars, summarize_with_profile, truncate_user_content
from subscribe_tracker.logutil import configure_progress_logging
from subscribe_tracker.parsers import PARSER_BY_TYPE, ParsedItem, parse_rss_feed
from subscribe_tracker.paths import service_root
from subscribe_tracker.state import items_not_in_seen, load_state, save_state
from subscribe_tracker.telegram import send_telegram

_log = logging.getLogger(__name__)

DEFAULT_UA = "subscribe-tracker/1.0 (+https://github.com/)"
FETCH_TIMEOUT = httpx.Timeout(30.0, read=60.0)


def date_key_for_log(cfg: dict[str, Any]) -> str:
    tz_name = cfg.get("timezone") or "Asia/Seoul"
    try:
        z = ZoneInfo(str(tz_name))
    except Exception:
        z = ZoneInfo("UTC")
    return datetime.now(z).strftime("%Y-%m-%d")


def fetch_html(url: str) -> str:
    headers = {
        "User-Agent": DEFAULT_UA,
        "Accept": (
            "text/html,application/xhtml+xml,application/rss+xml,"
            "application/atom+xml,application/xml;q=0.9,*/*;q=0.8"
        ),
    }
    with httpx.Client(timeout=FETCH_TIMEOUT, follow_redirects=True) as client:
        r = client.get(url, headers=headers)
    r.raise_for_status()
    return r.text


def build_digest_for_llm(label: str, items: list[ParsedItem]) -> str:
    lines = [f"구독 소스: {label}", ""]
    for i, it in enumerate(items, start=1):
        lines.append(f"{i}. **{it.title}**")
        lines.append(f"   - 날짜: {it.date_str or '(없음)'}")
        lines.append(f"   - URL: {it.url}")
        if it.content_snippet.strip():
            lines.append("   - 발췌:")
            for ln in it.content_snippet.strip().splitlines()[:30]:
                lines.append(f"     {ln}")
        lines.append("")
    return "\n".join(lines)


def run_one_subscription(
    cfg: dict[str, Any],
    profile: str,
    sub: dict[str, Any],
    *,
    dry_run: bool,
) -> int:
    """처리한 구독당 Telegram 전송 횟수(0 또는 1)를 반환."""
    sub_id = str(sub.get("id") or "").strip()
    if not sub_id:
        _log.warning("구독 항목에 id 없음, 건너뜀")
        return 0
    label = str(sub.get("label") or sub_id)
    url = str(sub.get("url") or "").strip()
    ptype = str(sub.get("type") or "").strip()
    if not url:
        _log.warning("[%s] url 없음", sub_id)
        return 0
    if ptype == "rss_feed":
        raw_f = sub.get("rss_category_filter")
        filt = str(raw_f).strip() if raw_f else None
        parser = partial(parse_rss_feed, category_filter=filt)
    else:
        parser = PARSER_BY_TYPE.get(ptype)
    if not parser:
        _log.warning("[%s] 알 수 없는 type=%s", sub_id, ptype)
        return 0

    _log.info("[%s] 가져오는 중… %s", label, url)
    html = fetch_html(url)
    items = parser(html, url)
    _log.info("[%s] 파싱 %s건", label, len(items))

    seen = load_state(sub_id)
    all_ids = {it.item_id for it in items}
    is_first_run = not seen

    if is_first_run:
        if not items:
            _log.info("[%s] 최초 실행인데 파싱된 항목 없음 (state 미저장)", label)
            return 0
        # 파서는 페이지상 **가장 최근 항목이 앞**에 오도록 유지 (changelog/뉴스 공통)
        new_items = [items[0]]
        _log.info(
            "[%s] 최초 실행: 최신 1건(id=%s)만 요약·알림, 이후 파싱된 전체 %s개 id를 기준선 저장",
            label,
            new_items[0].item_id,
            len(all_ids),
        )
    else:
        new_items = items_not_in_seen(items, seen)
        if not new_items:
            _log.info(
                "[%s] 신규 항목 없음 → Telegram 전송 없음 (이미 state에 있는 id와 동일)",
                label,
            )
            return 0
        _log.info("[%s] 신규 %s건", label, len(new_items))

    digest = build_digest_for_llm(label, new_items)
    max_c = max_user_content_chars(cfg)
    intro = (
        "다음은 구독 소스에서 **가장 최근 항목 1건**(첫 실행 동기화)이다. 한국어로 간단히 요약해 줘.\n\n"
        if is_first_run
        else "다음은 방금 감지된 신규 항목이다. 한국어로 간단히 요약해 줘.\n\n"
    )
    user_block = truncate_user_content(
        intro
        + "- 각 항목을 bullet로 한두 문장\n"
        "- 사용자가 꼭 알아야 할 변화 위주\n"
        "- 마크다운 ## 제목 한 줄 후 본문\n\n"
        + digest,
        max_c,
    )

    if dry_run:
        print(f"--- dry-run [{label}] ---\n")
        print(user_block[:12000])
        if len(user_block) > 12000:
            print("\n... (잘림)")
        return 0

    try:
        summary = summarize_with_profile(cfg, profile, user_block).strip()
    except Exception as e:
        _log.exception("LLM 요약 실패: %s", e)
        summary = f"요약 실패: {e}\n\n원문 발췌:\n{digest[:3500]}"

    date_key = date_key_for_log(cfg)
    log_dir = service_root() / "logs" / date_key
    log_dir.mkdir(parents=True, exist_ok=True)
    md_path = log_dir / f"{sub_id}.md"
    md_path.write_text(
        f"# {label}\n\n{summary}\n\n---\n\n{digest[:8000]}\n",
        encoding="utf-8",
    )

    if is_first_run:
        header = f"📬 구독 알림 (첫 실행·최신 1건): **{label}**\n\n"
    else:
        header = f"📬 구독 알림: **{label}** ({len(new_items)}건)\n\n"
    send_telegram(cfg, header + summary)
    _log.info("[%s] Telegram 전송 완료", label)

    new_ids = {it.item_id for it in new_items}
    if is_first_run:
        save_state(sub_id, all_ids)
        _log.info("[%s] 기준선 저장: seen_ids %s개", label, len(all_ids))
    else:
        save_state(sub_id, seen | new_ids)
    _log.info("[%s] state 갱신, 로그: %s", label, md_path)
    return 1


def run(
    *,
    dry_run: bool = False,
    verbose: bool = False,
    only_id: str | None = None,
) -> None:
    configure_progress_logging(verbose=verbose)
    cfg = load_config()
    profile = load_profile()
    subs = load_subscriptions()
    _log.info("구독 실행: %s개 항목", len(subs))

    telegram_sent = 0
    for sub in subs:
        if not sub.get("enabled", True):
            _log.debug("비활성 건너뜀: %s", sub.get("id"))
            continue
        sid = str(sub.get("id") or "")
        if only_id and sid != only_id:
            continue
        try:
            telegram_sent += run_one_subscription(cfg, profile, sub, dry_run=dry_run)
        except httpx.HTTPError as e:
            _log.exception("[%s] HTTP 오류: %s", sid, e)
            if not dry_run:
                try:
                    send_telegram(
                        cfg,
                        f"📬 구독 오류: `{sid}`\n\nHTTP: {e}",
                    )
                except Exception:
                    pass
        except Exception as e:
            _log.exception("[%s] 처리 실패: %s", sid, e)
            print(f"오류 [{sid}]: {e}", file=sys.stderr)

    _log.info(
        "실행 요약: Telegram 알림 %s건 전송 "
        "(0이면 '신규 글 없음' 등 — 연결 확인은 --test-telegram)",
        telegram_sent,
    )


def main() -> None:
    parser = argparse.ArgumentParser(description="구독 URL 크롤 → 신규만 요약 → Telegram")
    parser.add_argument("--dry-run", action="store_true", help="전송·state 갱신 없이 stdout")
    parser.add_argument("-v", "--verbose", action="store_true", help="DEBUG 로그")
    parser.add_argument("--only", type=str, default=None, help="해당 id 구독만 실행")
    parser.add_argument(
        "--test-telegram",
        action="store_true",
        help="Telegram 설정만 검증(테스트 메시지 1통 전송 후 종료)",
    )
    args = parser.parse_args()
    if args.test_telegram:
        configure_progress_logging(verbose=args.verbose)
        cfg = load_config()
        send_telegram(
            cfg,
            "📬 subscribe-tracker: Telegram 연결 테스트입니다. 이 메시지가 보이면 botToken·userId가 정상입니다.",
        )
        _log.info("--test-telegram: 전송 완료")
        return
    run(dry_run=args.dry_run, verbose=args.verbose, only_id=args.only)


if __name__ == "__main__":
    main()
