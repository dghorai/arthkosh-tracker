# -*- coding: utf-8 -*-
from __future__ import annotations

from datetime import timedelta
import json
from pathlib import Path
import sqlite3

import pandas as pd
import streamlit as st

from .config import DEFAULT_DB_PATH


MONTHS = [
    "January",
    "February",
    "March",
    "April",
    "May",
    "June",
    "July",
    "August",
    "September",
    "October",
    "November",
    "December",
]

MONTH_SHORT_LABELS = {
    "January": "Jan",
    "February": "Feb",
    "March": "Mar",
    "April": "Apr",
    "May": "May",
    "June": "Jun",
    "July": "Jul",
    "August": "Aug",
    "September": "Sep",
    "October": "Oct",
    "November": "Nov",
    "December": "Dec",
}

STATUS_OPTIONS = ["✅", "⏸️", "❌"]
BLOCK_OPTIONS = ["Savings", "Needs", "Wants"]
TIME_PREFERENCE_OPTIONS = [
    "1st of the month",
    "5th of the month",
    "10th of the month",
    "15th of the month",
    "End of the month",
    "Flexible",
]

T1_COLUMNS = ["Block", "Category", "Required", "Schedule"]
T2_COLUMNS = ["Category"] + MONTHS
T3_COLUMNS = ["Block", "Category", "Actual Amount", "Hold With"]
BLANK_ROWS_PER_BLOCK = 5

BLOCK_STYLES = {
    "Savings": {
        "bg": "#e6f4ea",
        "fg": "#137333",
        "border": "#34a853",
        "default_schedule": "1st of the month",
    },
    "Needs": {
        "bg": "#e8f0fe",
        "fg": "#1967d2",
        "border": "#4285f4",
        "default_schedule": "1st of the month",
    },
    "Wants": {
        "bg": "#fef7e0",
        "fg": "#b06000",
        "border": "#fbbc04",
        "default_schedule": "Flexible",
    },
}


def _apply_subtab_row_color() -> None:
    """Style the 5 main tab buttons with distinct fill colors and highlighter accents."""
    st.markdown(
        """
        <style>
          /* CONTENT POSITION BELOW FIXED NAVBAR */
          [data-testid="stMainBlockContainer"],
          [data-testid="stAppViewBlockContainer"] .block-container {
              padding-top: 2.2rem !important;
              padding-bottom: 1.2rem !important;
          }

          /* MAIN FIVE TABS */
          [data-testid="stTabs"]:not(:has([data-testid="stRadio"])) {
              margin-top: -0.9rem !important;
              position: relative !important;
              z-index: 10 !important;
          }

          [data-testid="stTabs"]:not(:has([data-testid="stRadio"])) [data-baseweb="tab-list"] {
              background-color: #eef2ff !important;
              border: 1px solid #c7d2fe !important;
              border-radius: 9px !important;
              padding: 5px !important;
              gap: 7px !important;
          }

          /* COMMON TAB BUTTON + HIGHLIGHTER BASE */
          [data-testid="stTabs"]:not(:has([data-testid="stRadio"])) [data-baseweb="tab"] {
              border-radius: 8px !important;
              padding: 9px 14px !important;
              font-weight: 700 !important;
              opacity: 1 !important;
              color: #ffffff !important;
              border-top: 4px solid transparent !important;
              border-left: 4px solid transparent !important;
              box-shadow: inset 0 0 0 1px rgba(255, 255, 255, 0.25) !important;
              transition: transform 0.15s ease, box-shadow 0.15s ease, filter 0.15s ease !important;
          }

          /* 1. BUDGETING — Indigo fill + bright lavender/violet highlighter */
          [data-testid="stTabs"]:not(:has([data-testid="stRadio"])) [data-baseweb="tab"]:nth-child(1) {
              background-color: #4f46e5 !important;
              border-top-color: #c7d2fe !important;
              border-left-color: #a5b4fc !important;
          }
          [data-testid="stTabs"]:not(:has([data-testid="stRadio"])) [data-baseweb="tab"]:nth-child(1)[aria-selected="true"] {
              background-color: #3730a3 !important;
              border-top-color: #fde047 !important;
              border-left-color: #fde047 !important;
              box-shadow: 0 0 0 2px #c7d2fe, 0 4px 10px rgba(79, 70, 229, 0.45) !important;
          }

          /* 2. FOLLOW UP — Emerald fill + bright mint/lime highlighter */
          [data-testid="stTabs"]:not(:has([data-testid="stRadio"])) [data-baseweb="tab"]:nth-child(2) {
              background-color: #059669 !important;
              border-top-color: #a7f3d0 !important;
              border-left-color: #6ee7b7 !important;
          }
          [data-testid="stTabs"]:not(:has([data-testid="stRadio"])) [data-baseweb="tab"]:nth-child(2)[aria-selected="true"] {
              background-color: #065f46 !important;
              border-top-color: #fde047 !important;
              border-left-color: #fde047 !important;
              box-shadow: 0 0 0 2px #a7f3d0, 0 4px 10px rgba(5, 150, 105, 0.45) !important;
          }

          /* 3. NEEDED / MAINTAIN — Sky Blue fill + bright ice-cyan highlighter */
          [data-testid="stTabs"]:not(:has([data-testid="stRadio"])) [data-baseweb="tab"]:nth-child(3) {
              background-color: #0284c7 !important;
              border-top-color: #bae6fd !important;
              border-left-color: #7dd3fc !important;
          }
          [data-testid="stTabs"]:not(:has([data-testid="stRadio"])) [data-baseweb="tab"]:nth-child(3)[aria-selected="true"] {
              background-color: #075985 !important;
              border-top-color: #fde047 !important;
              border-left-color: #fde047 !important;
              box-shadow: 0 0 0 2px #bae6fd, 0 4px 10px rgba(2, 132, 199, 0.45) !important;
          }

          /* 4. SUBSCRIPTIONS — Amber fill + bright yellow highlighter */
          [data-testid="stTabs"]:not(:has([data-testid="stRadio"])) [data-baseweb="tab"]:nth-child(4) {
              background-color: #d97706 !important;
              border-top-color: #fef08a !important;
              border-left-color: #fde047 !important;
          }
          [data-testid="stTabs"]:not(:has([data-testid="stRadio"])) [data-baseweb="tab"]:nth-child(4)[aria-selected="true"] {
              background-color: #92400e !important;
              border-top-color: #ffffff !important;
              border-left-color: #ffffff !important;
              box-shadow: 0 0 0 2px #fef08a, 0 4px 10px rgba(217, 119, 6, 0.45) !important;
          }

          /* 5. EMIs & WORK — Rose fill + bright pink/peach highlighter */
          [data-testid="stTabs"]:not(:has([data-testid="stRadio"])) [data-baseweb="tab"]:nth-child(5) {
              background-color: #e11d48 !important;
              border-top-color: #fecdd3 !important;
              border-left-color: #fda4af !important;
          }
          [data-testid="stTabs"]:not(:has([data-testid="stRadio"])) [data-baseweb="tab"]:nth-child(5)[aria-selected="true"] {
              background-color: #9f1239 !important;
              border-top-color: #fde047 !important;
              border-left-color: #fde047 !important;
              box-shadow: 0 0 0 2px #fecdd3, 0 4px 10px rgba(225, 29, 72, 0.45) !important;
          }

          /* Tab text */
          [data-testid="stTabs"]:not(:has([data-testid="stRadio"])) [data-baseweb="tab"] *,
          [data-testid="stTabs"]:not(:has([data-testid="stRadio"])) [data-baseweb="tab"] p {
              color: #ffffff !important;
          }

          /* Remove default single-color highlight bar */
          [data-testid="stTabs"]:not(:has([data-testid="stRadio"])) [data-baseweb="tab-highlight"] {
              background-color: transparent !important;
          }

          /* INNER SAVINGS / NEEDS / WANTS TABS */
          [data-testid="stTabs"] [data-testid="stTabs"] {
              margin-top: 0 !important;
          }

          [data-testid="stTabs"] [data-testid="stTabs"] [data-baseweb="tab-list"] {
              background-color: #f8fafc !important;
              border: 1px solid #e2e8f0 !important;
              border-radius: 7px !important;
              padding: 4px !important;
              gap: 5px !important;
          }

          [data-testid="stTabs"] [data-testid="stTabs"] [data-baseweb="tab"] {
              border: none !important;
              box-shadow: none !important;
              padding: 6px 12px !important;
          }

          [data-testid="stTabs"] [data-testid="stTabs"] [data-baseweb="tab"]:nth-child(1) {
              background-color: #e6f4ea !important;
              color: #137333 !important;
          }

          [data-testid="stTabs"] [data-testid="stTabs"] [data-baseweb="tab"]:nth-child(2) {
              background-color: #e8f0fe !important;
              color: #1967d2 !important;
          }

          [data-testid="stTabs"] [data-testid="stTabs"] [data-baseweb="tab"]:nth-child(3) {
              background-color: #fef7e0 !important;
              color: #b06000 !important;
          }

          [data-testid="stTabs"] [data-testid="stTabs"] [data-baseweb="tab"] * {
              color: inherit !important;
          }

          div[data-testid="stExpander"] {
              margin-top: 0.2rem !important;
              margin-bottom: 0.4rem !important;
          }
        </style>
        """,
        unsafe_allow_html=True,
    )


