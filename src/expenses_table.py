# -*- coding: utf-8 -*-
from __future__ import annotations

import datetime as dt
import json
import sqlite3
from pathlib import Path

import pandas as pd
import streamlit as st
import streamlit.components.v1 as components


UNCATEGORIZED_LABEL = "Uncategorized"
ALL_CATEGORIES_LABEL = "All Categories"
ALL_ROWS_LABEL = "All Rows"
ALL_DATES_LABEL = "All Dates"
DATE_RANGE_LABEL = "Date Range"
DEFAULT_RECENT_ROWS = 1000
ROW_WINDOW_OPTIONS = [500, 1000, 5000, ALL_ROWS_LABEL]

DEFAULT_PRIMARY_CATEGORIES = [
    "Food and Grocery",
    "Education",
    "Bills",
    "Parents",
    "Rent",
    "Travel",
    "Health Care",
    "Spouse",
    "Savings and Investments",
    "Shopping",
    "Gifts",
    "Tourism",
]

DISPLAY_COLUMNS = ["Date", "Primary Category", "Description", "Amount"]


def get_connection(db_path: str | Path = None) -> sqlite3.Connection:
    """Create a SQLite connection with foreign keys enabled."""
    conn = sqlite3.connect(db_path, check_same_thread=False)
    conn.execute("PRAGMA foreign_keys = ON;")
    return conn


def _table_exists(conn: sqlite3.Connection, table_name: str) -> bool:
    row = conn.execute(
        "SELECT 1 FROM sqlite_master WHERE type = 'table' AND name = ?",
        (table_name,),
    ).fetchone()
    return row is not None


def _column_exists(conn: sqlite3.Connection, table_name: str, col_name: str) -> bool:
    cols = [r[1] for r in conn.execute(f"PRAGMA table_info({table_name})").fetchall()]
    return col_name in cols


def _resolved_category_expr(conn: sqlite3.Connection, table_alias: str = "") -> str:
    """Build a SQLite expression that safely resolves the category column for the current schema."""
    prefix = f"{table_alias}." if table_alias else ""
    has_legacy_cat = _column_exists(conn, "expenses", "category")
    has_primary_cat = _column_exists(conn, "expenses", "primary_category")

    if has_primary_cat and has_legacy_cat:
        return (
            f"CASE WHEN {prefix}primary_category IS NOT NULL AND {prefix}primary_category != '' "
            f"THEN {prefix}primary_category ELSE COALESCE({prefix}category, '') END"
        )
    if has_primary_cat:
        return f"COALESCE({prefix}primary_category, '')"
    if has_legacy_cat:
        return f"COALESCE({prefix}category, '')"
    return "''"


def init_db(db_path) -> None:
    """Create primary_categories and expenses tables and seed defaults if empty."""
    with get_connection(db_path=db_path) as conn:
        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS primary_categories (
                name TEXT PRIMARY KEY
            )
            """
        )
        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS expenses (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                date TEXT NOT NULL,
                primary_category TEXT NOT NULL,
                description TEXT NOT NULL DEFAULT '',
                amount REAL NOT NULL DEFAULT 0.0
            )
            """
        )

        has_legacy_cat = _column_exists(conn, "expenses", "category")
        has_primary_cat = _column_exists(conn, "expenses", "primary_category")

        if not has_primary_cat:
            conn.execute(
                "ALTER TABLE expenses ADD COLUMN primary_category TEXT NOT NULL DEFAULT ''"
            )
            has_primary_cat = True

        if has_legacy_cat and has_primary_cat:
            conn.execute(
                """
                UPDATE expenses
                SET primary_category = category
                WHERE (primary_category IS NULL OR primary_category = '')
                  AND category IS NOT NULL
                """
            )
            conn.execute(
                """
                UPDATE expenses
                SET category = primary_category
                WHERE primary_category IS NOT NULL
                """
            )

        pcat_count = conn.execute("SELECT COUNT(*) FROM primary_categories").fetchone()[0]
        if pcat_count == 0:
            if _table_exists(conn, "categories"):
                legacy_cats = conn.execute("SELECT name FROM categories ORDER BY rowid").fetchall()
                if legacy_cats:
                    conn.executemany(
                        "INSERT OR IGNORE INTO primary_categories (name) VALUES (?)",
                        [(r[0],) for r in legacy_cats if r and r[0]],
                    )
                    pcat_count = len(legacy_cats)
            if pcat_count == 0:
                conn.executemany(
                    "INSERT OR IGNORE INTO primary_categories (name) VALUES (?)",
                    [(c,) for c in DEFAULT_PRIMARY_CATEGORIES],
                )

        exp_count = conn.execute("SELECT COUNT(*) FROM expenses").fetchone()[0]
        if exp_count == 0:
            default_cat = "Food and Grocery"
            has_default = conn.execute(
                "SELECT 1 FROM primary_categories WHERE name = ?", (default_cat,)
            ).fetchone()
            first_cat = (
                default_cat
                if has_default
                else conn.execute(
                    "SELECT name FROM primary_categories ORDER BY rowid LIMIT 1"
                ).fetchone()[0]
            )
            if has_legacy_cat:
                conn.execute(
                    """
                    INSERT INTO expenses (date, primary_category, category, description, amount)
                    VALUES (?, ?, ?, ?, ?)
                    """,
                    (
                        str(pd.to_datetime("today").date()),
                        first_cat,
                        first_cat,
                        "Weekly groceries",
                        1250.0,
                    ),
                )
            else:
                conn.execute(
                    """
                    INSERT INTO expenses (date, primary_category, description, amount)
                    VALUES (?, ?, ?, ?)
                    """,
                    (str(pd.to_datetime("today").date()), first_cat, "Weekly groceries", 1250.0),
                )


