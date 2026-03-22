"""CLI progress logging (stderr)."""

from __future__ import annotations

import logging
import sys

_PKG = "subscribe_tracker"
_FORMAT = "%(asctime)s [%(levelname)s] %(message)s"
_DATE_FMT = "%H:%M:%S"


def configure_progress_logging(*, verbose: bool = False) -> None:
    pkg = logging.getLogger(_PKG)
    if not pkg.handlers:
        h = logging.StreamHandler(sys.stderr)
        h.setFormatter(logging.Formatter(_FORMAT, datefmt=_DATE_FMT))
        pkg.addHandler(h)
    pkg.setLevel(logging.DEBUG if verbose else logging.INFO)
    pkg.propagate = False
