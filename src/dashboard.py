# -*- coding: utf-8 -*-
from __future__ import annotations

import sqlite3
from pathlib import Path

import altair as alt
import pandas as pd
import streamlit as st

from .config import CURRENCY_SYMBOL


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

CATEGORY_ICONS: dict[str, str] = {
    "Food and Grocery": "🛒",
    "Education": "🎓",
    "Bills": "🧾",
    "Parents": "👨‍👩‍👧",
    "Rent": "🏠",
    "Travel": "🚆",
    "Health Care": "🩺",
    "Spouse": "💑",
    "Savings and Investments": "📈",
    "Shopping": "🛍️",
    "Gifts": "🎁",
    "Tourism": "✈️",
}

CARD_PALETTES: list[tuple[str, str]] = [
    ("#E0F2FE", "#7DD3FC"),  # Sky tint
    ("#FCE7F3", "#F9A8D4"),  # Rose tint
    ("#DCFCE7", "#86EFAC"),  # Mint tint
    ("#FEF3C7", "#FCD34D"),  # Amber tint
    ("#EDE9FE", "#C4B5FD"),  # Lavender tint
    ("#FFEDD5", "#FDBA74"),  # Peach tint
    ("#CCFBF1", "#5EEAD4"),  # Teal tint
    ("#FFE4E6", "#FDA4AF"),  # Coral tint
]


def get_icon_for_category(primary_category: str) -> str:
    """Return a matching icon for known primary categories or a default tag icon."""
    return CATEGORY_ICONS.get(primary_category, "🏷️")


def get_connection(read_only: bool = True, db_path: str | Path = None) -> sqlite3.Connection:
    """Create a SQLite connection to expenses.db."""
    if read_only and db_path.exists():
        uri = f"{db_path.resolve().as_uri()}?mode=ro"
        return sqlite3.connect(uri, uri=True, check_same_thread=False)
    return sqlite3.connect(db_path, check_same_thread=False)


def table_exists(conn: sqlite3.Connection, table_name: str) -> bool:
    """Check whether a table exists in the connected SQLite database."""
    row = conn.execute(
        "SELECT 1 FROM sqlite_master WHERE type = 'table' AND name = ?",
        (table_name,),
    ).fetchone()
    return row is not None


def column_exists(conn: sqlite3.Connection, table_name: str, col_name: str) -> bool:
    """Check whether a column exists on a table in SQLite."""
    cols = [r[1] for r in conn.execute(f"PRAGMA table_info({table_name})").fetchall()]
    return col_name in cols


def _expense_category_expr(conn: sqlite3.Connection) -> str:
    """Return the SQL column expression for primary category on expenses."""
    if column_exists(conn, "expenses", "primary_category"):
        return "primary_category"
    return "category"


def load_primary_categories(db_path: str | Path = None) -> list[str]:
    """Load primary categories from primary_categories and expenses.primary_category."""
    if not db_path.exists():
        return DEFAULT_PRIMARY_CATEGORIES.copy()

    primary_categories: list[str] = []
    with get_connection(read_only=True, db_path=db_path) as conn:
        if table_exists(conn, "primary_categories"):
            rows = conn.execute("SELECT name FROM primary_categories ORDER BY rowid").fetchall()
            primary_categories.extend([r[0] for r in rows if r and r[0]])
        elif table_exists(conn, "categories"):
            rows = conn.execute("SELECT name FROM categories ORDER BY rowid").fetchall()
            primary_categories.extend([r[0] for r in rows if r and r[0]])

        if table_exists(conn, "expenses"):
            cat_col = _expense_category_expr(conn)
            exp_cats = conn.execute(
                f"SELECT DISTINCT {cat_col} FROM expenses "
                f"WHERE {cat_col} IS NOT NULL AND TRIM({cat_col}) != ''"
            ).fetchall()
            for (cat,) in exp_cats:
                if cat not in primary_categories:
                    primary_categories.append(cat)

    return primary_categories if primary_categories else DEFAULT_PRIMARY_CATEGORIES.copy()


