"""Entry point for `python -m lore`."""

from __future__ import annotations

import sys

from lore.cli import main

if __name__ == "__main__":
    sys.exit(main())