def _ensure_categories_schema(conn: sqlite3.Connection) -> None:
    """Ensure categories table matches expenses.db schema (name TEXT PRIMARY KEY)."""
    conn.execute(
        """
        CREATE TABLE IF NOT EXISTS categories (
            name TEXT PRIMARY KEY
        )
        """
    )

    cols = {
        row[1]
        for row in conn.execute("PRAGMA table_info(categories)").fetchall()
    }

    if "name" not in cols:
        for legacy_col in ("category", "category_name", "title"):
            if legacy_col in cols:
                conn.execute("ALTER TABLE categories ADD COLUMN name TEXT")
                conn.execute(
                    f"UPDATE categories SET name = TRIM({legacy_col}) "
                    "WHERE name IS NULL OR TRIM(name) = ''"
                )
                break

    refreshed_cols = {
        row[1]
        for row in conn.execute("PRAGMA table_info(categories)").fetchall()
    }
    if "name" in refreshed_cols:
        conn.execute("DELETE FROM categories WHERE name IS NULL OR TRIM(name) = ''")
        conn.execute("UPDATE categories SET name = TRIM(name)")
        conn.execute(
            """
            DELETE FROM categories
            WHERE rowid NOT IN (
                SELECT MIN(rowid)
                FROM categories
                GROUP BY name
            )
            """
        )
        conn.execute(
            "CREATE UNIQUE INDEX IF NOT EXISTS idx_categories_name ON categories(name)"
        )


def _get_conn(db_path: str | Path = DEFAULT_DB_PATH) -> sqlite3.Connection:
    path = Path(db_path)
    if path.parent and str(path.parent) not in ("", "."):
        path.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(str(path), check_same_thread=False)
    conn.execute("PRAGMA foreign_keys = ON;")
    conn.execute(
        """
        CREATE TABLE IF NOT EXISTS planning_table_snapshots (
            scope_key TEXT PRIMARY KEY,
            columns_json TEXT NOT NULL,
            rows_json TEXT NOT NULL,
            updated_at TEXT DEFAULT CURRENT_TIMESTAMP
        )
        """
    )
    _ensure_categories_schema(conn)
    conn.commit()
    return conn


def get_shared_categories(db_path: str | Path = DEFAULT_DB_PATH) -> list[str]:
    """Return category names from expenses.db in rowid order."""
    conn = _get_conn(db_path)
    try:
        rows = conn.execute("SELECT name FROM categories ORDER BY rowid").fetchall()
        return [r[0] for r in rows if r and r[0]]
    finally:
        conn.close()


def _sync_categories_to_db(
    conn: sqlite3.Connection,
    t1_df: pd.DataFrame,
    t3_df: pd.DataFrame,
) -> None:
    """Sync planning categories from Table 1 and Table 3 into the shared categories table."""
    names_in_order: list[str] = []
    seen: set[str] = set()

    for item in _extract_t1_items(t1_df):
        cat_clean = item["Category"].strip()
        if cat_clean and cat_clean not in seen:
            seen.add(cat_clean)
            names_in_order.append(cat_clean)

    norm_t3 = _normalize_t3_df(t3_df)
    if not norm_t3.empty:
        for _, row in norm_t3.iterrows():
            cat_clean = str(row.get("Category", "") or "").strip()
            if cat_clean and cat_clean not in seen:
                seen.add(cat_clean)
                names_in_order.append(cat_clean)

    if names_in_order:
        conn.executemany(
            "INSERT OR IGNORE INTO categories (name) VALUES (?)",
            [(name,) for name in names_in_order],
        )


