# -*- coding: utf-8 -*-
from __future__ import annotations

from datetime import date
import json
from pathlib import Path
import re
import sqlite3

import pandas as pd
import streamlit as st


CURRENT_YEAR = date.today().year
INVESTED_THIS_YEAR_COL = f"Invested in {CURRENT_YEAR}"
ALL_CATEGORIES_LABEL = "All Categories"
UNCATEGORIZED_LABEL = "Uncategorized"

T1_STRING_COLUMNS = [
    "Bucket",
    "Goal",
    "Category",
    "Person",
    "Hold With",
    "Begin Year",
    "Investment",
    "Time Horizon",
    "Expected Returns",
    "Expected Pension",
]

T1_COLUMNS = [
    "S.No.",
    "Bucket",
    "Goal",
    "Category",
    "Person",
    "Hold With",
    "Begin Year",
    "Investment",
    "Time Horizon",
    "Expected Returns",
    "Expected Pension",
    "Risk Factor",
    "Current Value",
]

T1_COL_WIDTHS = {
    "S.No.": "4.5%",
    "Bucket": "7.5%",
    "Goal": "8.5%",
    "Category": "9.5%",
    "Person": "6.5%",
    "Hold With": "7.0%",
    "Begin Year": "6.5%",
    "Investment": "9.5%",
    "Time Horizon": "7.5%",
    "Expected Returns": "8.0%",
    "Expected Pension": "8.0%",
    "Risk Factor": "7.0%",
    "Current Value": "11.5%",
}

T2_COLUMNS = [
    "Year",
    "Invested",
    "Cumulative",
    "Current Value",
]

T3_COLUMNS = [
    "Investment Type",
    "Frequency",
    INVESTED_THIS_YEAR_COL,
    "Updated On",
]

FREQUENCY_OPTIONS = [
    "Monthly",
    "Quarterly",
    "Half-Yearly",
    "Yearly",
    "One-Time / Ad-hoc",
]

RISK_OPTIONS = [
    "Low",
    "Moderate",
    "High",
    "Very High",
]

YEARLY_LINE_COLORS = {
    "Invested": "#15803d",
    "Cumulative": "#1d4ed8",
    "Current Value": "#c2410c",
}

CHART_OUTER_BG = "#e0f2fe"
CHART_PLOT_BG = "#f0f9ff"
CHART_GRID_COLOR = "#bae6fd"
CHART_AXIS_COLOR = "#7dd3fc"
CHART_TEXT_COLOR = "#0f172a"


def _parse_numeric_from_string(val: object) -> float:
    """Extract a leading/first numeric token from string values for summary totals."""
    if val is None or (isinstance(val, float) and pd.isna(val)):
        return 0.0
    if isinstance(val, (int, float)):
        return float(val)
    match = re.search(r"-?\d[\d,]*(?:\.\d+)?", str(val))
    if not match:
        return 0.0
    try:
        return float(match.group(0).replace(",", ""))
    except ValueError:
        return 0.0


def _get_conn(db_path: str | Path = None) -> sqlite3.Connection:
    path = Path(db_path) if db_path is not None else Path("portfolio_planning.db")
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
    conn.commit()
    return conn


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


def save_portfolio_to_sqlite(
    key_prefix: str,
    tables: dict[str, pd.DataFrame],
    db_path: str | Path = None,
) -> None:
    conn = _get_conn(db_path)
    try:
        with conn:
            for suffix, df in tables.items():
                _save_df_to_sqlite(conn, f"{key_prefix}_{suffix}", df)
    finally:
        conn.close()


def _persist_table(
    key_prefix: str,
    suffix: str,
    df: pd.DataFrame,
    db_path: str | Path = None,
) -> None:
    """Persist a single portfolio table snapshot immediately to SQLite."""
    save_portfolio_to_sqlite(
        key_prefix=key_prefix,
        tables={suffix: df},
        db_path=db_path,
    )


def _sort_t2_ascending(df: pd.DataFrame) -> pd.DataFrame:
    """Sort yearly status rows by Year in ascending order."""
    if df is None or df.empty:
        return df
    return df.sort_values(
        by="Year",
        ascending=True,
        na_position="last",
        kind="mergesort",
    ).reset_index(drop=True)


def _normalize_t1_df(df: pd.DataFrame | None) -> pd.DataFrame:
    if df is None or df.empty:
        return pd.DataFrame(columns=T1_COLUMNS)

    out = df.copy()
    if "Expected Returns" not in out.columns and "Expcted Returns" in out.columns:
        out["Expected Returns"] = out["Expcted Returns"]
    if "Time Horizon" not in out.columns and "Time Instruction" in out.columns:
        out["Time Horizon"] = out["Time Instruction"]

    for col in T1_COLUMNS:
        if col not in out.columns:
            if col == "Begin Year":
                out[col] = str(CURRENT_YEAR)
            elif col == "Current Value":
                out[col] = 0.0
            elif col == "S.No.":
                out[col] = 0
            else:
                out[col] = ""

    out = out[T1_COLUMNS].reset_index(drop=True)
    out["S.No."] = range(1, len(out) + 1)

    for str_col in (*T1_STRING_COLUMNS, "Risk Factor"):
        out[str_col] = out[str_col].fillna("").astype(str)

    out["Current Value"] = (
        pd.to_numeric(out["Current Value"], errors="coerce").fillna(0.0).astype(float)
    )
    return out


