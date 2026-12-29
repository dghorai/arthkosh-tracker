# -*- coding: utf-8 -*-
from __future__ import annotations

from datetime import date
import re
import sqlite3

import pandas as pd
import streamlit as st


_TABLE_NAME_RE = re.compile(r"^[a-z][a-z0-9_]{1,62}$")

STATUS_CATEGORIES: set[str] = {"PPF", "SSY", "NPS", "APY"}

MONTH_COLS: list[tuple[int, str]] = [
    (1, "January"),
    (2, "February"),
    (3, "March"),
    (4, "April"),
    (5, "May"),
    (6, "June"),
    (7, "July"),
    (8, "August"),
    (9, "September"),
    (10, "October"),
    (11, "November"),
    (12, "December"),
]

STATUS_TABLE_COLUMNS: list[str] = [
    "Year",
    *[m_name for _, m_name in MONTH_COLS],
    "Total Deposit",
    "Interest Credit",
    "Year Count",
]

DEFAULT_TAB_CONFIGS: list[tuple[str, str, str, bool]] = [
    ("PPF", "PPF", "e.g., SBI PPF Account", False),
    ("SSY", "SSY", "e.g., Second Child SSY", False),
    ("NPS", "NPS", "e.g., Person 1 (Tier I)", False),
    ("APY", "APY", "e.g., Spouse APY", False),
    ("Real Estate", "Real Estate", "e.g., Commercial Property Ledger", False),
    ("Term Insurance", "Insurance (Term / Health)", "e.g., Family Term & Health Policies", False),
    ("Mutual Fund SIP", "Mutual Fund (SIP)", "e.g., Goal-Based SIPs", False),
    ("ETF / Stock", "ETF / Stock", "e.g., US Brokerage Account", False),
]

DEFAULT_CATEGORY_NAMES: set[str] = {cat for cat, _, _, _ in DEFAULT_TAB_CONFIGS}

DEFAULT_TABLES_BY_CATEGORY: dict[str, list[tuple[str, str]]] = {
    "PPF": [],
    "SSY": [],
    "NPS": [],
    "APY": [],
    "Real Estate": [],
    "Term Insurance": [],
    "Mutual Fund SIP": [],
    "ETF / Stock": [],
}

ALL_DEFAULT_TABLE_NAMES: set[str] = {
    tbl for tables in DEFAULT_TABLES_BY_CATEGORY.values() for tbl, _ in tables
}


def _apply_compact_investment_styles() -> None:
    st.markdown(
        """
        <style>
        .block-container {
            padding-top: 1.5rem !important;
            padding-bottom: 1.0rem !important;
        }

        .block-container > div:first-child {
            margin-top: 0 !important;
            padding-top: 0 !important;
        }

        .inv-top-header {
            font-size: 1.35rem;
            font-weight: 700;
            line-height: 1.5rem;
            margin: 0 0 0.35rem 0 !important;
            padding-top: 0.25rem !important;
        }

        div[data-testid="stTabs"] [data-baseweb="tab-list"] {
            margin-bottom: 0.35rem !important;
            gap: 0.45rem;
        }

        div[data-testid="stHorizontalBlock"] {
            align-items: center !important;
            margin-top: 0 !important;
            margin-bottom: 0.2rem !important;
            gap: 0.4rem !important;
        }

        div[data-testid="stExpander"] {
            margin-top: 0.15rem !important;
            margin-bottom: 0.35rem !important;
        }

        div[data-testid="stButton"] > button,
        div[data-testid="stFormSubmitButton"] > button {
            margin: 0 !important;
            height: 2.1rem;
            line-height: 1.2;
            white-space: nowrap;
            font-size: 0.85rem;
            padding-left: 0.45rem;
            padding-right: 0.45rem;
        }

        div[data-testid="stMetric"] {
            padding-top: 0.1rem !important;
            padding-bottom: 0.1rem !important;
        }
        </style>
        """,
        unsafe_allow_html=True,
    )


def _sanitize_table_name(raw_name: str) -> str:
    cleaned = re.sub(r"[^a-z0-9_]+", "_", raw_name.strip().lower()).strip("_")
    if not cleaned or not cleaned[0].isalpha():
        cleaned = f"custom_{cleaned}" if cleaned else "custom_tbl"
    cleaned = cleaned[:63]
    if not _TABLE_NAME_RE.match(cleaned):
        raise ValueError(f"Invalid table name generated from: {raw_name!r}")
    return cleaned


def get_connection(db_path: str) -> sqlite3.Connection:
    conn = sqlite3.connect(db_path, check_same_thread=False)
    conn.row_factory = sqlite3.Row
    return conn


def _validate_table_name(table_name: str) -> None:
    if not _TABLE_NAME_RE.match(table_name):
        raise ValueError(f"Unsafe table name: {table_name}")


def _migrate_term_insurance_table(conn: sqlite3.Connection, table_name: str) -> None:
    """Ensure Term Insurance table uses `premium_date` without `sum_assured` or a blocking `start_date` column."""
    _validate_table_name(table_name)
    info = conn.execute(f"PRAGMA table_info({table_name})").fetchall()
    if not info:
        return

    cols = [r["name"] for r in info]
    if "policy_type" not in cols:
        conn.execute(
            f"ALTER TABLE {table_name} ADD COLUMN policy_type TEXT DEFAULT 'Term Life'"
        )
        cols.append("policy_type")

    if "premium_date" not in cols:
        conn.execute(f"ALTER TABLE {table_name} ADD COLUMN premium_date TEXT")
        cols.append("premium_date")
        if "start_date" in cols:
            conn.execute(
                f"UPDATE {table_name} SET premium_date = start_date WHERE premium_date IS NULL"
            )

    if "start_date" in cols or "sum_assured" in cols:
        default_date = date.today().isoformat()
        prem_expr = (
            f"COALESCE(premium_date, start_date, '{default_date}')"
            if "start_date" in cols
            else f"COALESCE(premium_date, '{default_date}')"
        )
        conn.execute(f"UPDATE {table_name} SET premium_date = {prem_expr}")
        staging = f"{table_name}__new"
        conn.execute(
            f"""
            CREATE TABLE {staging} (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                policy_type TEXT DEFAULT 'Term Life',
                insurer TEXT NOT NULL,
                policy_number TEXT,
                insured_person TEXT,
                premium_amount REAL NOT NULL,
                payment_freq TEXT DEFAULT 'Annual',
                premium_date TEXT NOT NULL,
                maturity_date TEXT,
                notes TEXT
            )
            """
        )
        conn.execute(
            f"""
            INSERT INTO {staging} (
                id, policy_type, insurer, policy_number, insured_person,
                premium_amount, payment_freq, premium_date,
                maturity_date, notes
            )
            SELECT
                id,
                COALESCE(policy_type, 'Term Life'),
                insurer,
                policy_number,
                insured_person,
                premium_amount,
                COALESCE(payment_freq, 'Annual'),
                {prem_expr},
                maturity_date,
                notes
            FROM {table_name}
            """
        )
        conn.execute(f"DROP TABLE {table_name}")
        conn.execute(f"ALTER TABLE {staging} RENAME TO {table_name}")