def _save_df_to_sqlite(conn: sqlite3.Connection, scope_key: str, df: pd.DataFrame) -> None:
    safe_df = df.copy()
    for col in safe_df.columns:
        if pd.api.types.is_datetime64_any_dtype(safe_df[col]):
            safe_df[col] = (
                pd.to_datetime(safe_df[col], errors="coerce").dt.strftime("%Y-%m-%d").fillna("")
            )
        else:
            safe_df[col] = safe_df[col].apply(
                lambda v: v.isoformat() if hasattr(v, "isoformat") else ("" if pd.isna(v) else v)
            )

    payload_rows = safe_df.to_dict(orient="records")
    conn.execute(
        """
        INSERT INTO planning_table_snapshots (scope_key, columns_json, rows_json, updated_at)
        VALUES (?, ?, ?, CURRENT_TIMESTAMP)
        ON CONFLICT(scope_key) DO UPDATE SET
            columns_json = excluded.columns_json,
            rows_json = excluded.rows_json,
            updated_at = CURRENT_TIMESTAMP
        """,
        (
            scope_key,
            json.dumps(list(safe_df.columns)),
            json.dumps(payload_rows, default=str),
        ),
    )


def _load_df_from_sqlite(conn: sqlite3.Connection, scope_key: str) -> pd.DataFrame | None:
    cur = conn.execute(
        "SELECT columns_json, rows_json FROM planning_table_snapshots WHERE scope_key = ?",
        (scope_key,),
    )
    row = cur.fetchone()
    if row is None:
        return None

    columns = json.loads(row[0])
    records = json.loads(row[1])
    if not records:
        return pd.DataFrame(columns=columns)
    return pd.DataFrame(records, columns=columns)


def save_all_tables_to_sqlite(
    key_prefix: str,
    tables: dict[str, pd.DataFrame],
    db_path: str | Path = DEFAULT_DB_PATH,
) -> None:
    conn = _get_conn(db_path)
    try:
        with conn:
            for suffix, df in tables.items():
                _save_df_to_sqlite(conn, f"{key_prefix}_{suffix}", df)
            _sync_categories_to_db(
                conn,
                t1_df=tables.get("table1", pd.DataFrame(columns=T1_COLUMNS)),
                t3_df=tables.get("table3", pd.DataFrame(columns=T3_COLUMNS)),
            )
    finally:
        conn.close()


def _render_block_badge(block: str, extra_text: str = "") -> None:
    """Render a colored banner/pill showing only the block name and Total amount."""
    style = BLOCK_STYLES.get(block, BLOCK_STYLES["Savings"])
    clean_extra = extra_text.strip()
    if clean_extra.startswith("(") and clean_extra.endswith(")"):
        clean_extra = ""
    elif "(" in clean_extra:
        clean_extra = clean_extra.split("(", 1)[0].strip()

    suffix = f" — {clean_extra}" if clean_extra else ""
    st.markdown(
        f"<div style='background-color: {style['bg']}; color: {style['fg']}; "
        f"border-left: 6px solid {style['border']}; padding: 8px 14px; "
        f"border-radius: 6px; font-weight: 600; margin: 6px 0;'>"
        f"{block}{suffix}</div>",
        unsafe_allow_html=True,
    )


def _default_t1_df() -> pd.DataFrame:
    """Seed Savings, Needs, and Wants rows with blank slots to fill multiple categories."""
    rows: list[dict] = [
        {
            "Block": "Savings",
            "Category": "PPF",
            "Required": 5000.0,
            "Schedule": "1st of the month",
        },
        {
            "Block": "Savings",
            "Category": "SSY",
            "Required": 4000.0,
            "Schedule": "1st of the month",
        },
    ]

    for block in BLOCK_OPTIONS:
        existing_count = sum(1 for r in rows if r["Block"] == block)
        blanks_needed = max(0, BLANK_ROWS_PER_BLOCK - existing_count)
        default_sched = BLOCK_STYLES[block]["default_schedule"]
        for _ in range(blanks_needed):
            rows.append(
                {
                    "Block": block,
                    "Category": "",
                    "Required": 0.0,
                    "Schedule": default_sched,
                }
            )

    df = pd.DataFrame(rows, columns=T1_COLUMNS)
    df["Required"] = pd.to_numeric(df["Required"], errors="coerce").fillna(0.0).astype(float)
    return df


def _block_slice_df(t1_df: pd.DataFrame, block: str) -> pd.DataFrame:
    """Return rows belonging to a single block with clean types for st.data_editor."""
    default_sched = BLOCK_STYLES[block]["default_schedule"]
    if t1_df is None or t1_df.empty:
        return pd.DataFrame(
            [{"Category": "", "Required": 0.0, "Schedule": default_sched}] * BLANK_ROWS_PER_BLOCK,
            columns=["Category", "Required", "Schedule"],
        )

    sub = t1_df[t1_df["Block"] == block].copy()
    if sub.empty:
        return pd.DataFrame(
            [{"Category": "", "Required": 0.0, "Schedule": default_sched}] * BLANK_ROWS_PER_BLOCK,
            columns=["Category", "Required", "Schedule"],
        )

    return pd.DataFrame(
        {
            "Category": sub["Category"].fillna("").astype(str).tolist(),
            "Required": pd.to_numeric(sub["Required"], errors="coerce")
            .fillna(0.0)
            .astype(float)
            .tolist(),
            "Schedule": sub["Schedule"].fillna(default_sched).astype(str).tolist(),
        }
    )


def _t1_block_summary(block_df: pd.DataFrame) -> tuple[float, str]:
    """Return total Target Amount (Required) and comma-separated categories for a Table 1 block slice."""
    if block_df is None or block_df.empty:
        return 0.0, "None"
    total_amt = float(
        pd.to_numeric(block_df.get("Required", pd.Series(dtype=float)), errors="coerce")
        .fillna(0.0)
        .sum()
    )
    cats = (
        ", ".join(
            [
                c
                for c in block_df.get("Category", pd.Series(dtype=str)).astype(str).tolist()
                if c.strip()
            ]
        )
        or "None"
    )
    return total_amt, cats