def get_date_bounds(db_path: str | Path = None) -> tuple:
    """Get min and max dates from the expenses table in SQLite, defaulting to today."""
    today = pd.to_datetime("today").date()
    if not db_path.exists():
        return today, today

    with get_connection(read_only=True, db_path=db_path) as conn:
        if not table_exists(conn, "expenses"):
            return today, today
        row = conn.execute("SELECT MIN(date), MAX(date) FROM expenses").fetchone()

    min_d = pd.to_datetime(row[0]).date() if row and row[0] else today
    max_d = pd.to_datetime(row[1]).date() if row and row[1] else today
    if min_d > max_d:
        min_d, max_d = max_d, min_d
    return min_d, max_d


def load_filtered_expenses(start_date, end_date, db_path: str | Path = None) -> pd.DataFrame:
    """Query expenses within [start_date, end_date] inclusive using Primary Category."""
    empty_df = pd.DataFrame(
        columns=["id", "Date", "Primary Category", "Description", "Amount"]
    )
    if not db_path.exists():
        return empty_df

    with get_connection(read_only=True, db_path=db_path) as conn:
        if not table_exists(conn, "expenses"):
            return empty_df
        cat_col = _expense_category_expr(conn)
        df = pd.read_sql_query(
            f"""
            SELECT
                id,
                date AS Date,
                {cat_col} AS "Primary Category",
                description AS Description,
                amount AS Amount
            FROM expenses
            WHERE date >= ? AND date <= ?
            ORDER BY date ASC, id ASC
            """,
            conn,
            params=(str(start_date), str(end_date)),
        )

    if df.empty:
        return empty_df

    df["Date"] = pd.to_datetime(df["Date"]).dt.date
    df["Primary Category"] = df["Primary Category"].fillna("").astype(str)
    df["Description"] = df["Description"].fillna("").astype(str)
    df["Amount"] = pd.to_numeric(df["Amount"], errors="coerce").fillna(0.0).astype(float)
    return df


def build_primary_category_totals(
    primary_categories: list[str], df: pd.DataFrame
) -> pd.DataFrame:
    """Compute total amount per Primary Category, including 0.0 for categories with no rows."""
    grouped = (
        df.groupby("Primary Category", as_index=False)["Amount"]
        .sum()
        .set_index("Primary Category")["Amount"]
        .to_dict()
        if not df.empty
        else {}
    )

    ordered_cats = list(dict.fromkeys(primary_categories + list(grouped.keys())))
    rows = [
        {
            "Primary Category": cat,
            "Icon": get_icon_for_category(cat),
            "Total": float(grouped.get(cat, 0.0)),
        }
        for cat in ordered_cats
    ]
    return pd.DataFrame(rows)


def render_category_cards(totals_df: pd.DataFrame, cols_per_row: int = 3) -> None:
    """Render uniform-sized, colorful Primary Category boxes inside the left panel."""
    st.subheader("Primary Category Totals")
    if totals_df.empty:
        st.info("No primary categories available.")
        return

    for start_idx in range(0, len(totals_df), cols_per_row):
        row_slice = totals_df.iloc[start_idx : start_idx + cols_per_row]
        cols = st.columns(cols_per_row)
        for idx, (col, (_, item)) in enumerate(zip(cols, row_slice.iterrows())):
            palette_idx = start_idx + idx
            bg_color, border_color = CARD_PALETTES[palette_idx % len(CARD_PALETTES)]
            with col:
                st.markdown(
                    f"<div style='"
                    f"height: 150px;"
                    f"background-color: {bg_color};"
                    f"border: 1.5px solid {border_color};"
                    f"border-radius: 12px;"
                    f"padding: 12px 10px;"
                    f"margin-bottom: 12px;"
                    f"display: flex;"
                    f"flex-direction: column;"
                    f"align-items: center;"
                    f"justify-content: center;"
                    f"text-align: center;"
                    f"box-sizing: border-box;"
                    f"color: #1E293B;"
                    f"'>"
                    f"<div style='font-size: 1.75rem; line-height: 1.15;'>{item['Icon']}</div>"
                    f"<div style='font-size: 0.92rem; font-weight: 600; margin-top: 6px; "
                    f"line-height: 1.25; max-width: 100%; overflow: hidden; text-overflow: ellipsis;'>"
                    f"{item['Primary Category']}</div>"
                    f"<div style='font-size: 1.25rem; font-weight: 700; margin-top: 8px; "
                    f"line-height: 1.2;'>{CURRENCY_SYMBOL}{item['Total']:,.2f}</div>"
                    f"</div>",
                    unsafe_allow_html=True,
                )


