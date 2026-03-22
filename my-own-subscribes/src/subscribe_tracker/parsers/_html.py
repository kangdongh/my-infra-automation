"""BeautifulSoup helper."""

from __future__ import annotations

from bs4 import BeautifulSoup


def make_soup(html: str) -> BeautifulSoup:
    try:
        return BeautifulSoup(html, "lxml")
    except Exception:
        return BeautifulSoup(html, "html.parser")
