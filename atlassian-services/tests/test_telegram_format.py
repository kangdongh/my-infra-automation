"""텔레그램 전송 전 마크다운·에이전트 잡음 정리."""

from __future__ import annotations

from atlassian_services.telegram import (
    format_summary_markdown_for_telegram_html,
    strip_agent_status_lines,
)


def test_strip_agent_status_lines_korean() -> None:
    raw = "파일 내용 읽는 중입니다.\n\n## 프로젝트 X\n\n본문"
    assert strip_agent_status_lines(raw).startswith("## 프로젝트 X")


def test_strip_agent_status_lines_english() -> None:
    raw = "Reading file contents.\n\nHello"
    assert strip_agent_status_lines(raw) == "Hello"


def test_format_telegram_html_heading_and_bold() -> None:
    raw = "## 프로젝트 ST\n\n**ST-1** (요약) 완료."
    html_out = format_summary_markdown_for_telegram_html(raw)
    lines = html_out.split("\n")
    assert lines[0] == "<b>프로젝트 ST</b>"
    assert "<b>ST-1</b>" in html_out
    assert "**" not in html_out


def test_format_telegram_html_escapes_ampersand() -> None:
    raw = "A & B **굵게**"
    html_out = format_summary_markdown_for_telegram_html(raw)
    assert "&amp;" in html_out
    assert "<b>굵게</b>" in html_out