def _combine_t1_blocks(block_dfs: dict[str, pd.DataFrame]) -> pd.DataFrame:
    """Combine Savings, Needs, and Wants editor DataFrames into one Table 1 DataFrame."""
    merged_parts: list[pd.DataFrame] = []
    for block in BLOCK_OPTIONS:
        bdf = block_dfs[block].copy()
        default_sched = BLOCK_STYLES[block]["default_schedule"]
        bdf["Category"] = bdf.get("Category", "").fillna("").astype(str)
        bdf["Required"] = (
            pd.to_numeric(bdf.get("Required", 0.0), errors="coerce").fillna(0.0).astype(float)
        )
        bdf["Schedule"] = bdf.get("Schedule", default_sched).fillna(default_sched).astype(str)
        bdf["Block"] = block
        merged_parts.append(bdf[T1_COLUMNS])

    return pd.concat(merged_parts, ignore_index=True)


def _extract_t1_items(t1_df: pd.DataFrame) -> list[dict]:
    """Extract non-empty (Category, Block, Required, Schedule) rows from Table 1."""
    items: list[dict] = []
    if t1_df is None or t1_df.empty:
        return items

    for _, row in t1_df.iterrows():
        cat_name = str(row.get("Category", "") or "").strip()
        if not cat_name:
            continue

        block_val = str(row.get("Block", "Savings") or "Savings").strip()
        if block_val not in BLOCK_OPTIONS:
            block_val = "Savings"

        req_val = float(pd.to_numeric(row.get("Required", 0.0), errors="coerce") or 0.0)
        sched_val = str(row.get("Schedule", "Flexible") or "Flexible").strip() or "Flexible"

        items.append(
            {
                "Category": cat_name,
                "Block": block_val,
                "Required": req_val,
                "Schedule": sched_val,
            }
        )
    return items


def _collect_block_category_options(
    block: str,
    t1_df: pd.DataFrame,
    t3_df: pd.DataFrame,
    extra_values: list[str] | None = None,
    shared_categories: list[str] | None = None,
) -> list[str]:
    """Collect categories for `block` from Table 1, Table 3, DB, and current values for dropdowns."""
    seen: set[str] = set()
    options: list[str] = []

    def _add(val: object) -> None:
        s = str(val or "").strip()
        if s and s not in seen:
            seen.add(s)
            options.append(s)

    for item in _extract_t1_items(t1_df):
        if item["Block"] == block:
            _add(item["Category"])

    norm_t3 = _normalize_t3_df(t3_df)
    if not norm_t3.empty:
        for _, r in norm_t3.iterrows():
            if str(r.get("Block", "Savings") or "Savings").strip() == block:
                _add(r.get("Category"))

    for v in extra_values or []:
        _add(v)

    for sc in shared_categories or []:
        _add(sc)

    return options


def _build_t2_followup_from_t1(
    t1_df: pd.DataFrame, existing_t2: pd.DataFrame | None = None
) -> pd.DataFrame:
    """Build Table 2 (Follow Up) rows for January..December aligned with Table 1 items."""
    existing_map: dict[str, dict] = {}
    if existing_t2 is not None and not existing_t2.empty and "Category" in existing_t2.columns:
        for _, r in existing_t2.iterrows():
            cat_name = str(r.get("Category", "")).strip()
            if cat_name:
                existing_map[cat_name] = dict(r)

    rows = []
    for item in _extract_t1_items(t1_df):
        cat_name = item["Category"]
        prev = existing_map.get(cat_name, {})
        row = {"Category": cat_name}
        for m in MONTHS:
            val = prev.get(m, "✅")
            row[m] = val if val in STATUS_OPTIONS else "✅"
        rows.append(row)

    if not rows:
        return pd.DataFrame(columns=T2_COLUMNS)

    return pd.DataFrame(rows, columns=T2_COLUMNS)


def _normalize_t3_df(df: pd.DataFrame | None) -> pd.DataFrame:
    """Normalize Table 3 columns and types while preserving any custom columns."""
    if df is None or df.empty:
        cols = list(dict.fromkeys(T3_COLUMNS + (list(df.columns) if df is not None else [])))
        return pd.DataFrame(columns=cols)

    out = df.copy()
    for col in T3_COLUMNS:
        if col not in out.columns:
            out[col] = "" if col != "Actual Amount" else 0.0

    ordered_cols = T3_COLUMNS + [c for c in out.columns if c not in T3_COLUMNS]
    out = out[ordered_cols]

    out["Block"] = (
        out["Block"]
        .fillna("Savings")
        .astype(str)
        .apply(lambda v: v if v in BLOCK_OPTIONS else "Savings")
    )
    out["Category"] = out["Category"].fillna("").astype(str)
    out["Actual Amount"] = (
        pd.to_numeric(out["Actual Amount"], errors="coerce").fillna(0.0).astype(float)
    )
    out["Hold With"] = out["Hold With"].fillna("").astype(str)

    for extra_col in ordered_cols[len(T3_COLUMNS) :]:
        out[extra_col] = out[extra_col].fillna("").astype(str)

    return out.reset_index(drop=True)


def _t3_block_slice_df(t3_df: pd.DataFrame, block: str) -> pd.DataFrame:
    """Return rows belonging to a single block for Table 3 editor."""
    norm = _normalize_t3_df(t3_df)
    data_cols = [c for c in norm.columns if c != "Block"]
    if norm.empty:
        return pd.DataFrame(columns=data_cols)
    sub = norm[norm["Block"] == block].copy()
    if sub.empty:
        return pd.DataFrame(columns=data_cols)
    return sub[data_cols].reset_index(drop=True)


def _combine_t3_blocks(block_dfs: dict[str, pd.DataFrame], base_cols: list[str]) -> pd.DataFrame:
    """Combine Savings, Needs, and Wants editor DataFrames into one Table 3 DataFrame."""
    merged_parts: list[pd.DataFrame] = []
    extra_cols = [c for c in base_cols if c not in T3_COLUMNS]
    all_cols = T3_COLUMNS + extra_cols

    for block in BLOCK_OPTIONS:
        bdf = block_dfs[block].copy()
        if bdf is None or bdf.empty:
            continue
        bdf["Category"] = bdf.get("Category", "").fillna("").astype(str)
        bdf["Actual Amount"] = (
            pd.to_numeric(bdf.get("Actual Amount", 0.0), errors="coerce").fillna(0.0).astype(float)
        )
        bdf["Hold With"] = bdf.get("Hold With", "").fillna("").astype(str)
        for ecol in extra_cols:
            bdf[ecol] = bdf.get(ecol, "").fillna("").astype(str)
        bdf["Block"] = block
        merged_parts.append(bdf[all_cols])

    if not merged_parts:
        return _normalize_t3_df(pd.DataFrame(columns=all_cols))
    return _normalize_t3_df(pd.concat(merged_parts, ignore_index=True))