def _create_category_table(conn: sqlite3.Connection, category: str, table_name: str) -> None:
    _validate_table_name(table_name)

    if category == "PPF":
        ddl = f"""
        CREATE TABLE IF NOT EXISTS {table_name} (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            account_number TEXT,
            bank_or_post_office TEXT,
            txn_date TEXT NOT NULL,
            amount REAL NOT NULL,
            interest_rate REAL DEFAULT 7.1,
            maturity_year INTEGER,
            notes TEXT
        )
        """
    elif category == "SSY":
        ddl = f"""
        CREATE TABLE IF NOT EXISTS {table_name} (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            account_number TEXT,
            beneficiary_name TEXT,
            txn_date TEXT NOT NULL,
            amount REAL NOT NULL,
            interest_rate REAL DEFAULT 8.2,
            opening_year INTEGER,
            notes TEXT
        )
        """
    elif category == "NPS":
        ddl = f"""
        CREATE TABLE IF NOT EXISTS {table_name} (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            account_holder TEXT,
            pran_number TEXT,
            fund_manager TEXT,
            txn_date TEXT NOT NULL,
            amount REAL NOT NULL,
            notes TEXT
        )
        """
    elif category == "APY":
        ddl = f"""
        CREATE TABLE IF NOT EXISTS {table_name} (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            pran_or_account TEXT,
            target_pension REAL DEFAULT 5000.0,
            contribution_freq TEXT DEFAULT 'Monthly',
            txn_date TEXT NOT NULL,
            amount REAL NOT NULL,
            notes TEXT
        )
        """
    elif category == "Real Estate":
        ddl = f"""
        CREATE TABLE IF NOT EXISTS {table_name} (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            property_name TEXT NOT NULL,
            property_type TEXT,
            location TEXT,
            purchase_date TEXT NOT NULL,
            purchase_price REAL NOT NULL,
            current_value REAL,
            stamp_duty_reg REAL DEFAULT 0.0,
            monthly_rent REAL DEFAULT 0.0,
            notes TEXT
        )
        """
    elif category == "Term Insurance":
        ddl = f"""
        CREATE TABLE IF NOT EXISTS {table_name} (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            policy_type TEXT DEFAULT 'Term Life',
            insurer TEXT NOT NULL,
            policy_number TEXT,
            insured_person TEXT,
            premium_amount REAL NOT NULL,
            payment_freq TEXT DEFAULT 'Annual',
            premium_date TEXT NOT NULL,
            maturity_date TEXT,
            notes TEXT
        )
        """
    elif category == "Mutual Fund SIP":
        ddl = f"""
        CREATE TABLE IF NOT EXISTS {table_name} (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            scheme_name TEXT NOT NULL,
            folio_number TEXT,
            category TEXT,
            sip_date TEXT NOT NULL,
            sip_amount REAL NOT NULL,
            nav REAL,
            units REAL,
            step_up_pct REAL DEFAULT 0.0,
            notes TEXT
        )
        """
    elif category == "ETF / Stock":
        ddl = f"""
        CREATE TABLE IF NOT EXISTS {table_name} (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            ticker TEXT NOT NULL,
            asset_type TEXT DEFAULT 'Stock',
            exchange TEXT DEFAULT 'NSE',
            txn_type TEXT DEFAULT 'BUY',
            txn_date TEXT NOT NULL,
            quantity REAL NOT NULL,
            price_per_unit REAL NOT NULL,
            total_amount REAL NOT NULL,
            broker TEXT,
            notes TEXT
        )
        """
    else:
        ddl = f"""
        CREATE TABLE IF NOT EXISTS {table_name} (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            account_or_ref TEXT,
            holder_or_party TEXT,
            txn_date TEXT NOT NULL,
            amount REAL NOT NULL,
            secondary_metric REAL DEFAULT 0.0,
            notes TEXT
        )
        """

    conn.execute(ddl)

    if category == "Term Insurance":
        _migrate_term_insurance_table(conn, table_name)


def init_investment_tables(db_path: str) -> None:
    """Create default and dynamically registered investment tables in SQLite."""
    with get_connection(db_path) as conn:
        cursor = conn.cursor()
        cursor.execute(
            """
            CREATE TABLE IF NOT EXISTS investment_custom_categories (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                category_name TEXT NOT NULL UNIQUE,
                display_label TEXT NOT NULL,
                table_placeholder TEXT NOT NULL,
                has_status_table INTEGER NOT NULL DEFAULT 0,
                created_at TEXT NOT NULL
            )
            """
        )
        cat_cols = {
            r["name"]
            for r in cursor.execute("PRAGMA table_info(investment_custom_categories)").fetchall()
        }
        if "has_status_table" not in cat_cols:
            cursor.execute(
                "ALTER TABLE investment_custom_categories ADD COLUMN has_status_table INTEGER NOT NULL DEFAULT 0"
            )

        cursor.execute(
            """
            CREATE TABLE IF NOT EXISTS investment_custom_tables (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                category TEXT NOT NULL,
                table_name TEXT NOT NULL UNIQUE,
                display_label TEXT NOT NULL,
                created_at TEXT NOT NULL
            )
            """
        )

        cursor.execute(
            """
            DELETE FROM investment_custom_tables
            WHERE (category = 'PPF' AND table_name = 'ppf_records' AND display_label = 'Default PPF')
               OR (
                   category = 'NPS'
                   AND table_name IN (
                       'nps_person1_tier1_records',
                       'nps_person2_tier1_records',
                       'nps_person3_tier1_records'
                   )
               )
               OR (
                   category = 'Term Insurance'
                   AND table_name = 'term_insurance_records'
               )
            """
        )
        cursor.execute("DROP TABLE IF EXISTS term_insurance_records")

        ins_rows = cursor.execute(
            """
            SELECT id, table_name
            FROM investment_custom_tables
            WHERE category = 'Term Insurance'
            ORDER BY id ASC
            """
        ).fetchall()
        if len(ins_rows) > 1:
            for extra_row in ins_rows[1:]:
                extra_tbl = extra_row["table_name"]
                _validate_table_name(extra_tbl)
                cursor.execute(
                    "DELETE FROM investment_custom_tables WHERE id = ?",
                    (extra_row["id"],),
                )
                cursor.execute(f"DROP TABLE IF EXISTS {extra_tbl}")

        for category, tables in DEFAULT_TABLES_BY_CATEGORY.items():
            for tbl_name, label in tables:
                _create_category_table(conn, category, tbl_name)
                cursor.execute(
                    """
                    INSERT OR IGNORE INTO investment_custom_tables
                        (category, table_name, display_label, created_at)
                    VALUES (?, ?, ?, ?)
                    """,
                    (category, tbl_name, label, date.today().isoformat()),
                )

        rows = cursor.execute(
            "SELECT category, table_name FROM investment_custom_tables"
        ).fetchall()
        for row in rows:
            _create_category_table(conn, row["category"], row["table_name"])

        conn.commit()


def create_custom_category(
    db_path: str,
    display_label: str,
    table_placeholder: str = "",
    has_status_table: bool = False,
) -> tuple[bool, str]:
    """Register a user-defined investment category and create its initial table."""
    clean_label = display_label.strip()
    if not clean_label:
        return False, "Please enter a name for the custom investment category."

    reserved_lower = {cat.lower() for cat in DEFAULT_CATEGORY_NAMES}
    if clean_label.lower() in reserved_lower:
        return False, f"'{clean_label}' is already one of the default investment categories."

    placeholder = table_placeholder.strip() or f"e.g., {clean_label} Ledger"
    status_flag = 1 if has_status_table else 0

    with get_connection(db_path) as conn:
        existing = conn.execute(
            "SELECT id FROM investment_custom_categories WHERE lower(category_name) = lower(?)",
            (clean_label,),
        ).fetchone()
        if existing:
            return False, f"Custom category '{clean_label}' already exists."

        conn.execute(
            """
            INSERT INTO investment_custom_categories
                (category_name, display_label, table_placeholder, has_status_table, created_at)
            VALUES (?, ?, ?, ?, ?)
            """,
            (clean_label, clean_label, placeholder, status_flag, date.today().isoformat()),
        )
        conn.commit()

    ok, msg = register_custom_table(
        db_path=db_path,
        category=clean_label,
        display_label=f"Default {clean_label}",
    )
    if not ok:
        return False, msg
    mode_note = " with yearly status table" if has_status_table else ""
    return True, f"Created custom investment category '{clean_label}'{mode_note}."


def delete_custom_category(db_path: str, category_name: str) -> tuple[bool, str]:
    """Delete a single custom category tab and all SQLite tables belonging to it."""
    clean_cat = category_name.strip()
    if not clean_cat or clean_cat.lower() in {c.lower() for c in DEFAULT_CATEGORY_NAMES}:
        return False, "Default categories cannot be deleted."

    with get_connection(db_path) as conn:
        cat_row = conn.execute(
            "SELECT id, category_name FROM investment_custom_categories WHERE lower(category_name) = lower(?)",
            (clean_cat,),
        ).fetchone()
        if not cat_row:
            return False, f"Custom category '{clean_cat}' was not found."

        exact_name = cat_row["category_name"]
        tbl_rows = conn.execute(
            "SELECT table_name FROM investment_custom_tables WHERE lower(category) = lower(?)",
            (exact_name,),
        ).fetchall()

        for t_row in tbl_rows:
            tbl = t_row["table_name"]
            if tbl not in ALL_DEFAULT_TABLE_NAMES and _TABLE_NAME_RE.match(tbl):
                conn.execute(f"DROP TABLE IF EXISTS {tbl}")

        conn.execute(
            "DELETE FROM investment_custom_tables WHERE lower(category) = lower(?)",
            (exact_name,),
        )
        conn.execute(
            "DELETE FROM investment_custom_categories WHERE id = ?",
            (cat_row["id"],),
        )
        conn.commit()

    return True, f"Deleted custom category tab '{exact_name}' and its tables."


