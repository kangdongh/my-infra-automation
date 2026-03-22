"""Google AI Gemini API release notes (devsite)."""

from __future__ import annotations

import re
from urllib.parse import urljoin

from subscribe_tracker.parsers._html import make_soup
from subscribe_tracker.parsers.base import ParsedItem


def parse_gemini_changelog(html: str, page_url: str) -> list[ParsedItem]:
    soup = make_soup(html)
    body = soup.select_one("div.devsite-article-body") or soup
    items: list[ParsedItem] = []
    for h2 in body.find_all("h2"):
        hid = (h2.get("id") or "").strip()
        if not re.match(r"^\d{2}-\d{2}-\d{4}$", hid):
            continue
        date_str = (h2.get("data-text") or h2.get_text(strip=True) or hid).strip()
        parts: list[str] = []
        for sib in h2.find_next_siblings():
            if sib.name == "h2":
                break
            parts.append(sib.get_text("\n", strip=True))
        snippet = "\n".join(p for p in parts if p).strip()[:3000]
        frag = f"#{hid}"
        url = urljoin(page_url, frag)
        items.append(
            ParsedItem(
                item_id=hid,
                title=f"Gemini API — {date_str}",
                date_str=date_str,
                url=url,
                content_snippet=snippet,
            )
        )
    return items