def load_primary_categories(db_path) -> list[str]:
    """Read primary category names from SQLite."""
    with get_connection(db_path=db_path) as conn:
        rows = conn.execute("SELECT name FROM primary_categories ORDER BY rowid").fetchall()
    return [r[0] for r in rows]


def add_primary_category_db(name: str, db_path: str | Path) -> None:
    """Insert a new primary category into SQLite."""
    with get_connection(db_path=db_path) as conn:
        conn.execute("INSERT OR IGNORE INTO primary_categories (name) VALUES (?)", (name,))


def drop_primary_category_db(category_to_drop: str, db_path: str | Path) -> None:
    """Delete a primary category and reassign affected rows to a fallback primary category."""
    with get_connection(db_path=db_path) as conn:
        conn.execute("DELETE FROM primary_categories WHERE name = ?", (category_to_drop,))
        fallback_row = conn.execute(
            "SELECT name FROM primary_categories ORDER BY rowid LIMIT 1"
        ).fetchone()
        fallback = fallback_row[0] if fallback_row else ""
        if _column_exists(conn, "expenses", "category"):
            conn.execute(
                """
                UPDATE expenses
                SET primary_category = ?, category = ?
                WHERE primary_category = ?
                """,
                (fallback, fallback, category_to_drop),
            )
        else:
            conn.execute(
                "UPDATE expenses SET primary_category = ? WHERE primary_category = ?",
                (fallback, category_to_drop),
            )


def get_date_bounds(db_path: str | Path = None) -> tuple[dt.date, dt.date]:
    """Return min and max valid dates in expenses, defaulting to today if empty."""
    today = dt.date.today()
    with get_connection(db_path=db_path) as conn:
        row = conn.execute(
            """
            SELECT MIN(date), MAX(date)
            FROM expenses
            WHERE date IS NOT NULL AND TRIM(date) != ''
            """
        ).fetchone()

    if not row or not row[0] or not row[1]:
        return today, today

    min_d = pd.to_datetime(row[0], errors="coerce")
    max_d = pd.to_datetime(row[1], errors="coerce")
    start_bound = min_d.date() if pd.notna(min_d) else today
    end_bound = max_d.date() if pd.notna(max_d) else today
    if start_bound > end_bound:
        start_bound, end_bound = end_bound, start_bound
    return start_bound, end_bound


def load_expenses_df(
    db_path,
    selected_category: str = ALL_CATEGORIES_LABEL,
    row_limit: int | None = DEFAULT_RECENT_ROWS,
    start_date: dt.date | None = None,
    end_date: dt.date | None = None,
) -> tuple[pd.DataFrame, int]:
    """Read expenses from SQLite with optional category filter, date range, and recent-row slice."""
    where_clauses: list[str] = []
    params: list[object] = []

    with get_connection(db_path=db_path) as conn:
        cat_expr = _resolved_category_expr(conn)

        if selected_category == UNCATEGORIZED_LABEL:
            where_clauses.append(f"TRIM({cat_expr}) = ''")
        elif selected_category and selected_category != ALL_CATEGORIES_LABEL:
            where_clauses.append(f"{cat_expr} = ?")
            params.append(selected_category)

        if start_date is not None:
            where_clauses.append("date >= ?")
            params.append(str(start_date))

        if end_date is not None:
            where_clauses.append("date <= ?")
            params.append(str(end_date))

        where_sql = f"WHERE {' AND '.join(where_clauses)}" if where_clauses else ""

        total_matching = int(
            conn.execute(
                f"SELECT COUNT(*) FROM expenses {where_sql}",
                params,
            ).fetchone()[0]
        )

        if row_limit is not None and row_limit > 0:
            query = f"""
                SELECT
                    id,
                    date AS Date,
                    primary_cat_resolved AS "Primary Category",
                    description AS Description,
                    amount AS Amount
                FROM (
                    SELECT
                        id,
                        date,
                        {cat_expr} AS primary_cat_resolved,
                        description,
                        amount
                    FROM expenses
                    {where_sql}
                    ORDER BY id DESC
                    LIMIT ?
                ) sub
                ORDER BY id ASC
            """
            df = pd.read_sql_query(query, conn, params=[*params, int(row_limit)])
        else:
            query = f"""
                SELECT
                    id,
                    date AS Date,
                    {cat_expr} AS "Primary Category",
                    description AS Description,
                    amount AS Amount
                FROM expenses
                {where_sql}
                ORDER BY id ASC
            """
            df = pd.read_sql_query(query, conn, params=params)

    if df.empty:
        return (
            pd.DataFrame(
                columns=["id", "Date", "Primary Category", "Description", "Amount"]
            ),
            total_matching,
        )

    df["id"] = df["id"].astype("int64")
    df["Date"] = pd.to_datetime(df["Date"], errors="coerce").dt.date
    df["Primary Category"] = df["Primary Category"].fillna("").astype(str)
    df["Description"] = df["Description"].fillna("").astype(str)
    df["Amount"] = pd.to_numeric(df["Amount"], errors="coerce").fillna(0.0).astype(float)
    return df, total_matching


