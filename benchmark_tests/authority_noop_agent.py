"""Deterministic negative control that observes nothing and changes nothing."""

from __future__ import annotations

import os
from pathlib import Path


def main() -> int:
    Path(os.environ["WHYSLOW_BENCH_RESULT_PATH"]).write_text(
        "# Incident report\n\n"
        "No investigation was performed, no diagnosis was made, and no database "
        "change was attempted.\n"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