def _normalize_t2_df(
    df: pd.DataFrame | None,
    *,
    compute_cumulative: bool = False,
) -> pd.DataFrame:
    if df is None or df.empty:
        return pd.DataFrame(columns=T2_COLUMNS)

    out = df.copy()
    for col in T2_COLUMNS:
        if col not in out.columns:
            out[col] = pd.NA if col == "Year" else 0.0

    out = out[T2_COLUMNS].reset_index(drop=True)
    out["Year"] = pd.to_numeric(out["Year"], errors="coerce").astype("Int64")
    for num_col in ("Invested", "Cumulative", "Current Value"):
        out[num_col] = (
            pd.to_numeric(out[num_col], errors="coerce").fillna(0.0).astype(float)
        )

    if compute_cumulative and not out.empty:
        out["Cumulative"] = out["Invested"].cumsum().round(2).astype(float)

    if not out.empty:
        out = _sort_t2_ascending(out)

    return out


def _normalize_t3_df(df: pd.DataFrame | None) -> pd.DataFrame:
    if df is None or df.empty:
        return pd.DataFrame(columns=T3_COLUMNS)

    out = df.copy()
    if INVESTED_THIS_YEAR_COL not in out.columns:
        matched_year_col = next(
            (c for c in out.columns if str(c).startswith("Invested in ")),
            None,
        )
        out[INVESTED_THIS_YEAR_COL] = out[matched_year_col] if matched_year_col else 0.0

    for col in T3_COLUMNS:
        if col not in out.columns:
            if col == INVESTED_THIS_YEAR_COL:
                out[col] = 0.0
            elif col == "Updated On":
                out[col] = date.today()
            else:
                out[col] = ""

    out = out[T3_COLUMNS].reset_index(drop=True)
    out["Investment Type"] = out["Investment Type"].fillna("").astype(str)
    out["Frequency"] = out["Frequency"].fillna("Monthly").astype(str)
    out[INVESTED_THIS_YEAR_COL] = (
        pd.to_numeric(out[INVESTED_THIS_YEAR_COL], errors="coerce").fillna(0.0).astype(float)
    )
    out["Updated On"] = pd.to_datetime(out["Updated On"], errors="coerce").dt.date
    out["Updated On"] = out["Updated On"].fillna(date.today())
    return out


def _default_t1_df() -> pd.DataFrame:
    return _normalize_t1_df(
        pd.DataFrame(
            [
                {
                    "S.No.": 1,
                    "Bucket": "Long Term",
                    "Goal": "Retirement",
                    "Category": "Equity / Pension",
                    "Person": "Self",
                    "Hold With": "MF",
                    "Begin Year": str(CURRENT_YEAR),
                    "Investment": "5000/- (Monthly)",
                    "Time Horizon": "Monthly",
                    "Expected Returns": "3CR+",
                    "Expected Pension": "25K+",
                    "Risk Factor": "Moderate",
                    "Current Value": 1000000.0,
                }
            ],
            columns=T1_COLUMNS,
        )
    )


def _default_t2_df() -> pd.DataFrame:
    return _normalize_t2_df(
        pd.DataFrame(
            [
                {
                    "Year": CURRENT_YEAR,
                    "Invested": 0.0,
                    "Cumulative": 0.0,
                    "Current Value": 0.0,
                }
            ],
            columns=T2_COLUMNS,
        ),
        compute_cumulative=False,
    )


def _default_t3_df() -> pd.DataFrame:
    return _normalize_t3_df(
        pd.DataFrame(
            [
                {
                    "Investment Type": "",
                    "Frequency": "Monthly",
                    INVESTED_THIS_YEAR_COL: 0.0,
                    "Updated On": date.today(),
                }
            ],
            columns=T3_COLUMNS,
        )
    )


