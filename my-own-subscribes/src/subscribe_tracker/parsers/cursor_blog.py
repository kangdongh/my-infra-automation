"""Cursor /blog listing."""

from __future__ import annotations

import re
from urllib.parse import urljoin, urlparse

from subscribe_tracker.parsers._html import make_soup
from subscribe_tracker.parsers.base import ParsedItem

_SKIP_SEGMENTS = frozenset({"page", "topic"})


def parse_cursor_blog(html: str, page_url: str) -> list[ParsedItem]:
    soup = make_soup(html)
    base = f"{urlparse(page_url).scheme}://{urlparse(page_url).netloc}"
    seen: set[str] = set()
    items: list[ParsedItem] = []

    for a in soup.select('a[href^="/blog/"]'):
        href = (a.get("href") or "").strip().rstrip("/")
        m = re.match(r"^/blog/([^/]+)$", href)
        if not m:
            continue
        slug = m.group(1)
        if slug in _SKIP_SEGMENTS:
            continue
        if slug in seen:
            continue
        seen.add(slug)
        url = urljoin(base, href)
        time_el = a.find("time")
        date_str = ""
        if time_el:
            date_str = time_el.get("datetime") or time_el.get_text(strip=True)
        paras = a.find_all("p", recursive=True)
        title = ""
        snippet = ""
        if paras:
            title = paras[0].get_text(" ", strip=True)
            if len(paras) > 1:
                snippet = paras[1].get_text(" ", strip=True)[:2000]
        if not title:
            title = slug.replace("-", " ")
        items.append(
            ParsedItem(
                item_id=slug,
                title=title,
                date_str=date_str,
                url=url,
                content_snippet=snippet,
            )
        )

    return items
