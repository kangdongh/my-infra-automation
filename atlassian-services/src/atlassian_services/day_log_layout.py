"""날짜별 로그 디렉터리: events.json + summary-*.md + summaries-index.md."""

from __future__ import annotations

from collections.abc import Sequence
from pathlib import Path

EVENTS_JSON = "events.json"
SUMMARIES_INDEX_MD = "summaries-index.md"


def events_json_path(day_dir: Path) -> Path:
    return day_dir / EVENTS_JSON


def write_summaries_index_md(
    day_dir: Path,
    *,
    date_key: str,
    keys: Sequence[str],
    unit_label: str,
    service_title: str,
) -> Path:
    """
    summary-{키}.md 목록을 마크다운으로 나열.
    unit_label: 예) \"프로젝트\", \"스페이스\"
    """
    lines = [
        f"# 요약 목록 · {date_key}",
        "",
        f"- **{service_title}**",
        f"- 크롤 원본(JSON): [{EVENTS_JSON}]({EVENTS_JSON})",
        "",
    ]
    for k in sorted(keys):
        fn = f"summary-{k}.md"
        lines.append(f"- [{fn}]({fn}) — {unit_label} `{k}`")
    out = day_dir / SUMMARIES_INDEX_MD
    out.write_text("\n".join(lines) + "\n", encoding="utf-8")
    return out
