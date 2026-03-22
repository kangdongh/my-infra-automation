"""Parser unit tests (fixture HTML)."""

from __future__ import annotations

from subscribe_tracker.parsers.anthropic_news import parse_anthropic_news
from subscribe_tracker.parsers.anthropic_research import parse_anthropic_research
from subscribe_tracker.parsers.cursor_blog import parse_cursor_blog
from subscribe_tracker.parsers.cursor_changelog import parse_cursor_changelog
from subscribe_tracker.parsers.deepmind_blog import parse_deepmind_blog
from subscribe_tracker.parsers.gemini_changelog import parse_gemini_changelog
from subscribe_tracker.parsers.openai_changelog import parse_openai_changelog
from subscribe_tracker.parsers.rss_feed import parse_rss_feed


ANTHROPIC_HTML = """
<html><body>
<ul class="PublicationList-module-scss-module__KxYrHG__list">
<li><a href="/news/foo-bar" class="x">
  <div class="meta"><time>Feb 1, 2026</time></div>
  <h4 class="headline-6">Hello Foo</h4>
  <p class="body-3 serif">Snippet text here.</p>
</a></li>
</ul>
<a href="/news/other-slug"><h4>Other</h4><time>Jan 1, 2026</time></a>
</body></html>
"""

GEMINI_HTML = """
<div class="devsite-article-body">
<h2 id="03-19-2026" data-text="March 19, 2026">March 19, 2026</h2>
<ul><li>First bullet change.</li></ul>
<h2 id="03-18-2026" data-text="March 18, 2026">March 18, 2026</h2>
<p>Older.</p>
</div>
"""

CURSOR_HTML = """
<main id="main">
<article>
<div class="mb-v2"><p class="sticky">
<a href="/changelog/composer-2"><time datetime="2026-03-19">Mar 19, 2026</time></a>
</p></div>
<div><header><h1 id="composer-2"><a href="/changelog/composer-2">Composer 2</a></h1></header>
<div class="prose prose--block"><p>Body line one.</p></div>
</div></article>
</main>
"""

ANTHROPIC_RESEARCH_HTML = """
<html><body>
<a href="/research/labor-market-impacts">
  <time>Mar 5, 2026</time>
  <h4>Labor market impacts of AI</h4>
  <p class="body-3 serif">New measure and early evidence.</p>
</a>
<a href="/research/team/alignment"><h4>Team</h4></a>
</body></html>
"""

CURSOR_BLOG_HTML = """
<html><body>
<a class="card" href="/blog/composer-2">
  <p class="type-base">Introducing Composer 2</p>
  <p class="type-base text-theme-text-sec">Frontier-level coding.</p>
  <time datetime="2026-03-19T00:00:00.000Z">Mar 19, 2026</time>
</a>
<a href="/blog/page/2">Next</a>
</body></html>
"""

DEEPMIND_BLOG_HTML = """
<html><body>
<article class="card card-blog card--large_text_media">
  <a href="https://blog.google/innovation-and-ai/models-and-research/google-deepmind/project-genie">x</a>
  <time datetime="January 2026">January 2026</time>
  <h3>Project Genie</h3>
  <p>Experimenting with worlds.</p>
</article>
<article class="card card-blog card--small_h">
  <a href="/blog/10-years-of-alphago/">x</a>
  <time datetime="March 2026">March 2026</time>
  <h3>AlphaGo impact</h3>
</article>
</body></html>
"""

RSS_SAMPLE = """<?xml version="1.0" encoding="UTF-8"?>
<rss version="2.0"><channel>
<item>
  <title><![CDATA[Research paper A]]></title>
  <link>https://openai.com/index/paper-a</link>
  <pubDate>Mon, 1 Jan 2026 00:00:00 GMT</pubDate>
  <category><![CDATA[Research]]></category>
</item>
<item>
  <title>Company post</title>
  <link>https://openai.com/index/company-b</link>
  <category><![CDATA[Company]]></category>
</item>
</channel></rss>
"""

OPENAI_HTML = """
<div class="_ChangelogPage_oobxc_1">
<div class="mb-12">
<h3 class="_ChangelogSectionTitle_oobxc_39">March, 2026</h3>
<div class="mt-5">
<div class="grid grid-cols-[3rem_1fr] items-start gap-x-4 gap-y-2">
<div><div class="_Badge_9os74_1">Mar 17</div></div>
<div>
<div class="flex flex-wrap gap-2 mb-2">
<div class="_Badge_9os74_1"><span class="capitalize">Feature</span></div>
<div class="_Badge_9os74_1">gpt-5.4-mini</div>
</div>
<div class="_MarkdownContent_abpsh_1"><p>Released mini model.</p></div>
</div>
</div>
</div>
</div>
</div>
"""


def test_anthropic_news():
    items = parse_anthropic_news(ANTHROPIC_HTML, "https://www.anthropic.com/news")
    ids = {it.item_id for it in items}
    assert "foo-bar" in ids
    assert "other-slug" in ids
    foo = next(it for it in items if it.item_id == "foo-bar")
    assert "Hello Foo" in foo.title
    assert "Snippet" in foo.content_snippet


def test_gemini_changelog():
    items = parse_gemini_changelog(GEMINI_HTML, "https://ai.google.dev/gemini-api/docs/changelog")
    by_id = {it.item_id: it for it in items}
    assert "03-19-2026" in by_id
    assert "First bullet" in by_id["03-19-2026"].content_snippet


def test_cursor_changelog():
    items = parse_cursor_changelog(CURSOR_HTML, "https://cursor.com/en-US/changelog")
    slugs = {it.item_id for it in items}
    assert "composer-2" in slugs
    it = next(x for x in items if x.item_id == "composer-2")
    assert "Composer 2" in it.title


def test_openai_changelog():
    items = parse_openai_changelog(OPENAI_HTML, "https://developers.openai.com/api/docs/changelog")
    assert len(items) >= 1
    assert any("Mar 17" in it.date_str for it in items)
    assert any("mini" in it.content_snippet.lower() for it in items)


def test_anthropic_research():
    items = parse_anthropic_research(
        ANTHROPIC_RESEARCH_HTML,
        "https://www.anthropic.com/research",
    )
    ids = {it.item_id for it in items}
    assert "labor-market-impacts" in ids
    assert "team" not in ids
    it = next(x for x in items if x.item_id == "labor-market-impacts")
    assert "Labor market" in it.title


def test_cursor_blog():
    items = parse_cursor_blog(CURSOR_BLOG_HTML, "https://www.cursor.com/blog")
    slugs = {it.item_id for it in items}
    assert "composer-2" in slugs
    assert "page" not in slugs
    it = next(x for x in items if x.item_id == "composer-2")
    assert "Composer 2" in it.title


def test_deepmind_blog():
    items = parse_deepmind_blog(DEEPMIND_BLOG_HTML, "https://deepmind.google/blog/")
    by_id = {it.item_id: it for it in items}
    assert "project-genie" in by_id
    assert "10-years-of-alphago" in by_id


def test_rss_feed_no_filter():
    items = parse_rss_feed(RSS_SAMPLE, "https://openai.com/news/rss.xml")
    ids = {it.item_id for it in items}
    assert "paper-a" in ids
    assert "company-b" in ids


def test_rss_feed_category_filter():
    items = parse_rss_feed(
        RSS_SAMPLE,
        "https://openai.com/news/rss.xml",
        category_filter="Research",
    )
    assert len(items) == 1
    assert items[0].item_id == "paper-a"