def _t3_block_summary(block_df: pd.DataFrame) -> tuple[float, str]:
    """Return total Actual Amount and comma-separated categories for a Table 3 block slice."""
    if block_df is None or block_df.empty:
        return 0.0, "None"
    total_amt = float(
        pd.to_numeric(block_df.get("Actual Amount", pd.Series(dtype=float)), errors="coerce")
        .fillna(0.0)
        .sum()
    )
    cats = (
        ", ".join(
            [
                c
                for c in block_df.get("Category", pd.Series(dtype=str)).astype(str).tolist()
                if c.strip()
            ]
        )
        or "None"
    )
    return total_amt, cats


def _build_t3_actual_needed_from_t1(
    t1_df: pd.DataFrame, existing_t3: pd.DataFrame | None = None
) -> pd.DataFrame:
    """Link Table 3 rows by block and category with Table 1 while keeping custom rows and edits."""
    existing_by_key: dict[tuple[str, str], dict] = {}
    existing_by_cat: dict[str, dict] = {}
    extra_rows: list[dict] = []
    t1_pairs = {(item["Block"], item["Category"]) for item in _extract_t1_items(t1_df)}

    norm_existing = _normalize_t3_df(existing_t3)
    extra_cols = [c for c in norm_existing.columns if c not in T3_COLUMNS]

    if not norm_existing.empty:
        for _, r in norm_existing.iterrows():
            cat_name = str(r.get("Category", "") or "").strip()
            blk_val = str(r.get("Block", "Savings") or "Savings").strip()
            if blk_val not in BLOCK_OPTIONS:
                blk_val = "Savings"
            amt_val = float(pd.to_numeric(r.get("Actual Amount", 0.0), errors="coerce") or 0.0)
            hold_val = str(r.get("Hold With", "") or "")
            extra_vals = {c: str(r.get(c, "") or "") for c in extra_cols}

            base_row = {
                "Block": blk_val,
                "Category": cat_name,
                "Actual Amount": amt_val,
                "Hold With": hold_val,
                **extra_vals,
            }

            if cat_name:
                existing_by_key[(blk_val, cat_name)] = base_row
                existing_by_cat.setdefault(cat_name, base_row)
                if (blk_val, cat_name) not in t1_pairs:
                    extra_rows.append(base_row)
            elif amt_val != 0.0 or hold_val or any(v for v in extra_vals.values()):
                extra_rows.append(base_row)

    rows: list[dict] = []
    for item in _extract_t1_items(t1_df):
        cat_name = item["Category"]
        block_val = item["Block"]
        req_amt = item["Required"]

        matched = existing_by_key.get((block_val, cat_name)) or existing_by_cat.get(cat_name)
        if matched is not None:
            rows.append(
                {
                    **matched,
                    "Block": block_val,
                    "Category": cat_name,
                }
            )
        else:
            rows.append(
                {
                    "Block": block_val,
                    "Category": cat_name,
                    "Actual Amount": req_amt,
                    "Hold With": cat_name,
                    **{c: "" for c in extra_cols},
                }
            )

    rows.extend(extra_rows)

    if not rows:
        return pd.DataFrame(columns=T3_COLUMNS + extra_cols)

    return _normalize_t3_df(pd.DataFrame(rows, columns=T3_COLUMNS + extra_cols))


def _sync_linked_blocks_between_t1_and_t3(
    t1_df: pd.DataFrame, t3_df: pd.DataFrame
) -> tuple[pd.DataFrame, pd.DataFrame]:
    """Ensure Savings, Needs, and Wants categories stay linked across Budgeting and Needed / Maintain."""
    norm_t3 = _normalize_t3_df(t3_df)
    t1_items = _extract_t1_items(t1_df)
    existing_t1_keys = {(item["Block"], item["Category"]) for item in t1_items}

    appended_t1_rows: list[dict] = []
    if not norm_t3.empty:
        for _, r in norm_t3.iterrows():
            cat_name = str(r.get("Category", "") or "").strip()
            blk_val = str(r.get("Block", "Savings") or "Savings").strip()
            if blk_val not in BLOCK_OPTIONS:
                blk_val = "Savings"
            if cat_name and (blk_val, cat_name) not in existing_t1_keys:
                existing_t1_keys.add((blk_val, cat_name))
                appended_t1_rows.append(
                    {
                        "Block": blk_val,
                        "Category": cat_name,
                        "Required": float(
                            pd.to_numeric(r.get("Actual Amount", 0.0), errors="coerce") or 0.0
                        ),
                        "Schedule": BLOCK_STYLES[blk_val]["default_schedule"],
                    }
                )

    combined_t1 = (
        pd.concat([t1_df, pd.DataFrame(appended_t1_rows, columns=T1_COLUMNS)], ignore_index=True)
        if appended_t1_rows
        else t1_df
    )
    synced_t3 = _build_t3_actual_needed_from_t1(combined_t1, norm_t3)
    return combined_t1, synced_t3


def _render_linked_summary_expander(
    key_prefix: str,
    scope_tag: str,
    t1_df: pd.DataFrame,
    t3_df: pd.DataFrame,
) -> None:
    """Render a compact collapsible summary comparing Budgeting vs Needed / Maintain by block."""
    t1_items = _extract_t1_items(t1_df)
    norm_t3 = _normalize_t3_df(t3_df)

    with st.expander(f"Linked Savings / Needs / Wants Summary ({scope_tag})", expanded=False):
        summary_rows: list[dict] = []
        for block in BLOCK_OPTIONS:
            b_t1 = [i for i in t1_items if i["Block"] == block]
            b_t3 = norm_t3[norm_t3["Block"] == block] if not norm_t3.empty else pd.DataFrame()
            target_sum = sum(i["Required"] for i in b_t1)
            actual_sum = (
                float(pd.to_numeric(b_t3["Actual Amount"], errors="coerce").fillna(0.0).sum())
                if not b_t3.empty
                else 0.0
            )
            cats = ", ".join(
                dict.fromkeys(
                    [i["Category"] for i in b_t1]
                    + (
                        [
                            str(c).strip()
                            for c in b_t3.get("Category", pd.Series(dtype=str)).tolist()
                            if str(c).strip()
                        ]
                        if not b_t3.empty
                        else []
                    )
                )
            ) or "None"
            summary_rows.append(
                {
                    "Block": block,
                    "Categories": cats,
                    "Budget Target": round(target_sum, 2),
                    "Actual / Needed": round(actual_sum, 2),
                    "Variance": round(target_sum - actual_sum, 2),
                }
            )
        st.dataframe(
            pd.DataFrame(summary_rows),
            width="stretch",
            hide_index=True,
            key=f"{key_prefix}_linked_summary_{scope_tag.lower().replace(' ', '_')}",
        )


