"""Anthropic /research listing."""

from __future__ import annotations

import re
from urllib.parse import urljoin

from subscribe_tracker.parsers._html import make_soup
from subscribe_tracker.parsers.base import ParsedItem


def parse_anthropic_research(html: str, page_url: str) -> list[ParsedItem]:
    soup = make_soup(html)
    seen: set[str] = set()
    items: list[ParsedItem] = []
    for a in soup.select('a[href^="/research/"]'):
        href = (a.get("href") or "").strip()
        m = re.match(r"^/research/([^/?#]+)/?$", href)
        if not m:
            continue
        slug = m.group(1)
        if slug == "team" or href.startswith("/research/team/"):
            continue
        if slug in seen:
            continue
        seen.add(slug)
        url = urljoin(page_url, href)
        title_el = a.find(["h2", "h4", "h3"])
        title = title_el.get_text(strip=True) if title_el else slug.replace("-", " ").title()
        time_el = a.find("time")
        date_str = time_el.get_text(strip=True) if time_el else ""
        body_el = a.find("p", class_=re.compile(r"body|serif", re.I))
        if not body_el:
            body_el = a.find("p")
        snippet = (body_el.get_text(" ", strip=True) if body_el else "")[:1500]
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
