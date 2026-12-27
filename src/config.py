# -*- coding: utf-8 -*-
from __future__ import annotations

from pathlib import Path
import streamlit as st

BASE_DIR = Path(__file__).resolve().parent.parent
DEFAULT_DB_PATH: Path = BASE_DIR / "artifacts" / "finance_tracker.db"
CURRENCY_SYMBOL = "₹"

_ACTIVE_DB_SESSION_KEY = "active_db_path"
_FALLBACK_DB_PATH: Path = DEFAULT_DB_PATH


def set_active_db_path(db_path: str | Path) -> Path:
    """Persist the chosen/created database path across session state and module fallback."""
    global _FALLBACK_DB_PATH
    resolved = Path(db_path).expanduser().resolve()
    _FALLBACK_DB_PATH = resolved
    try:
        st.session_state[_ACTIVE_DB_SESSION_KEY] = str(resolved)
    except Exception:
        # Outside an active Streamlit runtime context, keep module fallback updated.
        pass
    return resolved


def get_active_db_path() -> Path:
    """Return the active database path if set, otherwise DEFAULT_DB_PATH."""
    try:
        session_val = st.session_state.get(_ACTIVE_DB_SESSION_KEY)
        if session_val:
            return Path(session_val).expanduser().resolve()
    except Exception:
        pass
    return _FALLBACK_DB_PATH


def reset_active_db_path() -> None:
    """Clear the active database override so DEFAULT_DB_PATH is used again."""
    global _FALLBACK_DB_PATH
    _FALLBACK_DB_PATH = DEFAULT_DB_PATH
    try:
        st.session_state.pop(_ACTIVE_DB_SESSION_KEY, None)
    except Exception:
        pass


def __getattr__(name: str):
    """Resolve DEFAULT_DB_PATH (and DB_PATH) dynamically to the active database path."""
    if name in ("DEFAULT_DB_PATH", "DB_PATH"):
        return get_active_db_path()
    raise AttributeError(f"module {__name__!r} has no attribute {name!r}")