def _normalize_display_df(df: pd.DataFrame) -> pd.DataFrame:
    """Return a clean copy of `DISPLAY_COLUMNS` with consistent types for comparison."""
    out = df.reindex(columns=DISPLAY_COLUMNS).copy()
    if out.empty:
        return _make_empty_display_df()
    out["Date"] = pd.to_datetime(out["Date"], errors="coerce").dt.date
    out["Primary Category"] = out["Primary Category"].fillna("").astype(str)
    out["Description"] = out["Description"].fillna("").astype(str)
    out["Amount"] = pd.to_numeric(out["Amount"], errors="coerce").fillna(0.0).astype(float)
    return out.reset_index(drop=True)


def _row_tuple(row: pd.Series) -> tuple[str, str, str, float]:
    raw_date = row["Date"]
    date_str = "" if pd.isna(raw_date) else str(raw_date)
    cat_val = "" if pd.isna(row["Primary Category"]) else str(row["Primary Category"])
    desc_val = "" if pd.isna(row["Description"]) else str(row["Description"])
    amt_val = 0.0 if pd.isna(row["Amount"]) else float(row["Amount"])
    return (date_str, cat_val, desc_val, amt_val)


def save_expenses_delta(
    original_df: pd.DataFrame,
    original_ids: list[int | None],
    edited_df: pd.DataFrame,
    edited_ids: list[int | None],
    db_path: str | Path = None,
) -> dict[str, int]:
    """Write ONLY changed, added, or deleted rows to SQLite."""
    orig_norm = _normalize_display_df(original_df)
    edit_norm = _normalize_display_df(edited_df)

    orig_map: dict[int, tuple[str, str, str, float]] = {}
    for idx, raw_id in enumerate(original_ids):
        if raw_id is not None and idx < len(orig_norm):
            orig_map[int(raw_id)] = _row_tuple(orig_norm.iloc[idx])

    inserted_count = 0
    updated_count = 0
    deleted_count = 0
    kept_existing_ids: set[int] = set()

    with get_connection(db_path=db_path) as conn:
        has_legacy_cat = _column_exists(conn, "expenses", "category")
        existing_db_ids = {
            int(r[0]) for r in conn.execute("SELECT id FROM expenses").fetchall()
        }

        for idx, (_, row) in enumerate(edit_norm.iterrows()):
            raw_id = edited_ids[idx] if idx < len(edited_ids) else None
            row_id = int(raw_id) if raw_id is not None and pd.notna(raw_id) else None
            date_str, cat_val, desc_val, amt_val = _row_tuple(row)

            if row_id is not None and row_id in existing_db_ids:
                kept_existing_ids.add(row_id)
                prev_tuple = orig_map.get(row_id)
                curr_tuple = (date_str, cat_val, desc_val, amt_val)
                if prev_tuple != curr_tuple:
                    if has_legacy_cat:
                        conn.execute(
                            """
                            UPDATE expenses
                            SET date = ?, primary_category = ?, category = ?, description = ?, amount = ?
                            WHERE id = ?
                            """,
                            (date_str, cat_val, cat_val, desc_val, amt_val, row_id),
                        )
                    else:
                        conn.execute(
                            """
                            UPDATE expenses
                            SET date = ?, primary_category = ?, description = ?, amount = ?
                            WHERE id = ?
                            """,
                            (date_str, cat_val, desc_val, amt_val, row_id),
                        )
                    updated_count += 1
            else:
                if has_legacy_cat:
                    conn.execute(
                        """
                        INSERT INTO expenses (date, primary_category, category, description, amount)
                        VALUES (?, ?, ?, ?, ?)
                        """,
                        (date_str, cat_val, cat_val, desc_val, amt_val),
                    )
                else:
                    conn.execute(
                        """
                        INSERT INTO expenses (date, primary_category, description, amount)
                        VALUES (?, ?, ?, ?)
                        """,
                        (date_str, cat_val, desc_val, amt_val),
                    )
                inserted_count += 1

        loaded_existing_ids = {
            int(x) for x in original_ids if x is not None and int(x) in existing_db_ids
        }
        ids_to_delete = loaded_existing_ids - kept_existing_ids
        if ids_to_delete:
            placeholders = ",".join("?" for _ in ids_to_delete)
            conn.execute(
                f"DELETE FROM expenses WHERE id IN ({placeholders})",
                tuple(ids_to_delete),
            )
            deleted_count = len(ids_to_delete)

    return {
        "inserted": inserted_count,
        "updated": updated_count,
        "deleted": deleted_count,
    }


