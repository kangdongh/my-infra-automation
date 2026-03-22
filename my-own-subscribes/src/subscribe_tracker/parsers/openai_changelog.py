"""OpenAI developers.openai.com API changelog (Astro SSR HTML)."""

from __future__ import annotations

import re

from subscribe_tracker.parsers._html import make_soup
from subscribe_tracker.parsers.base import ParsedItem


def _month_heading_for_grid(grid) -> str:
    p = grid.parent
    depth = 0
    while p is not None and depth < 12:
        for h3 in p.find_all("h3", recursive=False):
            t = h3.get_text(strip=True)
            if re.search(r",\s*20\d{2}$", t):
                return t
        p = p.parent
        depth += 1
    return ""


def _grid_row_classes(classes) -> bool:
    if not classes:
        return False
    s = " ".join(classes) if isinstance(classes, list) else str(classes)
    return "grid-cols-[3rem_1fr]" in s


def parse_openai_changelog(html: str, page_url: str) -> list[ParsedItem]:
    soup = make_soup(html)
    items: list[ParsedItem] = []

    for grid in soup.find_all("div", class_=lambda c: _grid_row_classes(c)):
        cells = [ch for ch in grid.find_all(recursive=False) if getattr(ch, "name", None)]
        if len(cells) < 2:
            continue
        left, right = cells[0], cells[1]
        date_badge = left.find("div", class_=re.compile(r"Badge", re.I))
        if not date_badge:
            continue
        day_part = date_badge.get_text(strip=True)
        if not re.match(r"^[A-Z][a-z]{2}\s+\d{1,2}$", day_part):
            continue

        month = _month_heading_for_grid(grid)
        kind = ""
        tags: list[str] = []
        flex = right.find("div", class_=re.compile(r"flex\s+flex-wrap", re.I))
        if flex:
            for badge in flex.find_all("div", class_=re.compile(r"Badge", re.I)):
                sp = badge.find("span", class_=re.compile(r"capitalize", re.I))
                raw = sp.get_text(strip=True) if sp else badge.get_text(strip=True)
                if raw.lower() in ("feature", "update", "fix", "announcement", "deprecation"):
                    kind = raw
                elif raw:
                    tags.append(raw)

        md = right.find("div", class_=re.compile(r"MarkdownContent|ChangelogMarkdown", re.I))
        snippet = md.get_text("\n", strip=True) if md else ""
        snippet = snippet[:2000]

        tags_part = "|".join(tags) if tags else "general"
        item_key = f"{month}::{day_part}::{kind or 'entry'}::{tags_part}"

        title = f"{day_part} ({month}) — {kind or 'Update'}"
        if tags:
            title += f" — {', '.join(tags[:4])}"

        items.append(
            ParsedItem(
                item_id=item_key,
                title=title,
                date_str=f"{month} {day_part}".strip(),
                url=page_url,
                content_snippet=snippet,
            )
        )

    counts: dict[str, int] = {}
    out: list[ParsedItem] = []
    for it in items:
        k = it.item_id
        c = counts.get(k, 0)
        counts[k] = c + 1
        iid = k if c == 0 else f"{k}#{c}"
        out.append(
            ParsedItem(
                item_id=iid,
                title=it.title,
                date_str=it.date_str,
                url=it.url,
                content_snippet=it.content_snippet,
            )
        )
    return out
