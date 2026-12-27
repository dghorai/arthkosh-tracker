# -*- coding: utf-8 -*-
from __future__ import annotations

import sqlite3

import pandas as pd
import streamlit as st

from .config import DEFAULT_DB_PATH

UNCATEGORIZED_LABEL = "Uncategorized"
ALL_CATEGORIES_LABEL = "All Categories"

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


def get_connection() -> sqlite3.Connection:
    """Create a SQLite connection with foreign keys enabled."""
    conn = sqlite3.connect(DEFAULT_DB_PATH, check_same_thread=False)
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


def init_db() -> None:
    """Create primary_categories and expenses tables and seed defaults if empty."""
    with get_connection() as conn:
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

        if has_legacy_cat and not has_primary_cat:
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

        # Seed primary_categories from legacy categories table if present, else defaults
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


def load_primary_categories() -> list[str]:
    """Read primary category names from SQLite."""
    with get_connection() as conn:
        rows = conn.execute("SELECT name FROM primary_categories ORDER BY rowid").fetchall()
    return [r[0] for r in rows]


def add_primary_category_db(name: str) -> None:
    """Insert a new primary category into SQLite."""
    with get_connection() as conn:
        conn.execute("INSERT OR IGNORE INTO primary_categories (name) VALUES (?)", (name,))


def drop_primary_category_db(category_to_drop: str) -> None:
    """Delete a primary category and reassign affected rows to a fallback primary category."""
    with get_connection() as conn:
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


def load_expenses_df() -> pd.DataFrame:
    """Read expenses from SQLite into a clean DataFrame with Primary Category."""
    with get_connection() as conn:
        has_legacy_cat = _column_exists(conn, "expenses", "category")
        cat_expr = (
            """
            CASE
                WHEN primary_category IS NOT NULL AND primary_category != ''
                    THEN primary_category
                ELSE COALESCE(category, '')
            END AS "Primary Category"
            """
            if has_legacy_cat
            else 'primary_category AS "Primary Category"'
        )
        df = pd.read_sql_query(
            f"""
            SELECT
                id,
                date AS Date,
                {cat_expr},
                description AS Description,
                amount AS Amount
            FROM expenses
            ORDER BY id ASC
            """,
            conn,
        )

    if df.empty:
        return pd.DataFrame(
            columns=["id", "Date", "Primary Category", "Description", "Amount"]
        )

    df["id"] = df["id"].astype("int64")
    df["Date"] = pd.to_datetime(df["Date"], errors="coerce").dt.date
    df["Primary Category"] = df["Primary Category"].fillna("").astype(str)
    df["Description"] = df["Description"].fillna("").astype(str)
    df["Amount"] = pd.to_numeric(df["Amount"], errors="coerce").fillna(0.0).astype(float)
    return df


def save_expenses_df(
    edited_df: pd.DataFrame,
    visible_ids: set[int] | None = None,
) -> None:
    """Sync edited table rows (updates, additions, and deletions) back to SQLite.

    When `visible_ids` is provided (such as while a category filter is active),
    only rows within `visible_ids` that were removed from `edited_df` are deleted.
    """
    cleaned = edited_df.copy()

    if "Date" in cleaned.columns:
        cleaned["Date"] = pd.to_datetime(cleaned["Date"], errors="coerce").dt.date
    else:
        cleaned["Date"] = None

    cleaned["Primary Category"] = cleaned.get("Primary Category", "").fillna("").astype(str)
    cleaned["Description"] = cleaned.get("Description", "").fillna("").astype(str)
    cleaned["Amount"] = (
        pd.to_numeric(cleaned.get("Amount", 0.0), errors="coerce").fillna(0.0).astype(float)
    )

    with get_connection() as conn:
        has_legacy_cat = _column_exists(conn, "expenses", "category")
        existing_ids = {r[0] for r in conn.execute("SELECT id FROM expenses").fetchall()}
        scope_ids = existing_ids if visible_ids is None else (existing_ids & visible_ids)
        kept_ids: set[int] = set()

        for _, row in cleaned.iterrows():
            raw_id = row.get("id")
            row_id = int(raw_id) if pd.notna(raw_id) else None
            raw_date = row["Date"]
            date_str = "" if pd.isna(raw_date) else str(raw_date)
            cat_val = row["Primary Category"]
            desc_val = row["Description"]
            amt_val = float(row["Amount"])

            if row_id is not None and row_id in existing_ids:
                kept_ids.add(row_id)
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
            else:
                if has_legacy_cat:
                    cur = conn.execute(
                        """
                        INSERT INTO expenses (date, primary_category, category, description, amount)
                        VALUES (?, ?, ?, ?, ?)
                        """,
                        (date_str, cat_val, cat_val, desc_val, amt_val),
                    )
                else:
                    cur = conn.execute(
                        """
                        INSERT INTO expenses (date, primary_category, description, amount)
                        VALUES (?, ?, ?, ?)
                        """,
                        (date_str, cat_val, desc_val, amt_val),
                    )
                if cur.lastrowid is not None:
                    kept_ids.add(int(cur.lastrowid))

        deleted_ids = scope_ids - kept_ids
        if deleted_ids:
            placeholders = ",".join("?" for _ in deleted_ids)
            conn.execute(
                f"DELETE FROM expenses WHERE id IN ({placeholders})",
                tuple(deleted_ids),
            )