def render_charts(totals_df: pd.DataFrame, filtered_df: pd.DataFrame) -> None:
    """Render Visual Breakdown with pie chart on top and daily trend chart below it."""
    st.subheader("Visual Breakdown")
    non_zero_df = totals_df[totals_df["Total"] > 0].copy()

    if non_zero_df.empty or filtered_df.empty:
        st.info("No expense amounts recorded in the selected date range.")
        return

    st.markdown("**Pie Chart (Share by Primary Category)**")
    pie_chart = (
        alt.Chart(non_zero_df)
        .mark_arc(innerRadius=0)
        .encode(
            theta=alt.Theta("Total:Q"),
            color=alt.Color(
                "Primary Category:N",
                legend=alt.Legend(title="Primary Category", orient="bottom"),
            ),
            tooltip=[
                alt.Tooltip("Primary Category:N", title="Primary Category"),
                alt.Tooltip("Total:Q", title=f"Amount ({CURRENCY_SYMBOL})", format=",.2f"),
            ],
        )
        .properties(height=250)
    )
    st.altair_chart(pie_chart, width="stretch")

    st.markdown("**Daily Spending Trend (Over Selected Dates)**")
    daily_df = (
        filtered_df.groupby("Date", as_index=False)["Amount"]
        .sum()
        .sort_values("Date")
    )
    daily_df["Date"] = pd.to_datetime(daily_df["Date"])

    trend_chart = (
        alt.Chart(daily_df)
        .mark_area(
            line={"strokeWidth": 2},
            opacity=0.25,
        )
        .encode(
            x=alt.X("Date:T", title="Date"),
            y=alt.Y("Amount:Q", title=f"Daily Total ({CURRENCY_SYMBOL})"),
            tooltip=[
                alt.Tooltip("Date:T", title="Date", format="%Y-%m-%d"),
                alt.Tooltip("Amount:Q", title=f"Total ({CURRENCY_SYMBOL})", format=",.2f"),
            ],
        )
        .properties(height=240)
    )
    st.altair_chart(trend_chart, width="stretch")