def reset_categories_to_default(db_path: str) -> tuple[bool, str]:
    """Remove all user-defined categories and custom tables, restoring default categories."""
    with get_connection(db_path) as conn:
        custom_cats = [
            r["category_name"]
            for r in conn.execute("SELECT category_name FROM investment_custom_categories").fetchall()
        ]
        custom_tbls = [
            r["table_name"]
            for r in conn.execute("SELECT table_name FROM investment_custom_tables").fetchall()
            if r["table_name"] not in ALL_DEFAULT_TABLE_NAMES
        ]

        for tbl in custom_tbls:
            if _TABLE_NAME_RE.match(tbl):
                conn.execute(f"DROP TABLE IF EXISTS {tbl}")

        conn.execute("DELETE FROM investment_custom_tables")
        conn.execute("DELETE FROM investment_custom_categories")
        conn.commit()

    init_investment_tables(db_path)
    return True, f"Reset to default categories (removed {len(custom_cats)} custom category/categories)."


def fetch_custom_categories(db_path: str) -> list[dict]:
    with get_connection(db_path) as conn:
        rows = conn.execute(
            """
            SELECT category_name, display_label, table_placeholder, has_status_table
            FROM investment_custom_categories
            ORDER BY id ASC
            """
        ).fetchall()
    return [dict(r) for r in rows]


def register_custom_table(
    db_path: str,
    category: str,
    display_label: str,
    custom_table_slug: str = "",
) -> tuple[bool, str]:
    clean_label = display_label.strip()
    if not clean_label:
        return False, "Please enter a label or account name for the new table."

    base_slug = custom_table_slug.strip() or f"{category}_{clean_label}_records"
    table_name = _sanitize_table_name(base_slug)

    with get_connection(db_path) as conn:
        existing = conn.execute(
            "SELECT table_name FROM investment_custom_tables WHERE table_name = ?",
            (table_name,),
        ).fetchone()
        if existing:
            return False, f"Table '{table_name}' already exists."

        _create_category_table(conn, category, table_name)
        conn.execute(
            """
            INSERT INTO investment_custom_tables
                (category, table_name, display_label, created_at)
            VALUES (?, ?, ?, ?)
            """,
            (category, table_name, clean_label, date.today().isoformat()),
        )
        conn.commit()

    return True, f"Created table '{table_name}' under {category}."


def delete_category_table(db_path: str, category: str, table_name: str) -> tuple[bool, str]:
    """Delete a category table entry and drop its SQLite table if safe."""
    _validate_table_name(table_name)
    clean_cat = category.strip()

    with get_connection(db_path) as conn:
        row = conn.execute(
            """
            SELECT id, category, display_label
            FROM investment_custom_tables
            WHERE table_name = ? AND lower(category) = lower(?)
            """,
            (table_name, clean_cat),
        ).fetchone()

        if not row:
            return False, f"Table '{table_name}' was not found under {clean_cat}."

        display_lbl = row["display_label"]
        conn.execute(
            "DELETE FROM investment_custom_tables WHERE id = ?",
            (row["id"],),
        )
        if table_name not in ALL_DEFAULT_TABLE_NAMES:
            conn.execute(f"DROP TABLE IF EXISTS {table_name}")
        conn.commit()

    return True, f"Deleted table '{display_lbl}' ({table_name}) from {clean_cat}."


def fetch_category_tables(db_path: str, category: str) -> list[dict]:
    with get_connection(db_path) as conn:
        rows = conn.execute(
            """
            SELECT table_name, display_label
            FROM investment_custom_tables
            WHERE category = ?
            ORDER BY id ASC
            """,
            (category,),
        ).fetchall()
    if rows:
        return [dict(r) for r in rows]
    return [
        {"table_name": tbl, "display_label": lbl}
        for tbl, lbl in DEFAULT_TABLES_BY_CATEGORY.get(category, [])
    ]


def insert_record(db_path: str, table: str, data: dict) -> None:
    _validate_table_name(table)
    payload = dict(data)
    with get_connection(db_path) as conn:
        table_cols = {
            r["name"] for r in conn.execute(f"PRAGMA table_info({table})").fetchall()
        }
        if "start_date" in table_cols and "start_date" not in payload:
            payload["start_date"] = payload.get("premium_date") or date.today().isoformat()
        filtered = {k: v for k, v in payload.items() if k in table_cols}
        columns = ", ".join(filtered.keys())
        placeholders = ", ".join(["?"] * len(filtered))
        sql = f"INSERT INTO {table} ({columns}) VALUES ({placeholders})"
        conn.execute(sql, list(filtered.values()))
        conn.commit()


def update_record(db_path: str, table: str, record_id: int, data: dict) -> None:
    _validate_table_name(table)
    payload = dict(data)
    with get_connection(db_path) as conn:
        table_cols = {
            r["name"] for r in conn.execute(f"PRAGMA table_info({table})").fetchall()
        } - {"id"}
        filtered = {k: v for k, v in payload.items() if k in table_cols}
        if not filtered:
            return
        assignments = ", ".join(f"{col} = ?" for col in filtered.keys())
        sql = f"UPDATE {table} SET {assignments} WHERE id = ?"
        conn.execute(sql, [*filtered.values(), int(record_id)])
        conn.commit()


def fetch_records(db_path: str, table: str, order_by: str = "id DESC") -> pd.DataFrame:
    _validate_table_name(table)
    with get_connection(db_path) as conn:
        return pd.read_sql_query(f"SELECT * FROM {table} ORDER BY {order_by}", conn)


def delete_record(db_path: str, table: str, record_id: int) -> None:
    _validate_table_name(table)
    with get_connection(db_path) as conn:
        conn.execute(f"DELETE FROM {table} WHERE id = ?", (record_id,))
        conn.commit()


def delete_year_records(db_path: str, table: str, year: int) -> int:
    """Delete all records in `table` belonging to calendar `year`; return deleted row count."""
    _validate_table_name(table)
    year_str = f"{int(year):04d}"
    with get_connection(db_path) as conn:
        cursor = conn.execute(
            f"DELETE FROM {table} WHERE strftime('%Y', txn_date) = ?",
            (year_str,),
        )
        conn.commit()
        return int(cursor.rowcount)


def _extract_interest_from_notes(notes_val: object) -> float:
    """Extract optional interest credit if notes contain e.g. 'interest: 1200' or 'interest credit 1200'."""
    if not isinstance(notes_val, str) or not notes_val.strip():
        return 0.0
    match = re.search(
        r"\binterest(?:\s+credit(?:ed)?)?\s*[:=]?\s*([0-9]+(?:\.[0-9]+)?)",
        notes_val,
        flags=re.IGNORECASE,
    )
    return float(match.group(1)) if match else 0.0


