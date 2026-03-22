"""Optional live HTTP checks (skip if offline / blocked)."""

from __future__ import annotations

import pytest
import httpx

from subscribe_tracker.llm import chat_completions
from functools import partial

from subscribe_tracker.parsers import PARSER_BY_TYPE, parse_rss_feed
from tests.test_helpers import (
    is_ollama_http_configured,
    is_telegram_configured,
    try_load_config,
)

LIVE_URLS = [
    ("anthropic_research", "https://www.anthropic.com/research"),
    ("deepmind_blog", "https://deepmind.google/blog/"),
    ("rss_feed", "https://developers.googleblog.com/feeds/posts/default?alt=rss"),
    ("rss_feed", "https://openai.com/news/rss.xml"),
    ("cursor_blog", "https://www.cursor.com/blog"),
    ("anthropic_news", "https://www.anthropic.com/news"),
    ("gemini_changelog", "https://ai.google.dev/gemini-api/docs/changelog"),
    ("openai_changelog", "https://developers.openai.com/api/docs/changelog"),
    ("cursor_changelog", "https://cursor.com/en-US/changelog"),
]


@pytest.fixture(scope="module")
def cfg():
    return try_load_config()


@pytest.mark.parametrize("ptype,url", LIVE_URLS)
def test_live_fetch_and_parse(ptype, url):
    try:
        with httpx.Client(timeout=45.0, follow_redirects=True) as client:
            r = client.get(
                url,
                headers={
                    "User-Agent": "subscribe-tracker-tests/1.0",
                    "Accept": (
                        "text/html,application/xhtml+xml,application/rss+xml,"
                        "application/atom+xml,application/xml;q=0.9,*/*;q=0.8"
                    ),
                },
            )
        r.raise_for_status()
    except (httpx.HTTPError, OSError) as e:
        pytest.skip(f"네트워크 불가: {e}")

    if ptype == "rss_feed" and "openai.com/news/rss" in url:
        parser = partial(parse_rss_feed, category_filter="Research")
    else:
        parser = PARSER_BY_TYPE[ptype]
    items = parser(r.text, url)
    assert len(items) >= 1, f"{ptype}: 파싱 결과 없음"


@pytest.mark.skipif(
    not is_telegram_configured(try_load_config()),
    reason="telegram 미설정",
)
def test_telegram_send_smoke(cfg):
    from subscribe_tracker.telegram import send_telegram

    send_telegram(cfg, "subscribe-tracker 연결 테스트 (무시해도 됨)")


@pytest.mark.skipif(
    not is_ollama_http_configured(try_load_config()),
    reason="Ollama HTTP 미사용 또는 미설정",
)
def test_ollama_chat(cfg):
    try:
        reply = chat_completions(
            cfg,
            [{"role": "user", "content": '한 단어로만 답하세요: "ok"'}],
            timeout=httpx.Timeout(5.0, read=90.0),
        )
    except (httpx.ConnectError, httpx.ReadTimeout, httpx.ConnectTimeout) as e:
        pytest.skip(f"Ollama 연결 불가: {e}")
    assert isinstance(reply, str) and len(reply) > 0