def render_primary_category_sidebar(
    primary_categories: list[str],
    key_prefix: str = "table",
    db_path: str | Path = None,
) -> None:
    """Render sidebar controls to add or drop primary category options in SQLite."""
    with st.sidebar:
        st.header("Manage Primary Categories")

        with st.form(f"{key_prefix}_add_primary_category_form", clear_on_submit=True):
            new_cat = st.text_input(
                "New primary category name",
                placeholder="e.g., Subscriptions, Pet Care, Fitness",
                key=f"{key_prefix}_new_primary_category_input",
            )
            st.caption("Examples: Subscriptions, Pet Care, Fitness")
            if st.form_submit_button(
                "Add Primary Category", key=f"{key_prefix}_add_primary_category_btn"
            ):
                cleaned = new_cat.strip()
                if not cleaned:
                    st.warning("Enter a primary category name first.")
                elif cleaned in primary_categories:
                    st.info("That primary category already exists.")
                else:
                    add_primary_category_db(cleaned, db_path)
                    st.success(f"Added '{cleaned}'")
                    st.rerun()

        if primary_categories:
            drop_options = ["Select...", *primary_categories]
            cat_to_remove = st.selectbox(
                "Remove an existing primary category",
                options=drop_options,
                key=f"{key_prefix}_drop_primary_category_select",
            )
            if st.button(
                "Drop Selected Primary Category",
                key=f"{key_prefix}_drop_primary_category_btn",
            ):
                if cat_to_remove == "Select...":
                    st.warning("Please select a primary category to remove first.")
                else:
                    drop_primary_category_db(cat_to_remove, db_path)
                    st.success(f"Removed '{cat_to_remove}'")
                    st.rerun()
        else:
            st.caption("No primary categories available. Add one above.")


def _reset_category_filter(state_key: str) -> None:
    """Reset the primary category filter before widgets instantiate on rerun."""
    st.session_state[state_key] = ALL_CATEGORIES_LABEL


def _reset_date_filter(mode_key: str) -> None:
    """Reset date filter mode to All Dates."""
    st.session_state[mode_key] = ALL_DATES_LABEL


def _render_category_details_in_popover(
    filtered_df: pd.DataFrame, total_matching_count: int, selected_category: str
) -> None:
    """Render summary details inside the category filter popover."""
    cat_total = float(filtered_df["Amount"].sum()) if not filtered_df.empty else 0.0
    shown_count = len(filtered_df)
    avg_amount = (cat_total / shown_count) if shown_count > 0 else 0.0

    st.markdown(f"**Category Details — {selected_category}**")

    m1, m2 = st.columns(2)
    m1.metric("Shown Spend", f"{cat_total:,.2f}")
    m2.metric("Shown / Total", f"{shown_count} / {total_matching_count}")

    m3, m4 = st.columns(2)
    m3.metric("Shown Average", f"{avg_amount:,.2f}")
    m4.metric("Filter", selected_category)


def _make_empty_display_df() -> pd.DataFrame:
    """Create an empty DataFrame with explicit column dtypes matching DISPLAY_COLUMNS."""
    return pd.DataFrame(
        {
            "Date": pd.Series(dtype="object"),
            "Primary Category": pd.Series(dtype="str"),
            "Description": pd.Series(dtype="str"),
            "Amount": pd.Series(dtype="float64"),
        },
        columns=DISPLAY_COLUMNS,
    )


def _scroll_editor_to_bottom(nonce: int) -> None:
    """Best-effort one-shot scroll to the bottom of the data editor / page after render."""
    payload = json.dumps(nonce)
    components.html(
        f"""
        <script>
        (function() {{
            const nonce = {payload};
            function scrollBottomOnce() {{
                const doc = window.parent && window.parent.document ? window.parent.document : document;
                const editors = doc.querySelectorAll('[data-testid="stDataFrame"]');
                const targetEditor = editors.length ? editors[editors.length - 1] : null;
                let scrolled = false;

                if (targetEditor) {{
                    const candidates = [targetEditor, ...targetEditor.querySelectorAll('div')];
                    for (const el of candidates) {{
                        if (el.scrollHeight > el.clientHeight + 8) {{
                            el.scrollTop = el.scrollHeight;
                            scrolled = true;
                        }}
                    }}
                }}

                if (!scrolled && doc.scrollingElement) {{
                    doc.scrollingElement.scrollTop = doc.scrollingElement.scrollHeight;
                }}
            }}

            setTimeout(scrollBottomOnce, 120);
            setTimeout(scrollBottomOnce, 450);
        }})();
        </script>
        """,
        height=0,
    )