def build_status_dataframe(
    db_path: str,
    category: str,
    specific_table: str | None = None,
) -> pd.DataFrame:
    """Build yearly monthly-breakdown status table for status-enabled categories."""
    if specific_table:
        target_tables = [specific_table]
    else:
        target_tables = [t["table_name"] for t in fetch_category_tables(db_path, category)]

    frames: list[pd.DataFrame] = []
    for tbl in target_tables:
        df_tbl = fetch_records(db_path, tbl, order_by="txn_date ASC, id ASC")
        if not df_tbl.empty and {"txn_date", "amount"}.issubset(df_tbl.columns):
            cols = ["txn_date", "amount", "notes"] if "notes" in df_tbl.columns else ["txn_date", "amount"]
            frames.append(df_tbl[cols])

    if not frames:
        return pd.DataFrame(columns=STATUS_TABLE_COLUMNS)

    combined = pd.concat(frames, ignore_index=True)
    parsed_dates = pd.to_datetime(combined["txn_date"], errors="coerce")
    combined = combined[parsed_dates.notna()].copy()
    if combined.empty:
        return pd.DataFrame(columns=STATUS_TABLE_COLUMNS)

    parsed_dates = pd.to_datetime(combined["txn_date"], errors="coerce")
    combined["year"] = parsed_dates.dt.year.astype(int)
    combined["month"] = parsed_dates.dt.month.astype(int)
    combined["amount"] = pd.to_numeric(combined["amount"], errors="coerce").fillna(0.0)
    combined["interest_amt"] = (
        combined["notes"].apply(_extract_interest_from_notes)
        if "notes" in combined.columns
        else 0.0
    )

    years = sorted(combined["year"].unique().tolist())
    rows: list[dict] = []

    for idx, yr in enumerate(years, start=1):
        yr_df = combined[combined["year"] == yr]
        row: dict = {"Year": int(yr)}
        total_deposit = 0.0

        for m_num, m_name in MONTH_COLS:
            m_sum = float(yr_df[yr_df["month"] == m_num]["amount"].sum())
            row[m_name] = round(m_sum, 2)
            total_deposit += m_sum

        interest_credit = float(yr_df["interest_amt"].sum())
        row["Total Deposit"] = round(total_deposit, 2)
        row["Interest Credit"] = round(interest_credit, 2)
        row["Year Count"] = int(idx)
        rows.append(row)

    return pd.DataFrame(rows, columns=STATUS_TABLE_COLUMNS)


def render_status_table_section(
    db_path: str,
    category: str,
    key_prefix: str,
    specific_table: str | None = None,
    title_suffix: str = "",
    active_status_categories: set[str] | None = None,
) -> None:
    """Render the yearly status table and year-row delete control for status-enabled categories."""
    enabled_cats = active_status_categories if active_status_categories is not None else STATUS_CATEGORIES
    if category not in enabled_cats:
        return

    heading = f"{category} Status Table" + (f" - {title_suffix}" if title_suffix else "")
    st.subheader(heading)
    status_df = build_status_dataframe(db_path, category, specific_table=specific_table)

    if status_df.empty:
        st.info(f"No deposit records yet to generate **{heading}**.")
        return

    month_names = [m_name for _, m_name in MONTH_COLS]
    col_cfg = {
        "Year": st.column_config.NumberColumn("Year", format="%d"),
        **{
            m_name: st.column_config.NumberColumn(m_name, format="%.2f")
            for m_name in month_names
        },
        "Total Deposit": st.column_config.NumberColumn("Total Deposit", format="%.2f"),
        "Interest Credit": st.column_config.NumberColumn("Interest Credit", format="%.2f"),
        "Year Count": st.column_config.NumberColumn("Year Count", format="%d"),
    }

    st.dataframe(
        status_df,
        column_config=col_cfg,
        width="stretch",
        hide_index=True,
    )

    if specific_table:
        with st.expander(f"Delete Entire Year Row from {heading}"):
            year_options: dict[str, int] = {}
            for _, s_row in status_df.iterrows():
                yr_val = int(s_row["Year"])
                tot_val = float(s_row["Total Deposit"])
                yr_cnt = int(s_row["Year Count"])
                label = f"Year {yr_val} (Year Count: {yr_cnt}, Total Deposit: {tot_val:,.2f})"
                year_options[label] = yr_val

            c_sel, c_btn = st.columns([7.5, 2.5], vertical_alignment="bottom")
            with c_sel:
                selected_year_label = st.selectbox(
                    "Select Year row to delete",
                    options=list(year_options.keys()),
                    key=f"{key_prefix}_year_del_select_{specific_table}",
                )
            with c_btn:
                if st.button(
                    "Delete Year Row",
                    key=f"{key_prefix}_year_del_btn_{specific_table}",
                    type="secondary",
                    use_container_width=True,
                ):
                    target_year = year_options[selected_year_label]
                    deleted_count = delete_year_records(db_path, specific_table, target_year)
                    st.success(f"Deleted Year {target_year} row ({deleted_count} record(s) removed).")
                    st.rerun()


def render_table_section(
    db_path: str,
    table: str,
    title: str,
    key_prefix: str,
    amount_col: str | None = None,
    order_by: str = "id DESC",
) -> None:
    st.subheader(title)
    df = fetch_records(db_path, table, order_by=order_by)

    if amount_col and not df.empty and amount_col in df.columns:
        st.metric(
            f"Total {amount_col.replace('_', ' ').title()}",
            f"{df[amount_col].sum():,.2f}",
        )

    if df.empty:
        st.info(f"No records in **{title}** yet. Use **Add ... Record** above to add one.")
        return

    view_df = df.copy()
    filter_active = False

    if "scheme_name" in view_df.columns:
        c_f1, c_f2 = st.columns(2)
        schemes = sorted(
            [str(s) for s in view_df["scheme_name"].dropna().unique() if str(s).strip()]
        )
        selected_scheme = c_f1.selectbox(
            "Filter by Scheme Name",
            options=["All Schemes", *schemes],
            key=f"{key_prefix}_filter_scheme_{table}",
        )
        if selected_scheme != "All Schemes":
            view_df = view_df[view_df["scheme_name"].astype(str) == selected_scheme]
            filter_active = True

        if "folio_number" in view_df.columns:
            folios = sorted(
                [str(f) for f in view_df["folio_number"].dropna().unique() if str(f).strip()]
            )
            selected_folio = c_f2.selectbox(
                "Filter by Folio Number",
                options=["All Folios", *folios],
                key=f"{key_prefix}_filter_folio_{table}",
            )
            if selected_folio != "All Folios":
                view_df = view_df[view_df["folio_number"].astype(str) == selected_folio]
                filter_active = True

    elif "ticker" in view_df.columns:
        c_e1, c_e2, c_e3, c_e4 = st.columns(4)
        tickers = sorted(
            [str(t) for t in view_df["ticker"].dropna().unique() if str(t).strip()]
        )
        selected_ticker = c_e1.selectbox(
            "Filter by Ticker",
            options=["All Tickers", *tickers],
            key=f"{key_prefix}_filter_ticker_{table}",
        )
        if selected_ticker != "All Tickers":
            view_df = view_df[view_df["ticker"].astype(str) == selected_ticker]
            filter_active = True

        if "asset_type" in view_df.columns:
            asset_types = sorted(
                [str(a) for a in view_df["asset_type"].dropna().unique() if str(a).strip()]
            )
            selected_asset = c_e2.selectbox(
                "Filter by Asset Type",
                options=["All Types", *asset_types],
                key=f"{key_prefix}_filter_asset_{table}",
            )
            if selected_asset != "All Types":
                view_df = view_df[view_df["asset_type"].astype(str) == selected_asset]
                filter_active = True

        if "txn_type" in view_df.columns:
            txn_types = sorted(
                [str(x) for x in view_df["txn_type"].dropna().unique() if str(x).strip()]
            )
            selected_txn = c_e3.selectbox(
                "Filter by Transaction Type",
                options=["All Txns", *txn_types],
                key=f"{key_prefix}_filter_txn_{table}",
            )
            if selected_txn != "All Txns":
                view_df = view_df[view_df["txn_type"].astype(str) == selected_txn]
                filter_active = True

        if "broker" in view_df.columns:
            brokers = sorted(
                [str(b) for b in view_df["broker"].dropna().unique() if str(b).strip()]
            )
            selected_broker = c_e4.selectbox(
                "Filter by Broker",
                options=["All Brokers", *brokers],
                key=f"{key_prefix}_filter_broker_{table}",
            )
            if selected_broker != "All Brokers":
                view_df = view_df[view_df["broker"].astype(str) == selected_broker]
                filter_active = True

    if filter_active and amount_col and amount_col in view_df.columns:
        st.metric(
            f"Filtered Total {amount_col.replace('_', ' ').title()} ({len(view_df)} records)",
            f"{view_df[amount_col].sum():,.2f}",
        )

    st.dataframe(view_df, width="stretch", hide_index=True)


