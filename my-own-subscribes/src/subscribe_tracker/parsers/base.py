"""Parsed feed item."""

from __future__ import annotations

from dataclasses import dataclass


@dataclass
class ParsedItem:
    item_id: str
    title: str
    date_str: str
    url: str
    content_snippet: str