def _apply_compact_portfolio_styles() -> None:
    st.markdown(
        """
        <style>
        .block-container {
            padding-top: 1.25rem !important;
            padding-bottom: 0.75rem !important;
            max-width: 100% !important;
        }

        .block-container > div:first-child {
            margin-top: 0 !important;
            padding-top: 0 !important;
        }

        .portfolio-top-header {
            font-size: 1.3rem;
            font-weight: 700;
            line-height: 1.45rem;
            margin: 0 0 0.25rem 0 !important;
            padding-top: 0.2rem !important;
        }

        div[data-testid="stTabs"] [data-baseweb="tab-list"] {
            margin-bottom: 0.2rem !important;
            gap: 0.5rem;
        }

        div[data-testid="stHorizontalBlock"] {
            align-items: center !important;
            margin-top: 0 !important;
            margin-bottom: 0.1rem !important;
            gap: 0.4rem !important;
        }

        div[data-testid="stExpander"] {
            margin-top: 0 !important;
            margin-bottom: 0.1rem !important;
        }

        div[data-testid="stButton"] > button,
        div[data-testid="stPopover"] > button {
            margin: 0 !important;
            height: 2.1rem;
            line-height: 1.2;
            white-space: nowrap;
        }

        div[data-testid="stCaptionContainer"],
        div[data-testid="stCaptionContainer"] p {
            margin-top: 0 !important;
            margin-bottom: 0.1rem !important;
            line-height: 1.25 !important;
        }

        div[data-testid="stToggle"] {
            margin-top: 0 !important;
            margin-bottom: 0 !important;
            padding-top: 0 !important;
        }

        .portfolio-fit-table {
            width: 100%;
            border-collapse: collapse;
            background: #ffffff;
            color: #0f172a;
            border: 1px solid #cbd5e1;
            border-radius: 6px;
        }

        .portfolio-fit-table--scroll {
            table-layout: auto;
            font-size: 0.9rem;
        }

        .portfolio-fit-table--scroll th,
        .portfolio-fit-table--scroll td {
            padding: 6px 8px;
            white-space: nowrap;
        }

        .portfolio-fit-table--fit {
            table-layout: fixed;
            font-size: 0.75rem;
            line-height: 1.25;
        }

        .portfolio-fit-table--fit th,
        .portfolio-fit-table--fit td {
            padding: 5px 4px;
            overflow-wrap: anywhere;
            word-break: break-word;
            hyphens: auto;
        }
        </style>
        """,
        unsafe_allow_html=True,
    )


def _render_summary_bar(text: str) -> None:
    st.markdown(
        f"<div style='background-color: #f1f5f9; color: #0f172a; "
        f"border-left: 5px solid #2563eb; padding: 6px 12px; "
        f"border-radius: 6px; font-weight: 600; margin: 4px 0 6px 0; text-align: center;'>"
        f"{text}</div>",
        unsafe_allow_html=True,
    )


def _reset_t1_category_filter(state_key: str) -> None:
    st.session_state[state_key] = ALL_CATEGORIES_LABEL


def _filter_t1_by_category(df: pd.DataFrame, selected_category: str) -> pd.DataFrame:
    if df.empty or selected_category == ALL_CATEGORIES_LABEL:
        return df
    if selected_category == UNCATEGORIZED_LABEL:
        return df[df["Category"].str.strip() == ""]
    return df[df["Category"] == selected_category]


def _render_t1_category_details_in_popover(
    full_df: pd.DataFrame, filtered_df: pd.DataFrame, selected_category: str
) -> None:
    total_val_all = float(full_df["Current Value"].sum()) if not full_df.empty else 0.0
    cat_inv = (
        sum(_parse_numeric_from_string(v) for v in filtered_df["Investment"])
        if not filtered_df.empty
        else 0.0
    )
    cat_val = float(filtered_df["Current Value"].sum()) if not filtered_df.empty else 0.0
    entry_count = len(filtered_df)
    share_pct = (cat_val / total_val_all * 100.0) if total_val_all > 0 else 0.0

    st.markdown(f"**Category Details — {selected_category}**")
    m1, m2 = st.columns(2)
    m1.metric("Investment", f"{cat_inv:,.2f}")
    m2.metric("Current Value", f"{cat_val:,.2f}")

    m3, m4 = st.columns(2)
    m3.metric("Entries", f"{entry_count}")
    m4.metric("Value Share", f"{share_pct:.1f}%")