def _render_add_table_inline_panel(
    db_path: str,
    category: str,
    key_prefix: str,
    label_placeholder: str = "",
) -> None:
    display_cat = "Insurance (Term / Health)" if category == "Term Insurance" else category
    with st.container(border=True):
        st.markdown(f"**Add Another {display_cat} Table**")
        c1, c2 = st.columns(2)
        new_label = c1.text_input(
            "Table / Account Holder Label *",
            placeholder=label_placeholder,
            key=f"{key_prefix}_new_label",
        )
        custom_slug = c2.text_input(
            "SQLite Table Name (Optional)",
            placeholder="auto-generated if blank",
            key=f"{key_prefix}_new_slug",
        )
        if st.button(f"Create {display_cat} Table", key=f"{key_prefix}_create_tbl_btn"):
            ok, msg = register_custom_table(db_path, category, new_label, custom_slug)
            if ok:
                st.success(msg)
                st.rerun()
            else:
                st.error(msg)


def _render_delete_table_inline_panel(
    db_path: str,
    category: str,
    tables: list[dict],
    key_prefix: str,
    mode_key: str,
) -> None:
    display_cat = "Insurance (Term / Health)" if category == "Term Insurance" else category
    with st.container(border=True):
        st.markdown(f"**Delete a {display_cat} Table**")
        label_to_table = {
            f"{t['display_label']} ({t['table_name']})": t["table_name"]
            for t in tables
        }
        selected_label = st.selectbox(
            f"Select {display_cat} Table to Delete",
            options=list(label_to_table.keys()),
            key=f"{key_prefix}_del_tbl_select",
        )
        confirm_del = st.checkbox(
            "I understand this permanently removes this table and all its records.",
            key=f"{key_prefix}_del_tbl_confirm",
        )
        if st.button(
            f"Confirm Delete {display_cat} Table",
            key=f"{key_prefix}_del_tbl_btn",
            type="secondary",
        ):
            if not confirm_del:
                st.warning("Check the confirmation box above before deleting the table.")
            else:
                target_tbl = label_to_table[selected_label]
                ok, msg = delete_category_table(db_path, category, target_tbl)
                if ok:
                    st.session_state[mode_key] = None
                    st.success(msg)
                    st.rerun()
                else:
                    st.error(msg)


def _render_edit_record_inline_panel(
    db_path: str,
    table_name: str,
    label: str,
    df: pd.DataFrame,
    key_prefix: str,
) -> None:
    with st.container(border=True):
        st.markdown(f"**Edit {label} Record**")
        if df.empty or "id" not in df.columns:
            st.info(f"No records available to edit in {label}.")
            return

        record_ids = df["id"].tolist()
        selected_edit_id = st.selectbox(
            "Select Record ID to edit",
            options=record_ids,
            key=f"{key_prefix}_edit_select_{table_name}",
        )

        row_matches = df[df["id"] == selected_edit_id]
        if row_matches.empty:
            return

        current_row = row_matches.iloc[0]
        editable_cols = [c for c in df.columns if c != "id"]
        edited_values: dict[str, object] = {}

        with st.form(f"{key_prefix}_edit_form_{table_name}_{selected_edit_id}"):
            cols_per_row = 3
            for start_idx in range(0, len(editable_cols), cols_per_row):
                batch = editable_cols[start_idx : start_idx + cols_per_row]
                ui_cols = st.columns(len(batch))

                for ui_col, col_name in zip(ui_cols, batch):
                    raw_val = current_row[col_name]
                    field_label = col_name.replace("_", " ").title()
                    widget_key = f"{key_prefix}_edit_{table_name}_{selected_edit_id}_{col_name}"

                    if "date" in col_name:
                        parsed_dt = pd.to_datetime(raw_val, errors="coerce")
                        default_d = (
                            parsed_dt.date()
                            if pd.notna(parsed_dt)
                            else date.today()
                        )
                        picked_d = ui_col.date_input(
                            field_label,
                            value=default_d,
                            key=widget_key,
                        )
                        edited_values[col_name] = picked_d.isoformat()

                    elif pd.api.types.is_integer_dtype(df[col_name].dtype):
                        default_int = int(raw_val) if pd.notna(raw_val) else 0
                        edited_values[col_name] = int(
                            ui_col.number_input(
                                field_label,
                                value=default_int,
                                step=1,
                                key=widget_key,
                            )
                        )

                    elif pd.api.types.is_float_dtype(df[col_name].dtype):
                        default_flt = float(raw_val) if pd.notna(raw_val) else 0.0
                        edited_values[col_name] = float(
                            ui_col.number_input(
                                field_label,
                                value=default_flt,
                                step=0.01,
                                format="%.2f",
                                key=widget_key,
                            )
                        )

                    else:
                        default_txt = "" if pd.isna(raw_val) else str(raw_val)
                        txt_val = ui_col.text_input(
                            field_label,
                            value=default_txt,
                            key=widget_key,
                        )
                        edited_values[col_name] = txt_val.strip() or None

            if (
                "total_amount" in edited_values
                and "quantity" in edited_values
                and "price_per_unit" in edited_values
            ):
                edited_values["total_amount"] = round(
                    float(edited_values["quantity"] or 0.0)
                    * float(edited_values["price_per_unit"] or 0.0),
                    2,
                )

            if st.form_submit_button("Save Changes"):
                update_record(
                    db_path=db_path,
                    table=table_name,
                    record_id=int(selected_edit_id),
                    data=edited_values,
                )
                st.success(f"Updated record #{selected_edit_id} in {label}.")
                st.rerun()


def _render_delete_record_inline_panel(
    db_path: str,
    table_name: str,
    label: str,
    df: pd.DataFrame,
    key_prefix: str,
) -> None:
    with st.container(border=True):
        st.markdown(f"**Delete {label} Record**")
        if df.empty or "id" not in df.columns:
            st.info(f"No records available to delete in {label}.")
            return

        record_ids = df["id"].tolist()
        c_del_sel, c_del_btn = st.columns([7.5, 2.5], vertical_alignment="bottom")
        with c_del_sel:
            selected_id = st.selectbox(
                "Select Record ID to delete",
                options=record_ids,
                key=f"{key_prefix}_del_select_{table_name}",
            )
        with c_del_btn:
            if st.button(
                "Delete Selected Record",
                key=f"{key_prefix}_del_btn_{table_name}",
                type="secondary",
                use_container_width=True,
            ):
                delete_record(db_path, table_name, int(selected_id))
                st.success(f"Deleted record #{selected_id} from {label}.")
                st.rerun()


