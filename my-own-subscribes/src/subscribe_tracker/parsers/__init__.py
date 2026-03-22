"""HTML parsers by subscription type."""

from __future__ import annotations

from typing import Callable

from subscribe_tracker.parsers.anthropic_news import parse_anthropic_news
from subscribe_tracker.parsers.anthropic_research import parse_anthropic_research
from subscribe_tracker.parsers.base import ParsedItem
from subscribe_tracker.parsers.cursor_blog import parse_cursor_blog
from subscribe_tracker.parsers.cursor_changelog import parse_cursor_changelog
from subscribe_tracker.parsers.deepmind_blog import parse_deepmind_blog
from subscribe_tracker.parsers.gemini_changelog import parse_gemini_changelog
from subscribe_tracker.parsers.openai_changelog import parse_openai_changelog
from subscribe_tracker.parsers.rss_feed import parse_rss_feed

PARSER_BY_TYPE: dict[str, Callable[..., list[ParsedItem]]] = {
    "anthropic_news": parse_anthropic_news,
    "anthropic_research": parse_anthropic_research,
    "cursor_blog": parse_cursor_blog,
    "cursor_changelog": parse_cursor_changelog,
    "deepmind_blog": parse_deepmind_blog,
    "gemini_changelog": parse_gemini_changelog,
    "openai_changelog": parse_openai_changelog,
    "rss_feed": parse_rss_feed,
}

__all__ = [
    "ParsedItem",
    "PARSER_BY_TYPE",
    "parse_anthropic_news",
    "parse_anthropic_research",
    "parse_cursor_blog",
    "parse_cursor_changelog",
    "parse_deepmind_blog",
    "parse_gemini_changelog",
    "parse_openai_changelog",
    "parse_rss_feed",
]
