"""CLI 진행 상황용 로깅 (stderr, INFO 기본)."""

from __future__ import annotations

import logging
import sys

_PKG = "gmail_digest"
_FORMAT = "%(asctime)s [%(levelname)s] %(message)s"
_DATE_FMT = "%H:%M:%S"


def configure_progress_logging(*, verbose: bool = False) -> None:
    """
    gmail_digest 패키지 로거만 설정. 루트 로거는 건드리지 않음.
    verbose=True 이면 DEBUG (Gmail 검색 페이지 등).
    """
    pkg = logging.getLogger(_PKG)
    if not pkg.handlers:
        h = logging.StreamHandler(sys.stderr)
        h.setFormatter(logging.Formatter(_FORMAT, datefmt=_DATE_FMT))
        pkg.addHandler(h)
    pkg.setLevel(logging.DEBUG if verbose else logging.INFO)
    pkg.propagate = False
