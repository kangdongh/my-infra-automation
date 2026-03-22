"""RSS 2.0 feed parser (Google Developers Blog, OpenAI news, etc.)."""

from __future__ import annotations

import re
import xml.etree.ElementTree as ET
from urllib.parse import urlparse

from subscribe_tracker.parsers.base import ParsedItem


def _strip_ns(tag: str) -> str:
    if "}" in tag:
        return tag.split("}", 1)[1]
    return tag


def _text(el: ET.Element | None) -> str:
    if el is None or el.text is None:
        return ""
    return el.text.strip()


def _item_categories(item: ET.Element) -> list[str]:
    cats: list[str] = []
    for child in item:
        if _strip_ns(child.tag) == "category":
            t = (child.text or "").strip()
            if t:
                cats.append(t)
    return cats


def _slug_from_link(link: str) -> str:
    path = urlparse(link).path.rstrip("/")
    parts = [p for p in path.split("/") if p]
    return parts[-1] if parts else link


def parse_rss_feed(
    html: str,
    page_url: str,
    *,
    category_filter: str | None = None,
) -> list[ParsedItem]:
    """Parse RSS/Atom-ish XML. ``html`` is the raw response body (XML).

    If ``category_filter`` is set, only items containing that exact category
    string (RSS ``<category>``) are kept (OpenAI news RSS).
    """
    root = ET.fromstring(html)
    channel = root.find("channel")
    if channel is None:
        # Atom: feed/entry
        ns = {"atom": "http://www.w3.org/2005/Atom"}
        entries = root.findall(".//atom:entry", ns)
        if entries:
            items: list[ParsedItem] = []
            seen: set[str] = set()
            for ent in entries:
                title_el = ent.find("atom:title", ns)
                link_el = ent.find('atom:link[@rel="alternate"]', ns)
                if link_el is None:
                    link_el = ent.find("atom:link", ns)
                updated_el = ent.find("atom:updated", ns)
                title = _text(title_el) if title_el is not None else ""
                link = ""
                if link_el is not None:
                    link = (link_el.get("href") or "").strip()
                date_str = _text(updated_el) if updated_el is not None else ""
                if not link:
                    continue
                slug = _slug_from_link(link)
                if slug in seen:
                    continue
                seen.add(slug)
                summary_el = ent.find("atom:summary", ns)
                snippet = _text(summary_el)[:2000] if summary_el is not None else ""
                items.append(
                    ParsedItem(
                        item_id=slug,
                        title=title or slug,
                        date_str=date_str,
                        url=link,
                        content_snippet=snippet,
                    )
                )
            return items
        return []

    item_els = channel.findall("item")
    filt = category_filter.strip() if category_filter else None
    items_out: list[ParsedItem] = []
    seen_ids: set[str] = set()

    for item_el in item_els:
        if filt:
            cats = _item_categories(item_el)
            if filt not in cats:
                continue

        title_el = item_el.find("title")
        link_el = item_el.find("link")
        pub_el = item_el.find("pubDate")
        desc_el = item_el.find("description")
        content_el = item_el.find("{http://purl.org/rss/1.0/modules/content/}encoded")

        title = _text(title_el)
        link = _text(link_el)
        if not link:
            continue
        date_str = _text(pub_el)
        snippet = ""
        if content_el is not None and content_el.text:
            snippet = re.sub(r"<[^>]+>", " ", content_el.text)[:2000]
        elif desc_el is not None and desc_el.text:
            snippet = re.sub(r"<[^>]+>", " ", desc_el.text)[:2000]

        slug = _slug_from_link(link)
        if slug in seen_ids:
            continue
        seen_ids.add(slug)
        items_out.append(
            ParsedItem(
                item_id=slug,
                title=title or slug,
                date_str=date_str,
                url=link,
                content_snippet=snippet.strip(),
            )
        )

    return items_out