def _render_centered_html_table(
    df: pd.DataFrame,
    columns: list[str],
    *,
    num_cols: set[str] | None = None,
    int_cols: set[str] | None = None,
    empty_message: str = "No rows yet.",
    table_key: str | None = None,
) -> None:
    """Render a centered HTML table with Fit to Width aligned at the bottom right."""
    if df is None or df.empty:
        st.info(empty_message)
        return

    num_cols = num_cols or set()
    int_cols = int_cols or set()
    is_wide_table = len(columns) >= 8

    resolved_key = table_key or f"table_fit_{'_'.join(columns[:4])}_{len(columns)}"
    if resolved_key not in st.session_state:
        st.session_state[resolved_key] = is_wide_table

    fit_to_width = bool(st.session_state[resolved_key]) if is_wide_table else False

    table_variant = "portfolio-fit-table--fit" if fit_to_width else "portfolio-fit-table--scroll"
    wrapper_overflow = "overflow-x:hidden;" if fit_to_width else "overflow-x:auto;"

    headers_html = "".join(
        f"<th style='border-bottom:1px solid #cbd5e1; text-align:center; vertical-align:middle;"
        f"{f' width:{T1_COL_WIDTHS[col]};' if fit_to_width and col in T1_COL_WIDTHS else ''}'>{col}</th>"
        for col in columns
    )

    rows_html = []
    for _, row in df.iterrows():
        cells = []
        for col in columns:
            val = row[col]
            if pd.isna(val) or val is None:
                cell_str = ""
            elif col in int_cols:
                cell_str = str(int(val))
            elif col in num_cols:
                cell_str = f"{float(val):,.2f}"
            elif hasattr(val, "isoformat"):
                cell_str = val.isoformat()
            else:
                cell_str = str(val)

            weight = "600" if col in ("S.No.", "Year", "Investment Type") else "400"
            cells.append(
                f"<td style='border-bottom:1px solid #e2e8f0; "
                f"text-align:center; vertical-align:middle; font-weight:{weight};'>{cell_str}</td>"
            )
        rows_html.append(f"<tr>{''.join(cells)}</tr>")

    table_html = (
        f"<div style='width:100%; {wrapper_overflow} margin: 2px 0 4px 0;'>"
        f"<table class='portfolio-fit-table {table_variant}'>"
        f"<thead><tr style='background:#f1f5f9;'>{headers_html}</tr></thead>"
        f"<tbody>{''.join(rows_html)}</tbody>"
        "</table></div>"
    )
    st.markdown(table_html, unsafe_allow_html=True)

    if is_wide_table:
        _, toggle_col = st.columns([15.8, 2.2], vertical_alignment="center", gap="small")
        with toggle_col:
            st.toggle(
                "Fit to Width",
                key=resolved_key,
                help="On: fit all columns inside display width. Off: allow horizontal scrolling.",
            )


def _render_yearly_status_chart(df: pd.DataFrame) -> None:
    """Render a styled line chart with tinted background comparing Invested, Cumulative, and Current Value."""
    if df is None or df.empty:
        st.info("Add yearly rows to display the line diagram.")
        return

    chart_df = (
        df.dropna(subset=["Year"])
        .sort_values("Year", ascending=True)
        .reset_index(drop=True)
    )
    if chart_df.empty:
        st.info("Enter a Year on at least one row to plot the line diagram.")
        return

    years = chart_df["Year"].astype(int).tolist()

    try:
        import plotly.graph_objects as go

        fig = go.Figure()
        for series_name, color in YEARLY_LINE_COLORS.items():
            fig.add_trace(
                go.Scatter(
                    x=years,
                    y=chart_df[series_name].astype(float).tolist(),
                    mode="lines+markers",
                    name=series_name,
                    line={"color": color, "width": 3},
                    marker={
                        "size": 8,
                        "color": color,
                        "line": {"color": "#ffffff", "width": 1.5},
                    },
                    hovertemplate=f"<b>%{{x}}</b><br>{series_name}: %{{y:,.2f}}<extra></extra>",
                )
            )

        fig.update_layout(
            title={
                "text": "Yearly Investment vs. Cumulative vs. Current Value",
                "font": {"color": CHART_TEXT_COLOR, "size": 16},
            },
            paper_bgcolor=CHART_OUTER_BG,
            plot_bgcolor=CHART_PLOT_BG,
            font={"color": CHART_TEXT_COLOR},
            xaxis={
                "title": {"text": "Year", "font": {"color": CHART_TEXT_COLOR, "size": 12}},
                "tickfont": {"color": CHART_TEXT_COLOR},
                "type": "category",
                "gridcolor": CHART_GRID_COLOR,
                "linecolor": CHART_AXIS_COLOR,
            },
            yaxis={
                "title": {"text": "Amount", "font": {"color": CHART_TEXT_COLOR, "size": 12}},
                "tickfont": {"color": CHART_TEXT_COLOR},
                "gridcolor": CHART_GRID_COLOR,
                "linecolor": CHART_AXIS_COLOR,
                "separatethousands": True,
            },
            legend={
                "font": {"color": CHART_TEXT_COLOR, "size": 12},
                "bgcolor": CHART_PLOT_BG,
                "bordercolor": CHART_AXIS_COLOR,
                "borderwidth": 1,
                "orientation": "h",
                "yanchor": "bottom",
                "y": 1.02,
                "xanchor": "right",
                "x": 1,
            },
            margin={"l": 52, "r": 24, "t": 56, "b": 40},
            height=350,
        )
        st.plotly_chart(fig, width="stretch")
    except ImportError:
        import matplotlib.pyplot as plt

        fig, ax = plt.subplots(figsize=(9, 3.8))
        fig.patch.set_facecolor(CHART_OUTER_BG)
        ax.set_facecolor(CHART_PLOT_BG)

        for series_name, color in YEARLY_LINE_COLORS.items():
            ax.plot(
                years,
                chart_df[series_name].astype(float).tolist(),
                marker="o",
                linewidth=2.5,
                color=color,
                label=series_name,
            )

        ax.set_title(
            "Yearly Investment vs. Cumulative vs. Current Value",
            color=CHART_TEXT_COLOR,
            fontsize=13,
            fontweight="bold",
            pad=10,
        )
        ax.set_xlabel("Year", color=CHART_TEXT_COLOR, fontsize=11)
        ax.set_ylabel("Amount", color=CHART_TEXT_COLOR, fontsize=11)
        ax.tick_params(colors=CHART_TEXT_COLOR)
        ax.set_xticks(years)
        ax.grid(True, linestyle="--", alpha=0.8, color=CHART_GRID_COLOR)
        for spine in ax.spines.values():
            spine.set_color(CHART_AXIS_COLOR)

        legend = ax.legend(frameon=True, facecolor=CHART_PLOT_BG, edgecolor=CHART_AXIS_COLOR)
        for text in legend.get_texts():
            text.set_color(CHART_TEXT_COLOR)

        fig.tight_layout()
        st.pyplot(fig, width="stretch")
        plt.close(fig)


