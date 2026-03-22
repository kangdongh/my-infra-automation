"""Telegram Bot API sendMessage with chunking."""

from __future__ import annotations

import html
import re
from typing import Any

import httpx

TG_LIMIT = 4000

_AGENT_NOISE_LINE_RES = (
    re.compile(r"^\s*파일\s*내용\s*읽는\s*중입니다\.?\s*$", re.IGNORECASE),
    re.compile(r"^\s*Reading\s+file\s+contents?\.?\s*$", re.IGNORECASE),
)


def strip_agent_status_lines(text: str) -> str:
    lines = text.splitlines()
    i = 0
    while i < len(lines):
        s = lines[i]
        if not s.strip():
            i += 1
            continue
        if any(p.match(s) for p in _AGENT_NOISE_LINE_RES):
            i += 1
            continue
        break
    return "\n".join(lines[i:]).lstrip("\n")


def _md_double_star_to_html(segment: str) -> str:
    out: list[str] = []
    pos = 0
    for m in re.finditer(r"\*\*(.+?)\*\*", segment, re.DOTALL):
        out.append(html.escape(segment[pos : m.start()]))
        out.append("<b>" + html.escape(m.group(1)) + "</b>")
        pos = m.end()
    out.append(html.escape(segment[pos:]))
    return "".join(out)


def format_summary_markdown_for_telegram_html(text: str) -> str:
    s = strip_agent_status_lines(text)
    out_lines: list[str] = []
    for line in s.splitlines():
        hm = re.match(r"^#{1,6}\s+(.*)$", line)
        if hm:
            inner = _md_double_star_to_html(hm.group(1).strip())
            out_lines.append("<b>" + inner + "</b>")
        else:
            out_lines.append(_md_double_star_to_html(line))
    return "\n".join(out_lines)


def chunk_text(text: str, limit: int = TG_LIMIT) -> list[str]:
    s = str(text)
    if len(s) <= limit:
        return [s]
    chunks: list[str] = []
    rest = s
    while rest:
        if len(rest) <= limit:
            chunks.append(rest)
            break
        cut = rest.rfind("\n\n", 0, limit)
        if cut < limit * 0.5:
            cut = rest.rfind("\n", 0, limit)
        if cut < limit * 0.5:
            cut = limit
        chunks.append(rest[:cut].rstrip())
        rest = rest[cut:].lstrip()
    return [c for c in chunks if c]


def send_telegram(cfg: dict[str, Any], text: str, *, timeout: float = 60.0) -> None:
    bot = (cfg.get("telegram") or {}).get("botToken")
    chat_id = (cfg.get("telegram") or {}).get("userId")
    if not bot or not chat_id:
        raise ValueError("config.telegram.botToken / userId 필요")
    from urllib.parse import quote

    tg = cfg.get("telegram") or {}
    use_html = tg.get("parseMode", "HTML") != "plain"
    safe_url = f"https://api.telegram.org/bot{quote(str(bot), safe='')}/sendMessage"
    parts = chunk_text(text)
    with httpx.Client(timeout=timeout) as client:
        for i, part in enumerate(parts):
            prefix = f"[{i + 1}/{len(parts)}]\n" if len(parts) > 1 else ""
            raw_text = prefix + part
            if use_html:
                html_body = (
                    (html.escape(prefix) if prefix else "")
                    + format_summary_markdown_for_telegram_html(part)
                )
                body: dict[str, Any] = {
                    "chat_id": chat_id,
                    "text": html_body,
                    "parse_mode": "HTML",
                    "disable_web_page_preview": True,
                }
            else:
                body = {
                    "chat_id": chat_id,
                    "text": raw_text,
                    "disable_web_page_preview": True,
                }
            r = client.post(safe_url, json=body)
            if r.status_code != 200:
                raise RuntimeError(
                    f"Telegram sendMessage failed {r.status_code}: {r.text[:500]}"
                )