def _render_add_record_form(
    db_path: str,
    category: str,
    table_name: str,
    label: str,
    key_prefix: str,
) -> None:
    """Render the category-specific add-record form inside a full-width bordered panel."""
    ns = f"{key_prefix}_{table_name}"

    with st.container(border=True):
        if category == "PPF":
            st.markdown(f"**Add One-Time {label} Record**")
            with st.form(f"{ns}_form", clear_on_submit=True):
                c1, c2, c3 = st.columns(3)
                account_number = c1.text_input("PPF Account Number", key=f"{ns}_acc")
                bank_or_post_office = c2.text_input("Bank / Post Office", value=label, key=f"{ns}_bank")
                txn_date = c3.date_input("One-Time Deposit Date", value=date.today(), key=f"{ns}_date")

                c4, c5, c6 = st.columns(3)
                amount = c4.number_input("One-Time Deposit Amount", min_value=0.0, step=500.0, key=f"{ns}_amount")
                interest_rate = c5.number_input("Interest Rate (%)", min_value=0.0, value=7.1, step=0.1, key=f"{ns}_rate")
                maturity_year = c6.number_input("Maturity Year", min_value=2000, max_value=2100, value=date.today().year + 15, key=f"{ns}_mat_year")

                notes = st.text_input("Notes (optional: e.g. interest: 1200)", key=f"{ns}_notes")
                if st.form_submit_button(f"Add One-Time {label} Record"):
                    insert_record(db_path, table_name, {
                        "account_number": account_number.strip() or None,
                        "bank_or_post_office": bank_or_post_office.strip() or None,
                        "txn_date": txn_date.isoformat(),
                        "amount": amount,
                        "interest_rate": interest_rate,
                        "maturity_year": int(maturity_year),
                        "notes": notes.strip() or None,
                    })
                    st.success(f"One-time {label} record saved.")
                    st.rerun()

        elif category == "SSY":
            st.markdown(f"**Add One-Time {label} Record**")
            with st.form(f"{ns}_form", clear_on_submit=True):
                c1, c2, c3 = st.columns(3)
                account_number = c1.text_input("SSY Account Number", key=f"{ns}_acc")
                beneficiary_name = c2.text_input(
                    "Girl Child / Beneficiary Name",
                    value=label if table_name not in ALL_DEFAULT_TABLE_NAMES else "",
                    key=f"{ns}_beneficiary",
                )
                txn_date = c3.date_input("One-Time Deposit Date", value=date.today(), key=f"{ns}_date")

                c4, c5, c6 = st.columns(3)
                amount = c4.number_input("One-Time Deposit Amount", min_value=0.0, step=250.0, key=f"{ns}_amount")
                interest_rate = c5.number_input("Interest Rate (%)", min_value=0.0, value=8.2, step=0.1, key=f"{ns}_rate")
                opening_year = c6.number_input("Opening Year", min_value=2015, max_value=2100, value=date.today().year, key=f"{ns}_open_year")

                notes = st.text_input("Notes (optional: e.g. interest: 1200)", key=f"{ns}_notes")
                if st.form_submit_button(f"Add One-Time {label} Record"):
                    insert_record(db_path, table_name, {
                        "account_number": account_number.strip() or None,
                        "beneficiary_name": beneficiary_name.strip() or None,
                        "txn_date": txn_date.isoformat(),
                        "amount": amount,
                        "interest_rate": interest_rate,
                        "opening_year": int(opening_year),
                        "notes": notes.strip() or None,
                    })
                    st.success(f"One-time {label} record saved.")
                    st.rerun()

        elif category == "NPS":
            st.markdown(f"**Add One-Time {label} Record**")
            with st.form(f"{ns}_form", clear_on_submit=True):
                c1, c2, c3 = st.columns(3)
                account_holder = c1.text_input("Account Holder Name", value=label, key=f"{ns}_holder")
                pran_number = c2.text_input("PRAN Number (Tier I)", key=f"{ns}_pran")
                fund_manager = c3.text_input("Pension Fund Manager (PFM)", key=f"{ns}_pfm")

                c4, c5 = st.columns(2)
                txn_date = c4.date_input("One-Time Contribution Date", value=date.today(), key=f"{ns}_date")
                amount = c5.number_input("One-Time Contribution Amount", min_value=0.0, step=500.0, key=f"{ns}_amount")

                notes = st.text_input("Notes (optional: e.g. interest: 1200)", key=f"{ns}_notes")
                if st.form_submit_button(f"Add One-Time {label} Record"):
                    insert_record(db_path, table_name, {
                        "account_holder": account_holder.strip() or None,
                        "pran_number": pran_number.strip() or None,
                        "fund_manager": fund_manager.strip() or None,
                        "txn_date": txn_date.isoformat(),
                        "amount": amount,
                        "notes": notes.strip() or None,
                    })
                    st.success(f"One-time {label} record saved.")
                    st.rerun()

        elif category == "APY":
            st.markdown(f"**Add One-Time {label} Record**")
            with st.form(f"{ns}_form", clear_on_submit=True):
                c1, c2, c3 = st.columns(3)
                pran_or_account = c1.text_input("APY PRAN / Account", key=f"{ns}_acc")
                target_pension = c2.selectbox("Target Monthly Pension", [1000.0, 2000.0, 3000.0, 4000.0, 5000.0], key=f"{ns}_pension")
                contribution_freq = c3.selectbox("Contribution Mode", ["One-Time", "Monthly", "Quarterly", "Half-Yearly"], key=f"{ns}_freq")

                c4, c5 = st.columns(2)
                txn_date = c4.date_input("One-Time Payment Date", value=date.today(), key=f"{ns}_date")
                amount = c5.number_input("One-Time Payment Amount", min_value=0.0, step=50.0, key=f"{ns}_amount")

                notes = st.text_input("Notes (optional: e.g. interest: 1200)", key=f"{ns}_notes")
                if st.form_submit_button(f"Add One-Time {label} Record"):
                    insert_record(db_path, table_name, {
                        "pran_or_account": pran_or_account.strip() or None,
                        "target_pension": float(target_pension),
                        "contribution_freq": contribution_freq,
                        "txn_date": txn_date.isoformat(),
                        "amount": amount,
                        "notes": notes.strip() or None,
                    })
                    st.success(f"One-time {label} record saved.")
                    st.rerun()

        elif category == "Real Estate":
            st.markdown(f"**Add {label} Record**")
            with st.form(f"{ns}_form", clear_on_submit=True):
                c1, c2, c3 = st.columns(3)
                property_name = c1.text_input("Property Name / Identifier *", key=f"{ns}_name")
                property_type = c2.selectbox("Property Type", ["Apartment", "Independent House", "Plot / Land", "Commercial", "REIT"], key=f"{ns}_type")
                location = c3.text_input("Location / City", key=f"{ns}_location")

                c4, c5, c6 = st.columns(3)
                purchase_date = c4.date_input("Purchase Date", value=date.today(), key=f"{ns}_date")
                purchase_price = c5.number_input("Purchase Price", min_value=0.0, step=10000.0, key=f"{ns}_price")
                current_value = c6.number_input("Estimated Current Value", min_value=0.0, step=10000.0, key=f"{ns}_curr_val")

                c7, c8 = st.columns(2)
                stamp_duty_reg = c7.number_input("Stamp Duty & Registration", min_value=0.0, step=1000.0, key=f"{ns}_stamp")
                monthly_rent = c8.number_input("Monthly Rental Income", min_value=0.0, step=500.0, key=f"{ns}_rent")

                notes = st.text_input("Notes", key=f"{ns}_notes")
                if st.form_submit_button(f"Add {label} Record"):
                    if not property_name.strip():
                        st.error("Property Name is required.")
                    else:
                        insert_record(db_path, table_name, {
                            "property_name": property_name.strip(),
                            "property_type": property_type,
                            "location": location.strip() or None,
                            "purchase_date": purchase_date.isoformat(),
                            "purchase_price": purchase_price,
                            "current_value": current_value if current_value > 0 else purchase_price,
                            "stamp_duty_reg": stamp_duty_reg,
                            "monthly_rent": monthly_rent,
                            "notes": notes.strip() or None,
                        })
                        st.success(f"{label} record saved.")
                        st.rerun()

        elif category == "Term Insurance":
            st.markdown(f"**Add {label} Record**")
            with st.form(f"{ns}_form", clear_on_submit=True):
                c1, c2, c3, c4 = st.columns(4)
                policy_type = c1.selectbox("Policy Type", ["Term Life", "Health Insurance"], key=f"{ns}_ptype")
                insurer = c2.text_input("Insurer Name *", key=f"{ns}_insurer")
                policy_number = c3.text_input("Policy Number", key=f"{ns}_policy")
                insured_person = c4.text_input(
                    "Insured Person",
                    value=label if table_name not in ALL_DEFAULT_TABLE_NAMES else "",
                    key=f"{ns}_insured",
                )

                c5, c6, c7, c8 = st.columns(4)
                premium_amount = c5.number_input("Premium Amount", min_value=0.0, step=500.0, key=f"{ns}_premium")
                payment_freq = c6.selectbox("Premium Frequency", ["Annual", "Half-Yearly", "Quarterly", "Monthly", "Single"], key=f"{ns}_freq")
                premium_date = c7.date_input("Premium Date", value=date.today(), key=f"{ns}_prem_date")
                maturity_date = c8.date_input(
                    "Maturity / Cover End Date",
                    value=date(date.today().year + 30, date.today().month, date.today().day),
                    key=f"{ns}_maturity",
                )

                notes = st.text_input("Notes", key=f"{ns}_notes")
                if st.form_submit_button(f"Add {label} Record"):
                    if not insurer.strip():
                        st.error("Insurer Name is required.")
                    else:
                        insert_record(db_path, table_name, {
                            "policy_type": policy_type,
                            "insurer": insurer.strip(),
                            "policy_number": policy_number.strip() or None,
                            "insured_person": insured_person.strip() or None,
                            "premium_amount": premium_amount,
                            "payment_freq": payment_freq,
                            "premium_date": premium_date.isoformat(),
                            "maturity_date": maturity_date.isoformat(),
                            "notes": notes.strip() or None,
                        })
                        st.success(f"{label} record saved.")
                        st.rerun()

        elif category == "Mutual Fund SIP":
            st.markdown(f"**Add {label} Record**")
            with st.form(f"{ns}_form", clear_on_submit=True):
                c1, c2, c3 = st.columns(3)
                scheme_name = c1.text_input("Scheme Name *", key=f"{ns}_scheme")
                folio_number = c2.text_input("Folio Number", key=f"{ns}_folio")
                mf_cat = c3.selectbox("Category", ["Large Cap", "Flexi Cap", "Mid Cap", "Small Cap", "ELSS", "Index / Debt", "Other"], key=f"{ns}_category")

                c4, c5, c6 = st.columns(3)
                sip_date = c4.date_input("SIP Date", value=date.today(), key=f"{ns}_date")
                sip_amount = c5.number_input("SIP Amount", min_value=0.0, step=500.0, key=f"{ns}_amount")
                nav = c6.number_input("NAV (Optional)", min_value=0.0, step=0.01, key=f"{ns}_nav")

                c7, c8 = st.columns(2)
                units_input = c7.number_input("Units (0 = auto-calc from Amount/NAV)", min_value=0.0, step=0.001, key=f"{ns}_units")
                step_up_pct = c8.number_input("Annual Step-Up (%)", min_value=0.0, step=1.0, key=f"{ns}_step_up")

                notes = st.text_input("Notes", key=f"{ns}_notes")
                if st.form_submit_button(f"Add {label} Record"):
                    if not scheme_name.strip():
                        st.error("Scheme Name is required.")
                    else:
                        computed_units = units_input if units_input > 0 else (round(sip_amount / nav, 4) if nav > 0 else None)
                        insert_record(db_path, table_name, {
                            "scheme_name": scheme_name.strip(),
                            "folio_number": folio_number.strip() or None,
                            "category": mf_cat,
                            "sip_date": sip_date.isoformat(),
                            "sip_amount": sip_amount,
                            "nav": nav if nav > 0 else None,
                            "units": computed_units,
                            "step_up_pct": step_up_pct,
                            "notes": notes.strip() or None,
                        })
                        st.success(f"{label} record saved.")
                        st.rerun()

        elif category == "ETF / Stock":
            st.markdown(f"**Add {label} Record**")
            with st.form(f"{ns}_form", clear_on_submit=True):
                c1, c2, c3, c4 = st.columns(4)
                ticker = c1.text_input("Ticker / Symbol *", key=f"{ns}_ticker")
                asset_type = c2.selectbox("Asset Type", ["Stock", "ETF"], key=f"{ns}_asset_type")
                exchange = c3.selectbox("Exchange", ["NSE", "BSE", "NASDAQ", "NYSE", "Other"], key=f"{ns}_exchange")
                txn_type = c4.selectbox("Transaction Type", ["BUY", "SELL"], key=f"{ns}_txn_type")

                c5, c6, c7, c8 = st.columns(4)
                txn_date = c5.date_input("Transaction Date", value=date.today(), key=f"{ns}_date")
                quantity = c6.number_input("Quantity", min_value=0.0, step=1.0, key=f"{ns}_qty")
                price_per_unit = c7.number_input("Price per Unit", min_value=0.0, step=1.0, key=f"{ns}_price")
                broker = c8.text_input(
                    "Broker",
                    value=label if table_name not in ALL_DEFAULT_TABLE_NAMES else "",
                    key=f"{ns}_broker",
                )

                notes = st.text_input("Notes", key=f"{ns}_notes")
                if st.form_submit_button(f"Add {label} Record"):
                    if not ticker.strip():
                        st.error("Ticker / Symbol is required.")
                    else:
                        total_amount = round(quantity * price_per_unit, 2)
                        insert_record(db_path, table_name, {
                            "ticker": ticker.strip().upper(),
                            "asset_type": asset_type,
                            "exchange": exchange,
                            "txn_type": txn_type,
                            "txn_date": txn_date.isoformat(),
                            "quantity": quantity,
                            "price_per_unit": price_per_unit,
                            "total_amount": total_amount,
                            "broker": broker.strip() or None,
                            "notes": notes.strip() or None,
                        })
                        st.success(f"{label} record saved.")
                        st.rerun()

        else:
            st.markdown(f"**Add {label} Record**")
            with st.form(f"{ns}_form", clear_on_submit=True):
                c1, c2, c3 = st.columns(3)
                account_or_ref = c1.text_input("Account / Reference", key=f"{ns}_ref")
                holder_or_party = c2.text_input("Holder / Counterparty", value=label, key=f"{ns}_holder")
                txn_date = c3.date_input("Transaction Date", value=date.today(), key=f"{ns}_date")

                c4, c5 = st.columns(2)
                amount = c4.number_input("Amount", min_value=0.0, step=500.0, key=f"{ns}_amount")
                secondary_metric = c5.number_input("Secondary Metric", min_value=0.0, step=1.0, key=f"{ns}_sec")

                notes = st.text_input("Notes", key=f"{ns}_notes")
                if st.form_submit_button(f"Add {label} Record"):
                    insert_record(db_path, table_name, {
                        "account_or_ref": account_or_ref.strip() or None,
                        "holder_or_party": holder_or_party.strip() or None,
                        "txn_date": txn_date.isoformat(),
                        "amount": amount,
                        "secondary_metric": secondary_metric,
                        "notes": notes.strip() or None,
                    })
                    st.success(f"{label} record saved.")
                    st.rerun()