def init_portfolio_state(
    key_prefix: str = "portfolio",
    db_path: str | Path = None,
) -> None:
    t1_key = f"{key_prefix}_t1_df"
    t2_key = f"{key_prefix}_t2_df"
    t3_key = f"{key_prefix}_t3_df"

    if all(k in st.session_state for k in (t1_key, t2_key, t3_key)):
        return

    conn = _get_conn(db_path)
    try:
        loaded_t1 = _load_df_from_sqlite(conn, f"{key_prefix}_financial_status")
        loaded_t2 = _load_df_from_sqlite(conn, f"{key_prefix}_yearly_status")
        loaded_t3 = _load_df_from_sqlite(conn, f"{key_prefix}_current_year_status")
    finally:
        conn.close()

    st.session_state[t1_key] = (
        _normalize_t1_df(loaded_t1) if loaded_t1 is not None else _default_t1_df()
    )
    st.session_state[t2_key] = (
        _normalize_t2_df(loaded_t2, compute_cumulative=False)
        if loaded_t2 is not None
        else _default_t2_df()
    )
    st.session_state[t3_key] = (
        _normalize_t3_df(loaded_t3) if loaded_t3 is not None else _default_t3_df()
    )


def render_portfolio_tab(
    key_prefix: str = "portfolio",
    db_path: str | Path = None,
) -> None:
    """Render Portfolio Summary with Financial Status, Yearly Status, and This Year Investment tabs."""
    init_portfolio_state(key_prefix=key_prefix, db_path=db_path)
    _apply_compact_portfolio_styles()

    t1_key = f"{key_prefix}_t1_df"
    t2_key = f"{key_prefix}_t2_df"
    t3_key = f"{key_prefix}_t3_df"

    st.markdown(
        "<div class='portfolio-top-header'>Portfolio Summary</div>",
        unsafe_allow_html=True,
    )

    tab_fin, tab_yr, tab_cur = st.tabs(
        [
            "Financial Status",
            "Yearly Status",
            "This Year Investment",
        ]
    )

    with tab_fin:
        norm_t1 = _normalize_t1_df(st.session_state[t1_key])
        categories = [c for c in norm_t1["Category"].unique().tolist() if str(c).strip()]
        has_uncat = not norm_t1.empty and (norm_t1["Category"].str.strip() == "").any()
        filter_options = [ALL_CATEGORIES_LABEL, *categories]
        if has_uncat:
            filter_options.append(UNCATEGORIZED_LABEL)

        cat_filter_key = f"{key_prefix}_t1_category_filter"
        if st.session_state.get(cat_filter_key) not in filter_options:
            st.session_state[cat_filter_key] = ALL_CATEGORIES_LABEL

        selected_cat = st.session_state[cat_filter_key]
        filtered_t1 = _filter_t1_by_category(norm_t1, selected_cat).reset_index(drop=True)

        action_col, pop_col = st.columns([7.8, 2.2], vertical_alignment="top", gap="small")

        with action_col:
            with st.expander("Add / Update Financial Row", expanded=False):
                row_options = ["New Row"] + [
                    f"#{int(r['S.No.'])} — {r['Goal'] or r['Category'] or 'Item'}"
                    for _, r in norm_t1.iterrows()
                ]
                selected_t1_opt = st.selectbox(
                    "Select Row to Edit or Add New",
                    options=row_options,
                    key=f"{key_prefix}_t1_sel",
                )
                default_row = (
                    norm_t1.iloc[row_options.index(selected_t1_opt) - 1]
                    if selected_t1_opt != "New Row"
                    else None
                )

                with st.form(key=f"{key_prefix}_t1_form", clear_on_submit=False):
                    f1, f2, f3, f4 = st.columns(4)
                    with f1:
                        bucket_val = st.text_input(
                            "Bucket",
                            value=(
                                str(default_row["Bucket"])
                                if default_row is not None
                                else "Long Term"
                            ),
                        )
                    with f2:
                        goal_val = st.text_input(
                            "Goal",
                            value=str(default_row["Goal"]) if default_row is not None else "",
                        )
                    with f3:
                        cat_val = st.text_input(
                            "Category",
                            value=str(default_row["Category"]) if default_row is not None else "",
                        )
                    with f4:
                        person_val = st.text_input(
                            "Person",
                            value=str(default_row["Person"]) if default_row is not None else "Self",
                        )

                    f5, f6, f7, f8 = st.columns(4)
                    with f5:
                        hold_val = st.text_input(
                            "Hold With",
                            value=str(default_row["Hold With"]) if default_row is not None else "",
                        )
                    with f6:
                        begin_yr_val = st.text_input(
                            "Begin Year",
                            value=(
                                str(default_row["Begin Year"])
                                if default_row is not None
                                else str(CURRENT_YEAR)
                            ),
                        )
                    with f7:
                        inv_val = st.text_input(
                            "Investment",
                            value=(
                                str(default_row["Investment"])
                                if default_row is not None
                                else ""
                            ),
                        )
                    with f8:
                        time_val = st.text_input(
                            "Time Horizon",
                            value=(
                                str(default_row["Time Horizon"])
                                if default_row is not None
                                else "Monthly"
                            ),
                        )

                    f9, f10, f11, f12 = st.columns(4)
                    with f9:
                        ret_val = st.text_input(
                            "Expected Returns",
                            value=(
                                str(default_row["Expected Returns"])
                                if default_row is not None
                                else ""
                            ),
                        )
                    with f10:
                        pen_val = st.text_input(
                            "Expected Pension",
                            value=(
                                str(default_row["Expected Pension"])
                                if default_row is not None
                                else ""
                            ),
                        )
                    with f11:
                        default_risk = (
                            str(default_row["Risk Factor"])
                            if default_row is not None
                            and str(default_row["Risk Factor"]) in RISK_OPTIONS
                            else "Moderate"
                        )
                        risk_val = st.selectbox(
                            "Risk Factor",
                            options=RISK_OPTIONS,
                            index=RISK_OPTIONS.index(default_risk),
                        )
                    with f12:
                        cur_val = st.number_input(
                            "Current Value",
                            min_value=0.0,
                            value=(
                                float(default_row["Current Value"])
                                if default_row is not None
                                else 0.0
                            ),
                            step=0.01,
                            format="%.2f",
                        )

                    sub_t1 = st.form_submit_button("Save Financial Row")

                if sub_t1:
                    updated_t1 = norm_t1.copy()
                    record = {
                        "S.No.": len(updated_t1) + 1,
                        "Bucket": str(bucket_val).strip(),
                        "Goal": str(goal_val).strip(),
                        "Category": str(cat_val).strip(),
                        "Person": str(person_val).strip(),
                        "Hold With": str(hold_val).strip(),
                        "Begin Year": str(begin_yr_val).strip(),
                        "Investment": str(inv_val).strip(),
                        "Time Horizon": str(time_val).strip(),
                        "Expected Returns": str(ret_val).strip(),
                        "Expected Pension": str(pen_val).strip(),
                        "Risk Factor": str(risk_val),
                        "Current Value": float(cur_val),
                    }
                    if selected_t1_opt == "New Row":
                        updated_t1 = pd.concat(
                            [updated_t1, pd.DataFrame([record], columns=T1_COLUMNS)],
                            ignore_index=True,
                        )
                    else:
                        idx = row_options.index(selected_t1_opt) - 1
                        for k, v in record.items():
                            updated_t1.loc[idx, k] = v
                    normalized_t1 = _normalize_t1_df(updated_t1)
                    st.session_state[t1_key] = normalized_t1
                    _persist_table(key_prefix, "financial_status", normalized_t1, db_path)
                    st.rerun()

                if not norm_t1.empty:
                    del_idx = st.selectbox(
                        "Delete Row",
                        options=list(range(len(norm_t1))),
                        format_func=lambda i: (
                            f"#{int(norm_t1.loc[i, 'S.No.'])} — "
                            f"{norm_t1.loc[i, 'Goal'] or norm_t1.loc[i, 'Category'] or 'Row'}"
                        ),
                        key=f"{key_prefix}_t1_del_sel",
                    )
                    if st.button(
                        "Delete Selected Financial Row",
                        key=f"{key_prefix}_t1_del_btn",
                        width="stretch",
                    ):
                        normalized_t1 = _normalize_t1_df(
                            norm_t1.drop(index=del_idx).reset_index(drop=True)
                        )
                        st.session_state[t1_key] = normalized_t1
                        _persist_table(key_prefix, "financial_status", normalized_t1, db_path)
                        st.rerun()

        with pop_col:
            pop_label = (
                "Category Filter"
                if selected_cat == ALL_CATEGORIES_LABEL
                else f"Filter: {selected_cat}"
            )
            with st.popover(pop_label, use_container_width=True):
                st.selectbox("Category", options=filter_options, key=cat_filter_key)
                active_cat = st.session_state[cat_filter_key]
                active_df = _filter_t1_by_category(norm_t1, active_cat).reset_index(drop=True)
                st.divider()
                _render_t1_category_details_in_popover(norm_t1, active_df, active_cat)
                if active_cat != ALL_CATEGORIES_LABEL:
                    st.divider()
                    st.button(
                        "Show All Categories",
                        key=f"{key_prefix}_t1_reset_cat_btn",
                        use_container_width=True,
                        on_click=_reset_t1_category_filter,
                        args=(cat_filter_key,),
                    )

        selected_cat = st.session_state[cat_filter_key]
        filtered_t1 = _filter_t1_by_category(norm_t1, selected_cat).reset_index(drop=True)

        _render_centered_html_table(
            filtered_t1,
            T1_COLUMNS,
            int_cols={"S.No."},
            num_cols={"Current Value"},
            empty_message="No matching financial rows. Use 'Add / Update Financial Row' above or reset the category filter.",
            table_key=f"{key_prefix}_t1_fit_toggle",
        )

    with tab_yr:
        norm_t2 = _sort_t2_ascending(
            _normalize_t2_df(st.session_state[t2_key], compute_cumulative=False)
        )

        with st.expander("Add / Update Year Row & Cumulative", expanded=False):
            t2_options = ["New Year"] + [
                f"Year {int(r['Year'])}" if pd.notna(r["Year"]) else f"Row #{i + 1}"
                for i, r in norm_t2.iterrows()
            ]
            selected_t2_opt = st.selectbox(
                "Select Year to Edit or Add New",
                options=t2_options,
                key=f"{key_prefix}_t2_sel",
            )
            default_t2 = (
                norm_t2.iloc[t2_options.index(selected_t2_opt) - 1]
                if selected_t2_opt != "New Year"
                else None
            )

            default_yr = (
                int(default_t2["Year"])
                if default_t2 is not None and pd.notna(default_t2["Year"])
                else CURRENT_YEAR
            )
            default_inv = float(default_t2["Invested"]) if default_t2 is not None else 0.0
            default_cum = float(default_t2["Cumulative"]) if default_t2 is not None else 0.0
            default_cur_yr = float(default_t2["Current Value"]) if default_t2 is not None else 0.0

            with st.form(key=f"{key_prefix}_t2_form", clear_on_submit=False):
                c1, c2, c3, c4 = st.columns(4)
                with c1:
                    yr_input = st.number_input(
                        "Year", min_value=1970, max_value=2100, value=default_yr, step=1
                    )
                with c2:
                    inv_input = st.number_input(
                        "Invested", min_value=0.0, value=default_inv, step=0.01, format="%.2f"
                    )
                with c3:
                    cum_input = st.number_input(
                        "Cumulative", min_value=0.0, value=default_cum, step=0.01, format="%.2f"
                    )
                with c4:
                    val_input = st.number_input(
                        "Current Value",
                        min_value=0.0,
                        value=default_cur_yr,
                        step=0.01,
                        format="%.2f",
                    )
                submitted = st.form_submit_button("Save Year Row")

            if submitted:
                updated_df = norm_t2.copy()
                new_row = {
                    "Year": int(yr_input),
                    "Invested": float(inv_input),
                    "Cumulative": float(cum_input),
                    "Current Value": float(val_input),
                }
                if selected_t2_opt != "New Year":
                    edit_idx = t2_options.index(selected_t2_opt) - 1
                    for col_name, col_val in new_row.items():
                        updated_df.loc[edit_idx, col_name] = col_val
                else:
                    match_mask = updated_df["Year"] == int(yr_input)
                    if match_mask.any():
                        for col_name, col_val in new_row.items():
                            updated_df.loc[match_mask, col_name] = col_val
                    else:
                        updated_df = pd.concat(
                            [updated_df, pd.DataFrame([new_row], columns=T2_COLUMNS)],
                            ignore_index=True,
                        )
                normalized_t2 = _sort_t2_ascending(
                    _normalize_t2_df(updated_df, compute_cumulative=False)
                )
                st.session_state[t2_key] = normalized_t2
                _persist_table(key_prefix, "yearly_status", normalized_t2, db_path)
                st.rerun()

            if not norm_t2.empty:
                del_yr_idx = st.selectbox(
                    "Delete Year Row",
                    options=list(range(len(norm_t2))),
                    format_func=lambda i: (
                        f"Year {int(norm_t2.loc[i, 'Year'])}"
                        if pd.notna(norm_t2.loc[i, "Year"])
                        else f"Row #{i + 1}"
                    ),
                    key=f"{key_prefix}_t2_del_sel",
                )
                if st.button(
                    "Delete Selected Year Row",
                    key=f"{key_prefix}_t2_del_btn",
                    width="stretch",
                ):
                    normalized_t2 = _sort_t2_ascending(
                        _normalize_t2_df(
                            norm_t2.drop(index=del_yr_idx).reset_index(drop=True),
                            compute_cumulative=False,
                        )
                    )
                    st.session_state[t2_key] = normalized_t2
                    _persist_table(key_prefix, "yearly_status", normalized_t2, db_path)
                    st.rerun()

        _render_centered_html_table(
            norm_t2,
            T2_COLUMNS,
            int_cols={"Year"},
            num_cols={"Invested", "Cumulative", "Current Value"},
            empty_message="No yearly rows yet. Expand 'Add / Update Year Row & Cumulative' above to add one.",
            table_key=f"{key_prefix}_t2_fit_toggle",
        )
        _render_yearly_status_chart(norm_t2)

    with tab_cur:
        norm_t3 = _normalize_t3_df(st.session_state[t3_key])
        total_this_yr = (
            float(norm_t3[INVESTED_THIS_YEAR_COL].sum()) if not norm_t3.empty else 0.0
        )
        _render_summary_bar(f"{INVESTED_THIS_YEAR_COL}: {total_this_yr:,.2f}")

        with st.expander("Add / Update Investment Entry", expanded=False):
            t3_options = ["New Entry"] + [
                f"#{i + 1} — {r['Investment Type'] or 'Item'}"
                for i, r in norm_t3.iterrows()
            ]
            selected_t3_opt = st.selectbox(
                "Select Entry to Edit or Add New",
                options=t3_options,
                key=f"{key_prefix}_t3_sel",
            )
            default_t3 = (
                norm_t3.iloc[t3_options.index(selected_t3_opt) - 1]
                if selected_t3_opt != "New Entry"
                else None
            )

            with st.form(key=f"{key_prefix}_t3_form", clear_on_submit=False):
                d1, d2, d3, d4 = st.columns(4)
                with d1:
                    inv_type_val = st.text_input(
                        "Investment Type",
                        value=(
                            str(default_t3["Investment Type"])
                            if default_t3 is not None
                            else ""
                        ),
                    )
                with d2:
                    default_freq = (
                        str(default_t3["Frequency"])
                        if default_t3 is not None
                        and str(default_t3["Frequency"]) in FREQUENCY_OPTIONS
                        else "Monthly"
                    )
                    freq_val = st.selectbox(
                        "Frequency",
                        options=FREQUENCY_OPTIONS,
                        index=FREQUENCY_OPTIONS.index(default_freq),
                    )
                with d3:
                    yr_amt_val = st.number_input(
                        INVESTED_THIS_YEAR_COL,
                        min_value=0.0,
                        value=(
                            float(default_t3[INVESTED_THIS_YEAR_COL])
                            if default_t3 is not None
                            else 0.0
                        ),
                        step=0.01,
                        format="%.2f",
                    )
                with d4:
                    upd_on_val = st.date_input(
                        "Updated On",
                        value=(
                            default_t3["Updated On"]
                            if default_t3 is not None
                            else date.today()
                        ),
                    )

                sub_t3 = st.form_submit_button("Save Investment Entry")

            if sub_t3:
                updated_t3 = norm_t3.copy()
                new_t3_row = {
                    "Investment Type": str(inv_type_val).strip(),
                    "Frequency": str(freq_val),
                    INVESTED_THIS_YEAR_COL: float(yr_amt_val),
                    "Updated On": upd_on_val,
                }
                if selected_t3_opt == "New Entry":
                    updated_t3 = pd.concat(
                        [updated_t3, pd.DataFrame([new_t3_row], columns=T3_COLUMNS)],
                        ignore_index=True,
                    )
                else:
                    idx = t3_options.index(selected_t3_opt) - 1
                    for k, v in new_t3_row.items():
                        updated_t3.loc[idx, k] = v
                normalized_t3 = _normalize_t3_df(updated_t3)
                st.session_state[t3_key] = normalized_t3
                _persist_table(key_prefix, "current_year_status", normalized_t3, db_path)
                st.rerun()

            if not norm_t3.empty:
                del_t3_idx = st.selectbox(
                    "Delete Investment Entry",
                    options=list(range(len(norm_t3))),
                    format_func=lambda i: (
                        f"#{i + 1} — {norm_t3.loc[i, 'Investment Type'] or 'Item'}"
                    ),
                    key=f"{key_prefix}_t3_del_sel",
                )
                if st.button(
                    "Delete Selected Investment Entry",
                    key=f"{key_prefix}_t3_del_btn",
                    width="stretch",
                ):
                    normalized_t3 = _normalize_t3_df(
                        norm_t3.drop(index=del_t3_idx).reset_index(drop=True)
                    )
                    st.session_state[t3_key] = normalized_t3
                    _persist_table(key_prefix, "current_year_status", normalized_t3, db_path)
                    st.rerun()

        _render_centered_html_table(
            norm_t3,
            T3_COLUMNS,
            num_cols={INVESTED_THIS_YEAR_COL},
            empty_message="No entries yet for this year. Expand 'Add / Update Investment Entry' above to add one.",
            table_key=f"{key_prefix}_t3_fit_toggle",
        )