"""Gmail multi-account digest: collect → label → LLM → Telegram."""

from __future__ import annotations

import argparse
import json
import logging
import sys
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import datetime
from pathlib import Path
from typing import Any

from zoneinfo import ZoneInfo

from gmail_digest.config import (
    load_accounts,
    load_config,
    load_profile,
    merge_filter,
    parallel_accounts_count,
    resolve_token_path,
)
from gmail_digest.digest import (
    build_digest_text,
    build_llm_user_prompt,
    filter_mode_summary,
)
from gmail_digest.gmail_client import build_gmail_service, collect_account_messages
from gmail_digest.llm import max_user_content_chars, summarize_with_profile, truncate_user_content
from gmail_digest.logutil import configure_progress_logging
from gmail_digest.paths import service_root
from gmail_digest.telegram import send_telegram

_log = logging.getLogger(__name__)


def date_key_for_log(cfg: dict[str, Any]) -> str:
    tz_name = cfg.get("timezone") or "Asia/Seoul"
    try:
        z = ZoneInfo(str(tz_name))
    except Exception:
        z = ZoneInfo("UTC")
    return datetime.now(z).strftime("%Y-%m-%d")


def _collect_one_account(
    acc: dict[str, Any],
    cfg: dict[str, Any],
    global_filter: dict[str, Any],
    *,
    dry_run: bool,
) -> list[dict[str, Any]]:
    merged = merge_filter(global_filter, acc.get("filter"))
    token_path = resolve_token_path(str(acc["tokenFile"]))
    if not token_path.is_file():
        raise FileNotFoundError(f"토큰 없음: {token_path} ({acc.get('label')})")
    service = build_gmail_service(token_path)
    rows, _ = collect_account_messages(
        service,
        merged,
        str(acc["label"]).strip(),
        apply_labels=not dry_run,
    )
    return rows


def run(
    *,
    dry_run: bool = False,
    parallel_accounts: int | None = None,
    verbose: bool = False,
) -> None:
    configure_progress_logging(verbose=verbose)
    cfg = load_config()
    profile = load_profile()
    accounts = load_accounts(cfg)
    global_filter = cfg.get("filter")
    if not isinstance(global_filter, dict):
        print("config.filter 객체가 필요합니다.", file=sys.stderr)
        sys.exit(1)

    workers = parallel_accounts_count(cfg, parallel_accounts)
    mode = "순차" if workers <= 1 else f"병렬(workers={workers})"
    _log.info(
        "다이제스트 시작 (계정 %s개, %s, dry_run=%s)",
        len(accounts),
        mode,
        dry_run,
    )

    all_rows: list[dict[str, Any]] = []
    if workers <= 1:
        for i, acc in enumerate(accounts, start=1):
            label = str(acc.get("label") or "?")
            _log.info("계정 수집 [%s/%s]: %s", i, len(accounts), label)
            all_rows.extend(_collect_one_account(acc, cfg, global_filter, dry_run=dry_run))
            _log.info(
                "계정 수집 완료 [%s/%s]: %s (누적 메시지 %s건)",
                i,
                len(accounts),
                label,
                len(all_rows),
            )
    else:
        with ThreadPoolExecutor(max_workers=workers) as ex:
            futs = {
                ex.submit(
                    _collect_one_account, acc, cfg, global_filter, dry_run=dry_run
                ): acc
                for acc in accounts
            }
            done = 0
            for fut in as_completed(futs):
                acc = futs[fut]
                label = str(acc.get("label") or "?")
                try:
                    chunk = fut.result()
                    all_rows.extend(chunk)
                    done += 1
                    _log.info(
                        "계정 수집 완료 [%s/%s]: %s (이번 %s건, 누적 %s건)",
                        done,
                        len(accounts),
                        label,
                        len(chunk),
                        len(all_rows),
                    )
                except Exception as e:
                    _log.exception("계정 수집 실패: %s (%s)", label, e)
                    print(f"계정 수집 실패: {e}", file=sys.stderr)
                    sys.exit(1)

    _log.info("전체 수집 건수: %s (시간순 정렬 중)", len(all_rows))
    all_rows.sort(key=lambda r: -int(r.get("internalDate") or 0))

    filter_summary = " | ".join(
        f"{a['label']}: {filter_mode_summary(merge_filter(global_filter, a.get('filter')))}"
        for a in accounts
    )

    if not all_rows:
        msg = "조건에 맞는 새 메일이 없습니다."
        _log.info("조기 종료: 수집된 메일 없음")
        print(msg)
        if not dry_run:
            _log.info("Telegram 전송 (빈 결과 안내)")
            send_telegram(cfg, f"📧 Gmail 다이제스트\n\n{msg}")
        return

    _log.info("다이제스트 본문 생성 중… (%s건)", len(all_rows))
    digest = build_digest_text(all_rows)
    date_key = date_key_for_log(cfg)
    log_dir = service_root() / "logs" / date_key
    _log.info("로그 디렉터리 저장: %s", log_dir)
    log_dir.mkdir(parents=True, exist_ok=True)
    (log_dir / "messages.json").write_text(
        json.dumps(
            {
                "date": date_key,
                "filterSummary": filter_summary,
                "count": len(all_rows),
                "messages": all_rows,
            },
            ensure_ascii=False,
            indent=2,
        ),
        encoding="utf-8",
    )
    _log.info("messages.json 저장 완료")

    user_prompt = build_llm_user_prompt(digest, filter_summary=filter_summary)
    _log.info("LLM용 프롬프트 길이≈%s자", len(user_prompt))

    if dry_run:
        _log.info("dry-run: LLM·Telegram 생략, 다이제스트 일부만 stdout")
        print("--- 다이제스트 (일부) ---\n")
        print(digest[:8000])
        if len(digest) > 8000:
            print("\n... (잘림)")
        return

    max_c = max_user_content_chars(cfg)
    truncated = truncate_user_content(user_prompt, max_c)
    if len(truncated) < len(user_prompt):
        _log.info("프롬프트 truncate 적용 (%s → %s자)", len(user_prompt), len(truncated))
    try:
        summary = summarize_with_profile(cfg, profile, truncated).strip()
    except Exception as e:
        _log.warning("요약 단계 예외: %s", e)
        summary = f"요약 실패: {e}\n\n원본 목록 일부:\n{digest[:3500]}"
        if len(digest) > 3500:
            summary += "\n\n...(잘림)"

    (log_dir / "summary.md").write_text(summary + "\n", encoding="utf-8")
    _log.info("summary.md 저장 완료")
    header = f"📧 Gmail 다이제스트 ({date_key}, {len(all_rows)}통)\n\n"
    _log.info("Telegram 전송 중…")
    send_telegram(cfg, header + summary)
    _log.info("Telegram 전송 완료")
    print("Telegram 전송 완료, 로그:", log_dir)


def main() -> None:
    parser = argparse.ArgumentParser(description="Gmail 다이제스트 → 요약 → Telegram")
    parser.add_argument("--dry-run", action="store_true", help="라벨 부착·요약·전송 생략, 수집만")
    parser.add_argument(
        "--parallel-accounts",
        type=int,
        default=None,
        help="계정별 Gmail 수집 동시 실행 수 (config.ollama.parallelAccounts 보다 우선)",
    )
    parser.add_argument(
        "-v",
        "--verbose",
        action="store_true",
        help="진행 로그 DEBUG (Gmail 검색 페이지 등)",
    )
    args = parser.parse_args()
    run(
        dry_run=args.dry_run,
        parallel_accounts=args.parallel_accounts,
        verbose=args.verbose,
    )


if __name__ == "__main__":
    main()