def _normalize_t4_df(df: pd.DataFrame) -> pd.DataFrame:
    out = df.copy()
    if out.empty:
        return out
    if "Prepaid Subscription" in out.columns:
        out["Prepaid Subscription"] = out["Prepaid Subscription"].fillna("").astype(str)
    out["Recharge Amount"] = (
        pd.to_numeric(out["Recharge Amount"], errors="coerce").fillna(0.0).astype(float)
    )
    out["Validity Days"] = (
        pd.to_numeric(out["Validity Days"], errors="coerce").fillna(0).astype(int)
    )
    out["Recharge date"] = pd.to_datetime(out["Recharge date"], errors="coerce").dt.date
    out["Next Recharge date"] = pd.to_datetime(out["Next Recharge date"], errors="coerce").dt.date
    out["Yearly Cost"] = (
        pd.to_numeric(out["Yearly Cost"], errors="coerce").fillna(0.0).astype(float)
    )
    for plan_col in ("Plan1", "Plan2"):
        if plan_col in out.columns:
            out[plan_col] = out[plan_col].fillna("").astype(str)
    return out.reset_index(drop=True)


def _recompute_table4_dates_and_yearly(df: pd.DataFrame) -> pd.DataFrame:
    """Compute Next Recharge date and Yearly Cost when Recharge date, Validity Days, or Amount changes."""
    out = _normalize_t4_df(df)
    if out.empty:
        return out

    for idx, row in out.iterrows():
        r_date = row["Recharge date"]
        v_days = int(row["Validity Days"])
        amt = float(row["Recharge Amount"])
        if pd.notna(r_date) and v_days > 0:
            out.loc[idx, "Next Recharge date"] = r_date + timedelta(days=v_days)
            out.loc[idx, "Yearly Cost"] = round(amt * (365.0 / v_days), 2)

    return out.reset_index(drop=True)


def _normalize_t5_df(df: pd.DataFrame) -> pd.DataFrame:
    out = df.copy()
    if out.empty:
        return out
    if "EMIs/Development Work" in out.columns:
        out["EMIs/Development Work"] = out["EMIs/Development Work"].fillna("").astype(str)
    if "Total Cost" in out.columns:
        out["Total Cost"] = pd.to_numeric(out["Total Cost"], errors="coerce").fillna(0.0).astype(float)
    if "Name / Shop" in out.columns:
        out["Name / Shop"] = out["Name / Shop"].fillna("").astype(str)
    if "paid / Given" in out.columns:
        out["paid / Given"] = pd.to_numeric(out["paid / Given"], errors="coerce").fillna(0.0).astype(float)
    if "Paid Date (installment)" in out.columns:
        out["Paid Date (installment)"] = pd.to_datetime(
            out["Paid Date (installment)"], errors="coerce"
        ).dt.date
    return out.reset_index(drop=True)


def init_template_state(
    key_prefix: str = "template",
    db_path: str | Path = DEFAULT_DB_PATH,
) -> None:
    """Initialize all five planning tables in session state, loading from SQLite if present."""
    t1_key = f"{key_prefix}_table1_df"
    t2_key = f"{key_prefix}_table2_df"
    t3_key = f"{key_prefix}_table3_df"
    t4_key = f"{key_prefix}_table4_df"
    t5_key = f"{key_prefix}_table5_df"

    today = pd.to_datetime("today").date()
    conn = _get_conn(db_path)

    try:
        if t1_key not in st.session_state:
            db_t1 = _load_df_from_sqlite(conn, f"{key_prefix}_table1")
            if db_t1 is not None:
                db_t1["Required"] = (
                    pd.to_numeric(db_t1.get("Required", 0.0), errors="coerce").fillna(0.0).astype(float)
                )
                st.session_state[t1_key] = db_t1[T1_COLUMNS]
            else:
                st.session_state[t1_key] = _default_t1_df()

        if t3_key not in st.session_state:
            db_t3 = _load_df_from_sqlite(conn, f"{key_prefix}_table3")
            if db_t3 is not None:
                st.session_state[t3_key] = _build_t3_actual_needed_from_t1(
                    st.session_state[t1_key], db_t3
                )
            else:
                t3_init = _build_t3_actual_needed_from_t1(st.session_state[t1_key])
                if not t3_init.empty and "SSY" in t3_init["Category"].values:
                    t3_init.loc[t3_init["Category"] == "SSY", "Actual Amount"] = 5100.0
                st.session_state[t3_key] = t3_init
        else:
            st.session_state[t3_key] = _build_t3_actual_needed_from_t1(
                st.session_state[t1_key], st.session_state[t3_key]
            )

        if t2_key not in st.session_state:
            db_t2 = _load_df_from_sqlite(conn, f"{key_prefix}_table2")
            if db_t2 is not None:
                st.session_state[t2_key] = _build_t2_followup_from_t1(st.session_state[t1_key], db_t2)
            else:
                st.session_state[t2_key] = _build_t2_followup_from_t1(st.session_state[t1_key])
        else:
            existing_t2 = st.session_state[t2_key]
            if not existing_t2.empty and "Block" in existing_t2.columns:
                st.session_state[t2_key] = existing_t2.drop(columns=["Block"])

        if t4_key not in st.session_state:
            db_t4 = _load_df_from_sqlite(conn, f"{key_prefix}_table4")
            if db_t4 is not None and not db_t4.empty:
                st.session_state[t4_key] = _normalize_t4_df(db_t4)
            else:
                validity = 28
                amount = 299.0
                next_date = today + timedelta(days=validity)
                yearly_est = round(amount * (365.0 / validity), 2)
                st.session_state[t4_key] = pd.DataFrame(
                    [
                        {
                            "Prepaid Subscription": "Mobile / Fiber Plan",
                            "Recharge Amount": amount,
                            "Recharge date": today,
                            "Validity Days": validity,
                            "Next Recharge date": next_date,
                            "Yearly Cost": yearly_est,
                            "Plan1": "Unlimited Calls + 2GB/day",
                            "Plan2": "Annual Saver Pack",
                        }
                    ]
                )

        if t5_key not in st.session_state:
            db_t5 = _load_df_from_sqlite(conn, f"{key_prefix}_table5")
            if db_t5 is not None and not db_t5.empty:
                st.session_state[t5_key] = _normalize_t5_df(db_t5)
            else:
                st.session_state[t5_key] = pd.DataFrame(
                    [
                        {
                            "EMIs/Development Work": "Laptop / Project Milestone",
                            "Total Cost": 60000.0,
                            "Name / Shop": "Tech Store / Vendor",
                            "paid / Given": 10000.0,
                            "Paid Date (installment)": today,
                        }
                    ]
                )

        with conn:
            _sync_categories_to_db(conn, st.session_state[t1_key], st.session_state[t3_key])
    finally:
        conn.close()