def _format_window_option(opt: int | str) -> str:
    if opt == ALL_ROWS_LABEL:
        return "All Rows"
    return f"Last {int(opt):,} rows"


def render_table(
    primary_categories: list[str],
    key_prefix: str = "table",
    db_path: str | Path = None,
) -> None:
    """Render editable table backed by SQLite with Category Filter, Date Filter, save status, and controls."""
    st.markdown(
        """
        <style>
        .block-container {
            padding-top: 3.95rem !important;
            padding-bottom: 1.0rem !important;
        }

        .block-container > div:first-child {
            margin-top: 0 !important;
            padding-top: 0 !important;
        }

        .expense-top-header {
            font-size: 1.35rem;
            font-weight: 700;
            line-height: 1.55rem;
            margin: 0 !important;
            padding-top: 0.15rem !important;
            text-align: center;
        }

        .expense-title-spacer {
            height: 0.85rem;
            line-height: 0.85rem;
        }

        @keyframes expenseSaveFadeOut {
            0%, 75% { opacity: 0.9; }
            100% { opacity: 0; }
        }

        .expense-save-status {
            margin-left: auto;
            text-align: right;
            font-weight: 600;
            white-space: nowrap;
            animation: expenseSaveFadeOut 6s ease-out forwards;
        }

        .expense-below-table-status {
            display: flex;
            justify-content: space-between;
            align-items: baseline;
            gap: 0.75rem;
            margin-top: 0.2rem;
            line-height: 1.25;
        }

        .expense-table-row-gap {
            height: 0.08rem;
            line-height: 0;
            font-size: 0;
        }

        div[data-testid="stVerticalBlock"] > div:has(.expense-table-row-gap),
        div[data-testid="stVerticalBlock"] > div:has(div[data-testid="stDataFrame"]),
        div[data-testid="stVerticalBlock"] > div:has(div[data-testid="stDataEditor"]) {
            margin-top: 0 !important;
            margin-bottom: 0 !important;
            padding-top: 0 !important;
            padding-bottom: 0 !important;
        }

        div[data-testid="stVerticalBlock"]:has(.expense-table-row-gap) {
            gap: 0.12rem !important;
        }

        div[data-testid="stDataFrame"],
        div[data-testid="stDataEditor"] {
            margin-top: 0 !important;
            margin-bottom: 0 !important;
        }

        [data-testid="stElementToolbar"] {
            display: none !important;
        }

        div[data-testid="stHorizontalBlock"] {
            align-items: center !important;
            margin-top: 0 !important;
            margin-bottom: 0.1rem !important;
            gap: 0.4rem !important;
        }

        div[data-testid="stHorizontalBlock"] > div {
            padding-top: 0 !important;
            padding-bottom: 0 !important;
        }

        /* Tighten gap between Category Filter (1st col) and Date Filter (2nd col) */
        div[data-testid="stHorizontalBlock"] > div[data-testid="stColumn"]:nth-of-type(1) {
            padding-right: 0 !important;
            margin-right: -0.15rem !important;
        }

        div[data-testid="stHorizontalBlock"] > div[data-testid="stColumn"]:nth-of-type(2) {
            padding-left: 0 !important;
            margin-left: -0.15rem !important;
        }

        div[data-testid="stSelectbox"] {
            width: 100% !important;
            margin-top: 0 !important;
            margin-bottom: 0 !important;
        }

        div[data-testid="stSelectbox"] > div[data-baseweb="select"],
        div[data-testid="stSelectbox"] > div[data-baseweb="select"] > div {
            box-sizing: border-box !important;
            min-width: max-content !important;
            width: 100% !important;
            min-height: 2.1rem !important;
            height: 2.1rem !important;
            max-height: 2.1rem !important;
            font-size: 0.85rem !important;
            line-height: 1.2 !important;
            white-space: nowrap !important;
        }

        div[data-testid="stSelectbox"] > div[data-baseweb="select"] > div > div {
            padding-top: 0 !important;
            padding-bottom: 0 !important;
            line-height: 1.2 !important;
            display: flex;
            align-items: center;
        }

        div[data-testid="stButton"],
        div[data-testid="stPopover"] {
            margin-top: 0 !important;
            margin-bottom: 0 !important;
            display: flex;
            align-items: center;
        }

        div[data-testid="stButton"] > button,
        div[data-testid="stPopover"] > button {
            box-sizing: border-box !important;
            margin: 0 !important;
            height: 2.1rem !important;
            min-height: 2.1rem !important;
            max-height: 2.1rem !important;
            padding: 0 0.7rem !important;
            font-size: 0.85rem !important;
            line-height: 1.2 !important;
            white-space: nowrap;
        }

        .expense-add-row-btn div[data-testid="stButton"] > button {
            min-width: max-content !important;
            padding: 0 0.85rem !important;
        }

        div[data-testid="stButton"] > button[kind="primary"] {
            background-color: #2e7d32 !important;
            border-color: #2e7d32 !important;
            color: #ffffff !important;
        }

        div[data-testid="stButton"] > button[kind="primary"]:hover {
            background-color: #256628 !important;
            border-color: #256628 !important;
            color: #ffffff !important;
        }

        div[data-testid="stCaptionContainer"] {
            margin-top: 0 !important;
            margin-bottom: 0 !important;
        }
        </style>
        """,
        unsafe_allow_html=True,
    )

    with get_connection(db_path=db_path) as conn:
        cat_expr = _resolved_category_expr(conn)
        db_cats = [
            r[0]
            for r in conn.execute(
                f"SELECT DISTINCT {cat_expr} FROM expenses WHERE TRIM({cat_expr}) != ''"
            ).fetchall()
            if r and r[0]
        ]
        has_uncategorized = (
            conn.execute(
                f"SELECT 1 FROM expenses WHERE TRIM({cat_expr}) = '' LIMIT 1"
            ).fetchone()
            is not None
        )

    table_options = list(dict.fromkeys([*primary_categories, *db_cats]))
    filter_options = [ALL_CATEGORIES_LABEL, *table_options]
    if has_uncategorized:
        filter_options.append(UNCATEGORIZED_LABEL)

    filter_state_key = f"{key_prefix}_primary_category_filter"
    if st.session_state.get(filter_state_key) not in filter_options:
        st.session_state[filter_state_key] = ALL_CATEGORIES_LABEL

    window_state_key = f"{key_prefix}_row_window"
    if st.session_state.get(window_state_key) not in ROW_WINDOW_OPTIONS:
        st.session_state[window_state_key] = DEFAULT_RECENT_ROWS

    date_mode_key = f"{key_prefix}_date_filter_mode"
    date_start_key = f"{key_prefix}_date_filter_start"
    date_end_key = f"{key_prefix}_date_filter_end"

    min_db_date, max_db_date = get_date_bounds(db_path=db_path)
    if st.session_state.get(date_mode_key) not in (ALL_DATES_LABEL, DATE_RANGE_LABEL):
        st.session_state[date_mode_key] = ALL_DATES_LABEL
    if date_start_key not in st.session_state:
        st.session_state[date_start_key] = min_db_date
    if date_end_key not in st.session_state:
        st.session_state[date_end_key] = max_db_date

    selected_category = st.session_state[filter_state_key]
    selected_window = st.session_state[window_state_key]
    row_limit = None if selected_window == ALL_ROWS_LABEL else int(selected_window)

    date_mode = st.session_state[date_mode_key]
    active_start_date: dt.date | None = None
    active_end_date: dt.date | None = None
    if date_mode == DATE_RANGE_LABEL:
        s_val = st.session_state[date_start_key]
        e_val = st.session_state[date_end_key]
        if isinstance(s_val, dt.date) and isinstance(e_val, dt.date):
            if s_val > e_val:
                s_val, e_val = e_val, s_val
            active_start_date, active_end_date = s_val, e_val

    popover_label = (
        "Category Filter"
        if selected_category == ALL_CATEGORIES_LABEL
        else f"Filter: {selected_category}"
    )
    date_popover_label = (
        "Date Filter"
        if active_start_date is None
        else f"{active_start_date.strftime('%Y-%m-%d')} → {active_end_date.strftime('%Y-%m-%d')}"
    )

    save_summary_key = f"{key_prefix}_last_save_summary"
    last_summary = st.session_state.pop(save_summary_key, None)

    # Row 1: Centered Heading + 1 blank row below it
    st.markdown(
        "<div class='expense-top-header'>Expenses Table</div>"
        "<div class='expense-title-spacer'></div>",
        unsafe_allow_html=True,
    )

    # Row 2: Left = Category Filter + Date Filter, Right = Last Rows + Add New Row + Save
    filter_col, date_col, window_col, add_col, save_col = st.columns(
        [1.45, 1.5, 1.65, 1.45, 0.9],
        vertical_alignment="center",
        gap="small",
    )

    with filter_col:
        with st.popover(popover_label, use_container_width=True):
            st.selectbox(
                "Primary Category",
                options=filter_options,
                key=filter_state_key,
            )
            curr_cat = st.session_state[filter_state_key]
            curr_mode = st.session_state[date_mode_key]
            curr_s = (
                st.session_state[date_start_key]
                if curr_mode == DATE_RANGE_LABEL
                else None
            )
            curr_e = (
                st.session_state[date_end_key]
                if curr_mode == DATE_RANGE_LABEL
                else None
            )
            if curr_s and curr_e and curr_s > curr_e:
                curr_s, curr_e = curr_e, curr_s

            pop_df, pop_total = load_expenses_df(
                db_path=db_path,
                selected_category=curr_cat,
                row_limit=row_limit,
                start_date=curr_s,
                end_date=curr_e,
            )

            st.divider()
            _render_category_details_in_popover(
                pop_df.reset_index(drop=True), pop_total, curr_cat
            )

            if curr_cat != ALL_CATEGORIES_LABEL:
                st.divider()
                st.button(
                    "Show All Categories",
                    key=f"{key_prefix}_reset_category_filter_btn",
                    use_container_width=True,
                    on_click=_reset_category_filter,
                    args=(filter_state_key,),
                )

    with date_col:
        with st.popover(date_popover_label, use_container_width=True):
            st.radio(
                "Date filter mode",
                options=[ALL_DATES_LABEL, DATE_RANGE_LABEL],
                key=date_mode_key,
                horizontal=True,
            )
            if st.session_state[date_mode_key] == DATE_RANGE_LABEL:
                st.date_input("From Date", key=date_start_key)
                st.date_input("To Date", key=date_end_key)
                st.button(
                    "Clear Date Filter",
                    key=f"{key_prefix}_reset_date_filter_btn",
                    use_container_width=True,
                    on_click=_reset_date_filter,
                    args=(date_mode_key,),
                )

    selected_category = st.session_state[filter_state_key]
    selected_window = st.session_state[window_state_key]
    row_limit = None if selected_window == ALL_ROWS_LABEL else int(selected_window)

    date_mode = st.session_state[date_mode_key]
    active_start_date = None
    active_end_date = None
    if date_mode == DATE_RANGE_LABEL:
        s_val = st.session_state[date_start_key]
        e_val = st.session_state[date_end_key]
        if isinstance(s_val, dt.date) and isinstance(e_val, dt.date):
            if s_val > e_val:
                s_val, e_val = e_val, s_val
            active_start_date, active_end_date = s_val, e_val

    filtered_df, total_matching = load_expenses_df(
        db_path=db_path,
        selected_category=selected_category,
        row_limit=row_limit,
        start_date=active_start_date,
        end_date=active_end_date,
    )
    filtered_df = filtered_df.reset_index(drop=True)

    shown_count = len(filtered_df)
    if row_limit is not None and total_matching > shown_count:
        row_status_text = (
            f"Showing latest {shown_count} of {total_matching} row(s) · "
            "Edit freely without auto-refresh, then click Save."
        )
    else:
        row_status_text = (
            f"Showing {shown_count} row(s) · "
            "Edit freely without auto-refresh, then click Save."
        )

    with window_col:
        st.selectbox(
            "Rows shown",
            options=ROW_WINDOW_OPTIONS,
            format_func=_format_window_option,
            key=window_state_key,
            label_visibility="collapsed",
        )

    snapshot_key = f"{key_prefix}_snapshot_signature"
    orig_df_key = f"{key_prefix}_original_df"
    orig_ids_key = f"{key_prefix}_original_ids"
    working_df_key = f"{key_prefix}_working_df"
    working_ids_key = f"{key_prefix}_working_ids"
    editor_version_key = f"{key_prefix}_editor_version"
    scroll_nonce_key = f"{key_prefix}_scroll_bottom_nonce"

    signature = (
        selected_category,
        selected_window,
        str(active_start_date),
        str(active_end_date),
        tuple(filtered_df["id"].astype(int).tolist()) if not filtered_df.empty else (),
        tuple(_row_tuple(r) for _, r in filtered_df.iterrows()),
    )

    if (
        snapshot_key not in st.session_state
        or st.session_state[snapshot_key] != signature
        or working_df_key not in st.session_state
        or working_ids_key not in st.session_state
    ):
        clean_loaded_df = (
            _normalize_display_df(filtered_df[DISPLAY_COLUMNS])
            if not filtered_df.empty
            else _make_empty_display_df()
        )
        loaded_ids: list[int | None] = (
            [int(x) for x in filtered_df["id"].tolist()] if not filtered_df.empty else []
        )
        st.session_state[snapshot_key] = signature
        st.session_state[orig_df_key] = clean_loaded_df.copy()
        st.session_state[orig_ids_key] = list(loaded_ids)
        st.session_state[working_df_key] = clean_loaded_df.copy()
        st.session_state[working_ids_key] = list(loaded_ids)
        st.session_state.setdefault(editor_version_key, 0)
        st.session_state[scroll_nonce_key] = st.session_state.get(scroll_nonce_key, 0) + 1

    editor_key = f"{key_prefix}_expenses_editor_{st.session_state[editor_version_key]}"

    with add_col:
        st.markdown("<div class='expense-add-row-btn'>", unsafe_allow_html=True)
        if st.button(
            "+Add New Row",
            key=f"{key_prefix}_add_row_btn",
            use_container_width=True,
        ):
            base_df = st.session_state[working_df_key]
            raw_editor_val = st.session_state.get(editor_key)
            current_editor_df = (
                _normalize_display_df(raw_editor_val)
                if isinstance(raw_editor_val, pd.DataFrame)
                else _normalize_display_df(base_df)
            )

            default_cat = (
                selected_category
                if selected_category not in (ALL_CATEGORIES_LABEL, UNCATEGORIZED_LABEL)
                else ""
            )
            default_date = (
                active_start_date
                if active_start_date is not None
                else pd.to_datetime("today").date()
            )
            new_row = pd.DataFrame(
                [
                    {
                        "Date": default_date,
                        "Primary Category": default_cat,
                        "Description": "",
                        "Amount": 0.0,
                    }
                ],
                columns=DISPLAY_COLUMNS,
            )
            new_row = _normalize_display_df(new_row)

            st.session_state[working_df_key] = pd.concat(
                [current_editor_df, new_row], ignore_index=True
            )
            st.session_state[working_ids_key] = list(
                st.session_state[working_ids_key]
            ) + [None]
            st.session_state[editor_version_key] += 1
            st.session_state[scroll_nonce_key] = st.session_state.get(scroll_nonce_key, 0) + 1
            st.rerun()
        st.markdown("</div>", unsafe_allow_html=True)

    st.markdown(
        "<div class='expense-table-row-gap'></div>",
        unsafe_allow_html=True,
    )

    display_df = st.session_state[working_df_key]

    edited_df = st.data_editor(
        display_df,
        num_rows="dynamic",
        width="stretch",
        key=editor_key,
        hide_index=True,
        column_config={
            "Date": st.column_config.DateColumn(
                "Date", required=True, width="small", alignment="center"
            ),
            "Primary Category": st.column_config.SelectboxColumn(
                "Primary Category",
                options=table_options,
                required=True,
                width="medium",
            ),
            "Description": st.column_config.TextColumn("Description", width="large"),
            "Amount": st.column_config.NumberColumn(
                "Amount",
                min_value=0.0,
                step=1.0,
                format="%.2f",
                required=True,
                width="small",
            ),
        },
    )

    # Status line right below the table: row count on left, save summary right-aligned
    save_right_html = (
        f"<span class='expense-save-status'>{last_summary}</span>"
        if last_summary
        else ""
    )
    st.markdown(
        f"<div class='expense-below-table-status'><small style='opacity:0.75;'>{row_status_text}</small>{save_right_html}</div>",
        unsafe_allow_html=True,
    )

    pending_scroll_nonce = st.session_state.pop(scroll_nonce_key, None)
    if pending_scroll_nonce is not None and not display_df.empty:
        _scroll_editor_to_bottom(pending_scroll_nonce)

    with save_col:
        if st.button(
            "Save",
            key=f"{key_prefix}_save_btn",
            type="primary",
            use_container_width=True,
        ):
            counts = save_expenses_delta(
                original_df=st.session_state[orig_df_key],
                original_ids=st.session_state[orig_ids_key],
                edited_df=edited_df,
                edited_ids=st.session_state[working_ids_key],
                db_path=db_path,
            )

            refreshed_df, _ = load_expenses_df(
                db_path=db_path,
                selected_category=selected_category,
                row_limit=row_limit,
                start_date=active_start_date,
                end_date=active_end_date,
            )
            refreshed_df = refreshed_df.reset_index(drop=True)
            refreshed_clean = (
                _normalize_display_df(refreshed_df[DISPLAY_COLUMNS])
                if not refreshed_df.empty
                else _make_empty_display_df()
            )
            refreshed_ids: list[int | None] = (
                [int(x) for x in refreshed_df["id"].tolist()]
                if not refreshed_df.empty
                else []
            )

            st.session_state[orig_df_key] = refreshed_clean.copy()
            st.session_state[orig_ids_key] = list(refreshed_ids)
            st.session_state[working_df_key] = refreshed_clean.copy()
            st.session_state[working_ids_key] = list(refreshed_ids)
            st.session_state[snapshot_key] = (
                selected_category,
                selected_window,
                str(active_start_date),
                str(active_end_date),
                tuple(refreshed_df["id"].astype(int).tolist())
                if not refreshed_df.empty
                else (),
                tuple(_row_tuple(r) for _, r in refreshed_df.iterrows()),
            )
            st.session_state[editor_version_key] += 1
            st.session_state[scroll_nonce_key] = st.session_state.get(scroll_nonce_key, 0) + 1
            st.session_state[save_summary_key] = (
                f"Saved to SQLite — {counts['inserted']} added, "
                f"{counts['updated']} updated, {counts['deleted']} deleted."
            )
            st.toast("Saved changes to database.")
            st.rerun()


def render_table_tab(key_prefix: str = "table", db_path: str | Path = None) -> None:
    """Render the Expenses Table tab and sidebar primary category manager."""
    init_db(db_path)
    primary_categories = load_primary_categories(db_path)
    render_primary_category_sidebar(
        primary_categories, key_prefix=key_prefix, db_path=db_path
    )
    render_table(primary_categories, key_prefix=key_prefix, db_path=db_path)