def _get_category_amount_col(category: str) -> str:
    if category == "Real Estate":
        return "purchase_price"
    if category == "Term Insurance":
        return "premium_amount"
    if category == "Mutual Fund SIP":
        return "sip_amount"
    if category == "ETF / Stock":
        return "total_amount"
    return "amount"


def _render_single_row_category_actions(
    db_path: str,
    category: str,
    table_name: str | None,
    label: str,
    tables: list[dict],
    key_prefix: str,
    df_records: pd.DataFrame | None = None,
    label_placeholder: str = "",
) -> None:
    """Render all 5 table/record actions on a single row and open the active panel below."""
    display_cat = "Insurance (Term / Health)" if category == "Term Insurance" else category
    record_label = label or display_cat
    slug_cat = re.sub(r"[^a-z0-9]+", "_", category.lower()).strip("_")
    ns = f"{key_prefix}_bar_{slug_cat}_{table_name or 'empty'}"
    mode_key = f"{ns}_active_mode"

    if mode_key not in st.session_state:
        st.session_state[mode_key] = None

    def _toggle_mode(target_mode: str) -> None:
        st.session_state[mode_key] = (
            None if st.session_state[mode_key] == target_mode else target_mode
        )

    has_table = table_name is not None
    has_records = bool(has_table and df_records is not None and not df_records.empty)

    c1, c2, c3, c4, c5 = st.columns(5)
    with c1:
        st.button(
            f"+ Add Another {display_cat} Table",
            key=f"{ns}_btn_add_tbl",
            use_container_width=True,
            on_click=_toggle_mode,
            args=("add_table",),
        )
    with c2:
        st.button(
            f"Delete a {display_cat} Table",
            key=f"{ns}_btn_del_tbl",
            use_container_width=True,
            disabled=not bool(tables),
            on_click=_toggle_mode,
            args=("delete_table",),
        )
    with c3:
        st.button(
            f"Add {record_label} Record",
            key=f"{ns}_btn_add_rec",
            use_container_width=True,
            disabled=not has_table,
            on_click=_toggle_mode,
            args=("add_record",),
        )
    with c4:
        st.button(
            f"Edit {record_label} Record",
            key=f"{ns}_btn_edit_rec",
            use_container_width=True,
            disabled=not has_records,
            on_click=_toggle_mode,
            args=("edit_record",),
        )
    with c5:
        st.button(
            f"Delete {record_label} Record",
            key=f"{ns}_btn_del_rec",
            use_container_width=True,
            disabled=not has_records,
            on_click=_toggle_mode,
            args=("delete_record",),
        )

    active_mode = st.session_state[mode_key]
    if active_mode == "add_table":
        _render_add_table_inline_panel(
            db_path=db_path,
            category=category,
            key_prefix=ns,
            label_placeholder=label_placeholder,
        )
    elif active_mode == "delete_table" and tables:
        _render_delete_table_inline_panel(
            db_path=db_path,
            category=category,
            tables=tables,
            key_prefix=ns,
            mode_key=mode_key,
        )
    elif active_mode == "add_record" and table_name is not None:
        _render_add_record_form(
            db_path=db_path,
            category=category,
            table_name=table_name,
            label=record_label,
            key_prefix=key_prefix,
        )
    elif active_mode == "edit_record" and table_name is not None and df_records is not None:
        _render_edit_record_inline_panel(
            db_path=db_path,
            table_name=table_name,
            label=record_label,
            df=df_records,
            key_prefix=key_prefix,
        )
    elif active_mode == "delete_record" and table_name is not None and df_records is not None:
        _render_delete_record_inline_panel(
            db_path=db_path,
            table_name=table_name,
            label=record_label,
            df=df_records,
            key_prefix=key_prefix,
        )


