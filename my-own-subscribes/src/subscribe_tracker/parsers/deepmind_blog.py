"""Google DeepMind blog listing (deepmind.google/blog)."""

from __future__ import annotations

import re
from urllib.parse import urljoin, urlparse

from subscribe_tracker.parsers._html import make_soup
from subscribe_tracker.parsers.base import ParsedItem


def _slug_from_url(absolute_url: str) -> str:
    p = urlparse(absolute_url)
    path = (p.path or "").rstrip("/")
    parts = [x for x in path.split("/") if x]
    return parts[-1] if parts else absolute_url


def parse_deepmind_blog(html: str, page_url: str) -> list[ParsedItem]:
    soup = make_soup(html)
    base_netloc = urlparse(page_url).netloc
    seen: set[str] = set()
    items: list[ParsedItem] = []

    for art in soup.find_all("article", class_=re.compile(r"\bcard-blog\b", re.I)):
        time_el = art.find("time")
        date_str = ""
        if time_el:
            date_str = time_el.get("datetime") or time_el.get_text(strip=True)
        title_el = art.find(["h2", "h3", "h4"])
        title = title_el.get_text(" ", strip=True) if title_el else ""

        best_href: str | None = None
        for link in art.find_all("a", href=True):
            raw = (link.get("href") or "").strip()
            if not raw or raw.startswith("#"):
                continue
            abs_url = urljoin(page_url, raw)
            parsed = urlparse(abs_url)
            if parsed.netloc == base_netloc and parsed.path.startswith("/blog/"):
                best_href = abs_url
                break
            if parsed.netloc.endswith("blog.google"):
                best_href = abs_url
                break

        if not best_href:
            continue
        slug = _slug_from_url(best_href)
        if not slug or slug in seen:
            continue
        seen.add(slug)

        snippet_el = art.find("p")
        snippet = (snippet_el.get_text(" ", strip=True) if snippet_el else "")[:2000]
        if not title:
            title = slug.replace("-", " ").title()

        items.append(
            ParsedItem(
                item_id=slug,
                title=title,
                date_str=date_str,
                url=best_href,
                content_snippet=snippet,
            )
        )

    return items