def render_primary_category_sidebar(
    primary_categories: list[str], key_prefix: str = "table"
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
                    add_primary_category_db(cleaned)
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
                    drop_primary_category_db(cat_to_remove)
                    st.success(f"Removed '{cat_to_remove}'")
                    st.rerun()
        else:
            st.caption("No primary categories available. Add one above.")


def add_blank_expense_row(default_primary_category: str = "") -> None:
    """Insert a new blank expense row into SQLite for the user to fill in."""
    with get_connection() as conn:
        if _column_exists(conn, "expenses", "category"):
            conn.execute(
                """
                INSERT INTO expenses (date, primary_category, category, description, amount)
                VALUES (?, ?, ?, ?, ?)
                """,
                ("", default_primary_category, default_primary_category, "", 0.0),
            )
        else:
            conn.execute(
                """
                INSERT INTO expenses (date, primary_category, description, amount)
                VALUES (?, ?, ?, ?)
                """,
                ("", default_primary_category, "", 0.0),
            )


def _reset_category_filter(state_key: str) -> None:
    """Reset the primary category filter before widgets instantiate on rerun."""
    st.session_state[state_key] = ALL_CATEGORIES_LABEL


def _filter_expenses_by_category(
    df: pd.DataFrame, selected_category: str
) -> pd.DataFrame:
    """Return rows matching the selected primary category filter."""
    if df.empty or selected_category == ALL_CATEGORIES_LABEL:
        return df
    if selected_category == UNCATEGORIZED_LABEL:
        return df[df["Primary Category"].str.strip() == ""]
    return df[df["Primary Category"] == selected_category]


def _render_category_details_in_popover(
    full_df: pd.DataFrame, filtered_df: pd.DataFrame, selected_category: str
) -> None:
    """Render summary details inside the category filter popover."""
    total_all = float(full_df["Amount"].sum()) if not full_df.empty else 0.0
    cat_total = float(filtered_df["Amount"].sum()) if not filtered_df.empty else 0.0
    entry_count = len(filtered_df)
    avg_amount = (cat_total / entry_count) if entry_count > 0 else 0.0
    share_pct = (cat_total / total_all * 100.0) if total_all > 0 else 0.0

    st.markdown(f"**Category Details — {selected_category}**")

    m1, m2 = st.columns(2)
    m1.metric("Total Spend", f"{cat_total:,.2f}")
    m2.metric("Entries", f"{entry_count}")

    m3, m4 = st.columns(2)
    m3.metric("Average Amount", f"{avg_amount:,.2f}")
    m4.metric("Share of Total", f"{share_pct:.1f}%")


def render_table(primary_categories: list[str], key_prefix: str = "table") -> None:
    """Render editable table backed by SQLite with popover filter & category details."""
    st.markdown(
        """
        <style>
        .block-container {
            padding-top: 1.15rem !important;
            padding-bottom: 1.25rem !important;
        }

        .block-container > div:first-child {
            margin-top: 0 !important;
            padding-top: 0 !important;
        }

        div[data-testid="stHorizontalBlock"] {
            align-items: center !important;
            margin-top: 0 !important;
            margin-bottom: 0.25rem !important;
            gap: 0.75rem !important;
        }

        .expense-top-header {
            font-size: 1.35rem;
            font-weight: 700;
            line-height: 1.6rem;
            margin: 0 !important;
            padding-top: 0.75rem !important;
            white-space: nowrap;
        }

        .expense-table-row-gap {
            height: 1.25rem;
        }

        div[data-testid="stButton"],
        div[data-testid="stPopover"] {
            margin-top: 0 !important;
            margin-bottom: 0 !important;
            display: flex;
            justify-content: flex-end;
        }

        div[data-testid="stButton"] > button,
        div[data-testid="stPopover"] > button {
            margin: 0 !important;
            height: 2.2rem;
            line-height: 1.2;
            white-space: nowrap;
        }

        div[data-testid="stCaptionContainer"] {
            margin-top: 0 !important;
            margin-bottom: 0 !important;
        }
        </style>
        """,
        unsafe_allow_html=True,
    )

    df = load_expenses_df()

    table_options = list(
        dict.fromkeys(
            primary_categories + [c for c in df["Primary Category"].unique() if c]
        )
    )
    has_uncategorized = (
        not df.empty and (df["Primary Category"].str.strip() == "").any()
    )
    filter_options = [ALL_CATEGORIES_LABEL, *table_options]
    if has_uncategorized:
        filter_options.append(UNCATEGORIZED_LABEL)

    filter_state_key = f"{key_prefix}_primary_category_filter"
    if st.session_state.get(filter_state_key) not in filter_options:
        st.session_state[filter_state_key] = ALL_CATEGORIES_LABEL

    selected_category = st.session_state[filter_state_key]
    popover_label = (
        "Category Filter"
        if selected_category == ALL_CATEGORIES_LABEL
        else f"Filter: {selected_category}"
    )

    # Row 1: Heading on left below navbar with 1.5-row top gap
    st.markdown(
        "<div class='expense-top-header'>Expenses Table</div>",
        unsafe_allow_html=True,
    )

    # Row 2: Tip on left, Popover filter + Add New Row button on right
    tip_col, filter_col, button_col = st.columns(
        [6.5, 2.0, 1.5],
        vertical_alignment="center",
        gap="small",
    )

    with tip_col:
        tip_text = (
            "Tip: Click '+ Add New Row', or scroll to the bottom '+' row in the table."
            if selected_category == ALL_CATEGORIES_LABEL
            else f"Filtered by '{selected_category}'. Open 'Filter: {selected_category}' for details or to clear."
        )
        st.caption(tip_text)

    with filter_col:
        with st.popover(popover_label, use_container_width=True):
            st.selectbox(
                "Primary Category",
                options=filter_options,
                key=filter_state_key,
            )
            current_selection = st.session_state[filter_state_key]
            filtered_for_popover = _filter_expenses_by_category(
                df, current_selection
            ).reset_index(drop=True)

            st.divider()
            _render_category_details_in_popover(
                df, filtered_for_popover, current_selection
            )

            if current_selection != ALL_CATEGORIES_LABEL:
                st.divider()
                st.button(
                    "Show All Categories",
                    key=f"{key_prefix}_reset_category_filter_btn",
                    use_container_width=True,
                    on_click=_reset_category_filter,
                    args=(filter_state_key,),
                )

    selected_category = st.session_state[filter_state_key]

    with button_col:
        if st.button(
            "+ Add New Row",
            key=f"{key_prefix}_add_row_btn",
            use_container_width=True,
        ):
            add_blank_expense_row(default_primary_category="")
            st.rerun()

    filtered_df = _filter_expenses_by_category(df, selected_category).reset_index(
        drop=True
    )
    visible_ids = (
        set(filtered_df["id"].astype(int).tolist()) if not filtered_df.empty else set()
    )

    # Row 3: Spacing row before the table
    st.markdown(
        "<div class='expense-table-row-gap'></div>",
        unsafe_allow_html=True,
    )

    edited_df = st.data_editor(
        filtered_df,
        num_rows="dynamic",
        width="stretch",
        key=f"{key_prefix}_expenses_editor",
        hide_index=True,
        disabled=["id"],
        column_config={
            "id": st.column_config.NumberColumn(
                "ID", disabled=True, width=60, alignment="center"
            ),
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

    if not edited_df.equals(filtered_df):
        save_expenses_df(edited_df, visible_ids=visible_ids)
        st.rerun()


def render_table_tab(key_prefix: str = "table") -> None:
    """Render the Expenses Table tab and sidebar primary category manager."""
    init_db()
    primary_categories = load_primary_categories()
    render_primary_category_sidebar(primary_categories, key_prefix=key_prefix)
    render_table(primary_categories, key_prefix=key_prefix)


def main() -> None:
    st.set_page_config(page_title="Expense Table Manager", layout="wide")
    st.title("Expense Table Manager")
    render_table_tab(key_prefix="standalone_table")


if __name__ == "__main__":
    main()