def _render_category_entry_and_table(
    db_path: str,
    category: str,
    table_name: str,
    label: str,
    key_prefix: str,
    label_placeholder: str = "",
    tables: list[dict] | None = None,
    active_status_categories: set[str] | None = None,
) -> float:
    """Render single-row 5-button actions and place status/records tables below."""
    amount_col = _get_category_amount_col(category)
    enabled_cats = active_status_categories if active_status_categories is not None else STATUS_CATEGORIES
    is_yearly_status = category in enabled_cats
    df_tbl = fetch_records(db_path, table_name)

    _render_single_row_category_actions(
        db_path=db_path,
        category=category,
        table_name=table_name,
        label=label,
        tables=tables if tables is not None else [{"table_name": table_name, "display_label": label}],
        key_prefix=key_prefix,
        df_records=df_tbl,
        label_placeholder=label_placeholder,
    )

    if is_yearly_status:
        render_status_table_section(
            db_path=db_path,
            category=category,
            key_prefix=key_prefix,
            specific_table=table_name,
            title_suffix=label,
            active_status_categories=enabled_cats,
        )

    render_table_section(
        db_path=db_path,
        table=table_name,
        title=f"{label} Records",
        key_prefix=key_prefix,
        amount_col=amount_col,
    )

    if not df_tbl.empty and amount_col in df_tbl.columns:
        return float(pd.to_numeric(df_tbl[amount_col], errors="coerce").fillna(0.0).sum())
    return 0.0


def _render_category_tab(
    db_path: str,
    category: str,
    key_prefix: str,
    label_placeholder: str,
    use_subtabs: bool = False,
    active_status_categories: set[str] | None = None,
) -> None:
    """Render single-row table/record actions and entry/status tables without duplicating."""
    tables = fetch_category_tables(db_path, category)
    display_cat = "Insurance (Term / Health)" if category == "Term Insurance" else category

    if not tables:
        _render_single_row_category_actions(
            db_path=db_path,
            category=category,
            table_name=None,
            label=display_cat,
            tables=[],
            key_prefix=key_prefix,
            df_records=None,
            label_placeholder=label_placeholder,
        )
        st.info(f"No {display_cat} tables yet. Click **+ Add Another {display_cat} Table** above to create one.")
        return

    if use_subtabs or len(tables) > 1:
        subtabs = st.tabs([t["display_label"] for t in tables])
        totals = []
        for idx, item in enumerate(tables):
            with subtabs[idx]:
                total_val = _render_category_entry_and_table(
                    db_path=db_path,
                    category=category,
                    table_name=item["table_name"],
                    label=item["display_label"],
                    key_prefix=key_prefix,
                    label_placeholder=label_placeholder,
                    tables=tables,
                    active_status_categories=active_status_categories,
                )
                totals.append(total_val)
        st.metric(f"Combined {display_cat} Total ({len(tables)} Tables)", f"{sum(totals):,.2f}")
    else:
        item = tables[0]
        _render_category_entry_and_table(
            db_path=db_path,
            category=category,
            table_name=item["table_name"],
            label=item["display_label"],
            key_prefix=key_prefix,
            label_placeholder=label_placeholder,
            tables=tables,
            active_status_categories=active_status_categories,
        )


def _render_category_management_panel(
    db_path: str,
    key_prefix: str,
    custom_cats: list[dict],
) -> None:
    """Allow creating custom investment categories, deleting custom tabs, and resetting defaults."""
    ns = f"{key_prefix}_cat_mgr"
    with st.expander("Manage Investment Categories (Create Custom / Delete Tab / Reset to Default)"):
        st.markdown("**Create Custom Category**")
        c1, c2 = st.columns(2)
        cat_name = c1.text_input(
            "Custom Category Name *",
            placeholder="e.g., Sovereign Gold Bonds, P2P Lending, REITs",
            key=f"{ns}_name",
        )
        cat_placeholder = c2.text_input(
            "Table Label Example (Optional)",
            placeholder="e.g., SGB Tranche 1",
            key=f"{ns}_placeholder",
        )
        yearly_status_rows = st.checkbox(
            "Use yearly rows as status table (Year, January–December, Total Deposit, Interest Credit, Year Count)",
            value=False,
            key=f"{ns}_yearly_status",
        )
        if st.button("Add Custom Category", key=f"{ns}_create_btn"):
            ok, msg = create_custom_category(
                db_path,
                cat_name,
                cat_placeholder,
                has_status_table=yearly_status_rows,
            )
            if ok:
                st.success(msg)
                st.rerun()
            else:
                st.error(msg)

        if custom_cats:
            st.divider()
            st.markdown("**Delete Custom Category Tab**")
            custom_names = [c["category_name"] for c in custom_cats]
            selected_custom_cat = st.selectbox(
                "Select Custom Category Tab to Delete",
                options=custom_names,
                key=f"{ns}_del_select",
            )
            confirm_del_tab = st.checkbox(
                "I understand this permanently deletes this custom tab and its tables.",
                key=f"{ns}_del_confirm",
            )
            if st.button("Delete Custom Category Tab", key=f"{ns}_del_btn", type="secondary"):
                if not confirm_del_tab:
                    st.warning("Check the confirmation box above before deleting the custom tab.")
                else:
                    ok, msg = delete_custom_category(db_path, selected_custom_cat)
                    if ok:
                        st.success(msg)
                        st.rerun()
                    else:
                        st.error(msg)

        st.divider()
        st.markdown("**Reset to Default Categories**")
        confirm_reset = st.checkbox(
            "I understand this removes custom categories and custom category tables, keeping default tables.",
            key=f"{ns}_reset_confirm",
        )
        if st.button("Reset Categories to Default", key=f"{ns}_reset_btn", type="secondary"):
            if not confirm_reset:
                st.warning("Check the confirmation box above before resetting to defaults.")
            else:
                ok, msg = reset_categories_to_default(db_path)
                if ok:
                    st.success(msg)
                    st.rerun()
                else:
                    st.error(msg)


def render_investments_tab(
    key_prefix: str = "investments_tab",
    db_path: str = "portfolio_planning.db",
) -> None:
    """Render the complete Investments tab backed by SQLite."""
    resolved_db = db_path or "portfolio_planning.db"
    init_investment_tables(resolved_db)
    _apply_compact_investment_styles()

    st.markdown(
        "<div class='inv-top-header'>Investments Portfolio</div>",
        unsafe_allow_html=True,
    )

    custom_cats = fetch_custom_categories(resolved_db)
    _render_category_management_panel(
        db_path=resolved_db,
        key_prefix=key_prefix,
        custom_cats=custom_cats,
    )

    enabled_status_cats: set[str] = {
        *STATUS_CATEGORIES,
        *[
            c["category_name"]
            for c in custom_cats
            if bool(c.get("has_status_table"))
        ],
    }

    tab_configs: list[tuple[str, str, str, bool]] = [
        *DEFAULT_TAB_CONFIGS,
        *[
            (
                c["category_name"],
                c["display_label"],
                c["table_placeholder"],
                False,
            )
            for c in custom_cats
        ],
    ]

    sub_tabs = st.tabs([tab_label for _, tab_label, _, _ in tab_configs])

    for tab_widget, (cat, _, placeholder, always_subtabs) in zip(sub_tabs, tab_configs):
        with tab_widget:
            _render_category_tab(
                db_path=resolved_db,
                category=cat,
                key_prefix=key_prefix,
                label_placeholder=placeholder,
                use_subtabs=always_subtabs,
                active_status_categories=enabled_status_cats,
            )