def render_template_tab(
    key_prefix: str = "template",
    db_path: str | Path = DEFAULT_DB_PATH,
) -> None:
    """Render all five planning tables right below the navbar with the 5 tabs up top."""
    init_template_state(key_prefix=key_prefix, db_path=db_path)
    _apply_subtab_row_color()

    t1_key = f"{key_prefix}_table1_df"
    t2_key = f"{key_prefix}_table2_df"
    t3_key = f"{key_prefix}_table3_df"
    t4_key = f"{key_prefix}_table4_df"
    t5_key = f"{key_prefix}_table5_df"

    shared_cats = get_shared_categories(db_path)

    tab_t1, tab_t2, tab_t3, tab_t4, tab_t5 = st.tabs(
        [
            "Budgeting",
            "Follow Up",
            "Needed / Maintain",
            "Subscriptions",
            "EMIs & Work",
        ]
    )

    # --- Table 1: Monthly Budgeting ---
    with tab_t1:
        st.subheader("Table 1: Monthly Budgeting")
        st.caption(
            "Target Amount sets your planned savings goal or maximum spending cap for each category. "
            "Categories added in one table automatically appear in the other table's dropdown."
        )

        edited_blocks: dict[str, pd.DataFrame] = {}
        block_tabs = st.tabs(BLOCK_OPTIONS)

        for block_tab, block in zip(block_tabs, BLOCK_OPTIONS):
            with block_tab:
                orig_block_df = _block_slice_df(st.session_state[t1_key], block)
                pre_total_blk, pre_cats = _t1_block_summary(orig_block_df)
                badge_slot = st.empty()
                with badge_slot.container():
                    _render_block_badge(block, f"Total: {pre_total_blk:,.2f} ({pre_cats})")

                cat_opts_t1 = _collect_block_category_options(
                    block=block,
                    t1_df=st.session_state[t1_key],
                    t3_df=st.session_state[t3_key],
                    extra_values=orig_block_df["Category"].tolist(),
                    shared_categories=shared_cats,
                )

                t1_editor_key = f"{key_prefix}_editor_t1_{block.lower()}"
                edited_block_df = st.data_editor(
                    orig_block_df,
                    num_rows="dynamic",
                    width="stretch",
                    hide_index=True,
                    key=t1_editor_key,
                    column_config={
                        "Category": st.column_config.SelectboxColumn(
                            "Category",
                            options=cat_opts_t1,
                            width="medium",
                        ),
                        "Required": st.column_config.NumberColumn(
                            "Target Amount",
                            min_value=0.0,
                            step=100.0,
                            format="%.2f",
                            required=True,
                            width="small",
                        ),
                        "Schedule": st.column_config.SelectboxColumn(
                            "Schedule",
                            options=TIME_PREFERENCE_OPTIONS,
                            required=True,
                            width="medium",
                        ),
                    },
                )
                edited_blocks[block] = edited_block_df

                post_total_blk, post_cats = _t1_block_summary(edited_block_df)
                with badge_slot.container():
                    _render_block_badge(block, f"Total: {post_total_blk:,.2f} ({post_cats})")

        t1_combined = _combine_t1_blocks(edited_blocks)
        t1_synced, t3_synced = _sync_linked_blocks_between_t1_and_t3(
            t1_combined, st.session_state[t3_key]
        )
        st.session_state[t1_key] = t1_synced
        st.session_state[t3_key] = t3_synced

        _render_linked_summary_expander(
            key_prefix=key_prefix,
            scope_tag="Budgeting",
            t1_df=st.session_state[t1_key],
            t3_df=st.session_state[t3_key],
        )

    # --- Table 2: Follow Up ---
    with tab_t2:
        st.subheader("Table 2: Follow Up (January to December)")
        st.caption("Track monthly fulfillment with ✅ (check), ⏸️ (pause), or ❌ (cross).")
        t2_aligned_input = _build_t2_followup_from_t1(
            st.session_state[t1_key], st.session_state[t2_key]
        )
        t2_col_config = {
            "Category": st.column_config.TextColumn("Category", disabled=True, width=130),
        }
        for month in MONTHS:
            t2_col_config[month] = st.column_config.SelectboxColumn(
                MONTH_SHORT_LABELS[month],
                options=STATUS_OPTIONS,
                required=True,
                width=58,
            )

        t2_editor_key = f"{key_prefix}_editor_t2"
        t2_edited = st.data_editor(
            t2_aligned_input,
            num_rows="fixed",
            width="stretch",
            hide_index=True,
            key=t2_editor_key,
            column_config=t2_col_config,
        )
        t2_synced = _build_t2_followup_from_t1(st.session_state[t1_key], t2_edited)
        st.session_state[t2_key] = t2_synced

    # --- Table 3: Actually Needed / Maintain ---
    with tab_t3:
        st.subheader("Table 3: Actually Needed / Maintain")
        st.caption(
            "Categories from Budgeting appear automatically in the Category dropdown for each block; "
            "select or add categories, adjust Actual Amount or Hold With, and changes sync to SQLite."
        )

        base_t3 = _build_t3_actual_needed_from_t1(st.session_state[t1_key], st.session_state[t3_key])
        extra_cols = [c for c in base_t3.columns if c not in T3_COLUMNS]

        edited_t3_blocks: dict[str, pd.DataFrame] = {}
        t3_block_tabs = st.tabs(BLOCK_OPTIONS)

        for block_tab, block in zip(t3_block_tabs, BLOCK_OPTIONS):
            with block_tab:
                orig_t3_blk = _t3_block_slice_df(base_t3, block)
                pre_amt_t3, pre_cats_t3 = _t3_block_summary(orig_t3_blk)
                t3_badge = st.empty()
                with t3_badge.container():
                    _render_block_badge(block, f"Actual Total: {pre_amt_t3:,.2f} ({pre_cats_t3})")

                cat_opts_t3 = _collect_block_category_options(
                    block=block,
                    t1_df=st.session_state[t1_key],
                    t3_df=base_t3,
                    extra_values=(
                        orig_t3_blk["Category"].tolist()
                        if not orig_t3_blk.empty and "Category" in orig_t3_blk.columns
                        else []
                    ),
                    shared_categories=shared_cats,
                )

                t3_col_config = {
                    "Category": st.column_config.SelectboxColumn(
                        "Category",
                        options=cat_opts_t3,
                        width="medium",
                    ),
                    "Actual Amount": st.column_config.NumberColumn(
                        "Actual Amount",
                        min_value=0.0,
                        step=100.0,
                        format="%.2f",
                        required=True,
                        width="small",
                    ),
                    "Hold With": st.column_config.TextColumn("Hold With", width="medium"),
                }
                for ecol in extra_cols:
                    t3_col_config[ecol] = st.column_config.TextColumn(ecol, width="medium")

                t3_editor_key = f"{key_prefix}_editor_t3_{block.lower()}"
                edited_t3_blk = st.data_editor(
                    orig_t3_blk,
                    num_rows="dynamic",
                    width="stretch",
                    hide_index=True,
                    key=t3_editor_key,
                    column_config=t3_col_config,
                )
                edited_t3_blocks[block] = edited_t3_blk

                post_amt_t3, post_cats_t3 = _t3_block_summary(edited_t3_blk)
                with t3_badge.container():
                    _render_block_badge(block, f"Actual Total: {post_amt_t3:,.2f} ({post_cats_t3})")

        t3_combined = _combine_t3_blocks(edited_t3_blocks, list(base_t3.columns))
        t1_from_t3, t3_from_t3 = _sync_linked_blocks_between_t1_and_t3(
            st.session_state[t1_key], t3_combined
        )
        st.session_state[t1_key] = t1_from_t3
        st.session_state[t3_key] = t3_from_t3

        _render_linked_summary_expander(
            key_prefix=key_prefix,
            scope_tag="Needed / Maintain",
            t1_df=st.session_state[t1_key],
            t3_df=st.session_state[t3_key],
        )

    # --- Table 4: Subscriptions ---
    with tab_t4:
        st.subheader("Table 4: Prepaid Subscriptions & Recharges")
        st.caption(
            "Next Recharge date and Yearly Cost recalculate automatically from Recharge date, "
            "Validity Days, and Recharge Amount."
        )

        t4_current = _normalize_t4_df(st.session_state[t4_key])
        t4_editor_key = f"{key_prefix}_editor_t4"
        t4_edited = st.data_editor(
            t4_current,
            num_rows="dynamic",
            width="stretch",
            hide_index=True,
            key=t4_editor_key,
            column_config={
                "Prepaid Subscription": st.column_config.TextColumn(
                    "Prepaid Subscription", width="medium"
                ),
                "Recharge Amount": st.column_config.NumberColumn(
                    "Recharge Amount",
                    min_value=0.0,
                    step=10.0,
                    format="%.2f",
                    width="small",
                ),
                "Recharge date": st.column_config.DateColumn("Recharge date", width="small"),
                "Validity Days": st.column_config.NumberColumn(
                    "Validity Days",
                    min_value=0,
                    step=1,
                    format="%d",
                    width="small",
                ),
                "Next Recharge date": st.column_config.DateColumn(
                    "Next Recharge date", disabled=True, width="small"
                ),
                "Yearly Cost": st.column_config.NumberColumn(
                    "Yearly Cost", disabled=True, format="%.2f", width="small"
                ),
                "Plan1": st.column_config.TextColumn("Plan1", width="medium"),
                "Plan2": st.column_config.TextColumn("Plan2", width="medium"),
            },
        )
        t4_recomputed = _recompute_table4_dates_and_yearly(t4_edited)
        st.session_state[t4_key] = t4_recomputed

    # --- Table 5: EMIs & Work ---
    with tab_t5:
        st.subheader("Table 5: EMIs & Development Work")
        st.caption("Track total cost, vendor/shop, installment payments, and payment dates.")

        t5_current = _normalize_t5_df(st.session_state[t5_key])
        t5_editor_key = f"{key_prefix}_editor_t5"
        t5_edited = st.data_editor(
            t5_current,
            num_rows="dynamic",
            width="stretch",
            hide_index=True,
            key=t5_editor_key,
            column_config={
                "EMIs/Development Work": st.column_config.TextColumn(
                    "EMIs/Development Work", width="medium"
                ),
                "Total Cost": st.column_config.NumberColumn(
                    "Total Cost",
                    min_value=0.0,
                    step=500.0,
                    format="%.2f",
                    width="small",
                ),
                "Name / Shop": st.column_config.TextColumn("Name / Shop", width="medium"),
                "paid / Given": st.column_config.NumberColumn(
                    "paid / Given",
                    min_value=0.0,
                    step=500.0,
                    format="%.2f",
                    width="small",
                ),
                "Paid Date (installment)": st.column_config.DateColumn(
                    "Paid Date (installment)", width="small"
                ),
            },
        )
        st.session_state[t5_key] = _normalize_t5_df(t5_edited)

    # Persist all 5 tables and sync categories to SQLite
    save_all_tables_to_sqlite(
        key_prefix=key_prefix,
        tables={
            "table1": st.session_state[t1_key],
            "table2": st.session_state[t2_key],
            "table3": st.session_state[t3_key],
            "table4": st.session_state[t4_key],
            "table5": st.session_state[t5_key],
        },
        db_path=db_path,
    )