def render_dashboard_tab(key_prefix: str = "dash", db_path: str | Path = None) -> None:
    """Render the Expense Dashboard tab with top filter + spend row and 60/40 panels."""
    st.markdown(
        """
        <style>
        /* Clear fixed top navbar cleanly */
        .block-container {
            padding-top: 3.4rem !important;
            padding-bottom: 1.25rem !important;
        }

        /* Tighten vertical gaps between top filter panel and 60/40 panels */
        div[data-testid="stVerticalBlock"] {
            gap: 0.45rem !important;
        }

        div[data-testid="stHorizontalBlock"] {
            gap: 0.5rem !important;
        }

        div[data-testid="stHorizontalBlock"] > div[data-testid="stColumn"] {
            min-width: 0 !important;
        }

        hr {
            margin-top: 0.35rem !important;
            margin-bottom: 0.55rem !important;
        }

        h3, .stSubheader {
            margin-top: 0.1rem !important;
            margin-bottom: 0.4rem !important;
        }

        /* Stacked label-over-input / label-over-value alignment */
        .dash-top-label {
            font-size: 0.85rem;
            font-weight: 600;
            color: #475569;
            margin-bottom: 0.25rem;
            line-height: 1.2;
        }

        .dash-top-label-right {
            text-align: right;
        }

        .dash-total-value {
            font-size: 1.35rem;
            font-weight: 700;
            text-align: right;
            line-height: 1.25;
            white-space: nowrap;
        }

        .dash-compact-date div[data-testid="stDateInput"] {
            max-width: 155px !important;
            width: 100% !important;
        }

        .dash-compact-date div[data-testid="stDateInput"] > div {
            margin-bottom: 0 !important;
        }

        .dash-compact-date div[data-testid="stDateInput"] [data-baseweb="input"],
        .dash-compact-date div[data-testid="stDateInput"] [data-testid="stInputWrapper"] {
            min-width: 0 !important;
            width: 100% !important;
        }

        .dash-compact-date div[data-testid="stDateInput"] input {
            text-align: center !important;
            min-width: 0 !important;
            width: 100% !important;
            font-size: 0.9rem !important;
        }
        </style>
        """,
        unsafe_allow_html=True,
    )

    if not db_path.exists():
        st.warning(
            f"Database file `{db_path.name}` was not found yet. "
            "Add entries in the Expenses Table tab first to create and populate `expenses.db`."
        )

    min_d, max_d = get_date_bounds(db_path=db_path)

    # Top row: Start Date, End Date, and Total Spend stacked cleanly on one compact row
    d1_col, d2_col, total_col = st.columns([2.2, 2.2, 3.6], vertical_alignment="center")

    with d1_col:
        st.markdown("<div class='dash-top-label'>Start Date</div>", unsafe_allow_html=True)
        st.markdown("<div class='dash-compact-date'>", unsafe_allow_html=True)
        start_date = st.date_input(
            "Start Date",
            value=min_d,
            min_value=min_d,
            max_value=max_d,
            key=f"{key_prefix}_start_date",
            label_visibility="collapsed",
        )
        st.markdown("</div>", unsafe_allow_html=True)

    with d2_col:
        st.markdown("<div class='dash-top-label'>End Date</div>", unsafe_allow_html=True)
        st.markdown("<div class='dash-compact-date'>", unsafe_allow_html=True)
        end_date = st.date_input(
            "End Date",
            value=max_d,
            min_value=min_d,
            max_value=max_d,
            key=f"{key_prefix}_end_date",
            label_visibility="collapsed",
        )
        st.markdown("</div>", unsafe_allow_html=True)

    if start_date > end_date:
        st.warning("Start Date is after End Date. Swapping dates for display.")
        start_date, end_date = end_date, start_date

    primary_categories = load_primary_categories(db_path=db_path)
    filtered_df = load_filtered_expenses(start_date, end_date, db_path=db_path)
    totals_df = build_primary_category_totals(primary_categories, filtered_df)
    grand_total = float(totals_df["Total"].sum()) if not totals_df.empty else 0.0

    with total_col:
        st.markdown(
            "<div class='dash-top-label dash-top-label-right'>Total Spend</div>"
            f"<div class='dash-total-value'>{CURRENCY_SYMBOL}{grand_total:,.0f}</div>",
            unsafe_allow_html=True,
        )

    st.divider()

    left_panel, right_panel = st.columns([6, 4], gap="medium")

    with left_panel:
        render_category_cards(totals_df, cols_per_row=3)

    with right_panel:
        render_charts(totals_df, filtered_df)


# def main(db_path: str | Path = None) -> None:
#     st.set_page_config(page_title="Expense Dashboard", layout="wide")
#     st.title("Expense Dashboard")
#     render_dashboard_tab(key_prefix="standalone_dash", db_path=db_path)
