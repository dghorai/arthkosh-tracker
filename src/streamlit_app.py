# -*- coding: utf-8 -*-
from __future__ import annotations

from pathlib import Path
import sys

_PROJECT_ROOT = Path(__file__).resolve().parent.parent
if str(_PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(_PROJECT_ROOT))

from src.config import BASE_DIR  # noqa: E402
from src.gui import main  # noqa: E402

if __name__ == "__main__":
    main()