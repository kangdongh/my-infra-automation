"""Cursor changelog page."""

from __future__ import annotations

import re
from urllib.parse import urljoin, urlparse

from subscribe_tracker.parsers._html import make_soup
from subscribe_tracker.parsers.base import ParsedItem


def parse_cursor_changelog(html: str, page_url: str) -> list[ParsedItem]:
    soup = make_soup(html)
    base = f"{urlparse(page_url).scheme}://{urlparse(page_url).netloc}"
    seen: set[str] = set()
    items: list[ParsedItem] = []

    for art in soup.find_all("article"):
        time_a = art.find("a", href=re.compile(r"^/changelog/[^/]+/?$"))
        if not time_a:
            continue
        href = (time_a.get("href") or "").rstrip("/")
        m = re.search(r"/changelog/([^/]+)$", href)
        if not m:
            continue
        slug = m.group(1)
        if slug in seen:
            continue
        seen.add(slug)
        url = urljoin(base, href)
        t_el = time_a.find("time")
        date_str = ""
        if t_el:
            date_str = t_el.get("datetime") or t_el.get_text(strip=True)
        if not date_str:
            date_str = time_a.get_text(strip=True)
        h1 = art.find("h1")
        title = ""
        if h1:
            inner_a = h1.find("a", href=True)
            title = (
                inner_a.get_text(strip=True)
                if inner_a
                else h1.get_text(" ", strip=True)
            )
        if not title:
            title = slug.replace("-", " ")
        prose = art.find("div", class_=re.compile(r"prose", re.I))
        snippet = ""
        if prose:
            snippet = prose.get_text("\n", strip=True)[:2000]
        items.append(
            ParsedItem(
                item_id=slug,
                title=title,
                date_str=date_str,
                url=url,
                content_snippet=snippet,
            )
        )

    if not items:
        scope = soup.find("main", id="main") or soup.find("main") or soup
        for a in scope.select('a[href^="/changelog/"]'):
            href = (a.get("href") or "").rstrip("/")
            m = re.search(r"^/changelog/([^/]+)$", href)
            if not m:
                continue
            slug = m.group(1)
            if slug in seen:
                continue
            seen.add(slug)
            url = urljoin(base, href)
            t_el = a.find("time")
            date_str = ""
            if t_el:
                date_str = t_el.get("datetime") or t_el.get_text(strip=True)
            if not date_str:
                date_str = a.get_text(strip=True)
            title = slug.replace("-", " ")
            items.append(
                ParsedItem(
                    item_id=slug,
                    title=title,
                    date_str=date_str,
                    url=url,
                    content_snippet="",
                )
            )

    return items
