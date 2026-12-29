# -*- coding: utf-8 -*-
from __future__ import annotations

from datetime import date
import os
from pathlib import Path
import sqlite3
import time
import streamlit as st

from .budgeting_template import render_template_tab
from .config import DEFAULT_DB_PATH, get_active_db_path, set_active_db_path
from .dashboard import render_dashboard_tab
from .eclectic_tab import render_eclectic_tab
from .expenses_table import render_table_tab
from .investments_tab import render_investments_tab
from .portfolio_summary import render_portfolio_tab

DEFAULT_DB_FILE = Path(DEFAULT_DB_PATH)
DB_EXTENSIONS = {".db", ".sqlite", ".sqlite3"}
SAVE_AS_TYPES = [
    "SQLite Database (*.db)",
    "SQLite3 Database (*.sqlite3)",
    "SQLite File (*.sqlite)",
]
SAVE_AS_EXT_MAP = {
    "SQLite Database (*.db)": ".db",
    "SQLite3 Database (*.sqlite3)": ".sqlite3",
    "SQLite File (*.sqlite)": ".sqlite",
}

TAB_OPTIONS = [
    "Expenses Table",
    "Dashboard",
    "Portfolio Summary",
    "Investments",
    "Budgeting Template",
    "Eclectic",
]


def _pick_folder_via_dialog(initial_dir: Path) -> str | None:
    """Open a native OS folder picker when running locally with Tk available."""
    try:
        import tkinter as tk
        from tkinter import filedialog

        root = tk.Tk()
        try:
            root.withdraw()
            try:
                root.attributes("-topmost", True)
            except tk.TclError:
                pass

            start_dir = str(initial_dir if initial_dir.exists() else Path.home())
            selected = filedialog.askdirectory(initialdir=start_dir, title="Select Database Folder")
            return selected or None
        finally:
            try:
                root.update()
                root.destroy()
            except Exception:
                pass
    except Exception:
        return None


def _pick_database_file_via_dialog(initial_dir: Path) -> str | None:
    """Open a native OS file picker for SQLite files when running locally with Tk available."""
    try:
        import tkinter as tk
        from tkinter import filedialog

        root = tk.Tk()
        try:
            root.withdraw()
            try:
                root.attributes("-topmost", True)
            except tk.TclError:
                pass

            start_dir = str(initial_dir if initial_dir.exists() else Path.home())
            selected = filedialog.askopenfilename(
                initialdir=start_dir,
                title="Select SQLite Database File",
                filetypes=[
                    ("SQLite Database Files", "*.db *.sqlite *.sqlite3"),
                    ("All Files", "*.*"),
                ],
            )
            root.destroy()
            return selected or None
        finally:
            try:
                root.update()
                root.destroy()
            except Exception:
                pass
    except Exception:
        return None


def _initialize_sqlite_file(target_path: Path, *, overwrite: bool = False) -> tuple[bool, str]:
    """Create parent directories and initialize a SQLite database file."""
    if target_path.exists() and not overwrite:
        return False, f"File already exists at `{target_path}`. Enable overwrite or choose another name."

    try:
        target_path.parent.mkdir(parents=True, exist_ok=True)
        if overwrite and target_path.exists():
            target_path.unlink()

        conn = sqlite3.connect(str(target_path))
        conn.close()
        return True, f"Created SQLite database at `{target_path}`."
    except OSError as exc:
        return False, f"Could not create database file: {exc}"


def _on_browse_file_click(db_path: Path) -> None:
    current_file = st.session_state.get("existing_db_custom_path_input", "")
    initial_dir = (
        Path(current_file).expanduser().parent
        if current_file.strip()
        else db_path.parent.resolve()
    )
    picked_file = _pick_database_file_via_dialog(initial_dir)
    if picked_file:
        resolved_file = str(Path(picked_file).resolve())
        st.session_state["existing_db_custom_path_input"] = resolved_file
        st.session_state["db_dialog_warning"] = ""
    else:
        st.session_state["db_dialog_warning"] = (
            "No file selected, or native file dialog is unavailable here."
        )


def _on_dialog_browse_folder_click(fallback_dir: Path) -> None:
    current_folder = st.session_state.get("new_db_folder_input", str(fallback_dir))
    picked = _pick_folder_via_dialog(Path(str(current_folder).strip() or ".").expanduser())
    if picked:
        st.session_state["new_db_folder_input"] = str(Path(picked).resolve())
        st.session_state["new_db_dialog_warning"] = ""
    else:
        st.session_state["new_db_dialog_warning"] = (
            "No folder selected, or native folder dialog is unavailable here."
        )


@st.dialog("New SQLite Database")
def _open_new_db_folder_dialog(base_db_path: Path) -> None:
    """Modal dialog with folder selection, file name, save as type, and action buttons."""
    st.session_state.setdefault("new_db_folder_input", str(base_db_path.parent))
    st.session_state.setdefault("new_db_filename", "finance_tracker_2026")
    st.session_state.setdefault("new_db_save_as_type", SAVE_AS_TYPES[0])
    st.session_state.setdefault("new_db_dialog_warning", "")

    folder_col, browse_col = st.columns([3.5, 1.5], vertical_alignment="bottom")
    with folder_col:
        target_folder = st.text_input(
            "Folder path",
            key="new_db_folder_input",
        )
    with browse_col:
        st.button(
            "Browse...",
            key="btn_dialog_browse_folder",
            use_container_width=True,
            on_click=_on_dialog_browse_folder_click,
            args=(base_db_path.parent,),
        )

    if st.session_state.get("new_db_dialog_warning"):
        st.warning(st.session_state["new_db_dialog_warning"])

    raw_filename = st.text_input(
        "File name",
        key="new_db_filename",
    )

    save_as_type = st.selectbox(
        "Save as type",
        options=SAVE_AS_TYPES,
        key="new_db_save_as_type",
    )

    allow_overwrite = st.checkbox(
        "Overwrite if a file with this name already exists",
        value=False,
        key="new_db_overwrite",
    )

    btn_select, btn_cancel = st.columns(2)
    with btn_select:
        if st.button("Create", type="primary", key="btn_dialog_select_create", use_container_width=True):
            clean_name = raw_filename.strip()
            if not clean_name:
                st.error("Please enter a file name for the new SQLite database.")
                return

            selected_ext = SAVE_AS_EXT_MAP.get(save_as_type, ".db")
            candidate = Path(target_folder.strip() or ".").expanduser() / clean_name
            if candidate.suffix.lower() not in DB_EXTENSIONS:
                candidate = candidate.with_suffix(selected_ext)

            ok, message = _initialize_sqlite_file(candidate, overwrite=allow_overwrite)
            if ok:
                st.session_state["new_db_dialog_warning"] = ""
                st.session_state["new_db_created_message"] = message
                set_active_db_path(candidate)
                st.rerun()
            else:
                st.error(message)

    with btn_cancel:
        if st.button("Cancel", key="btn_dialog_cancel", use_container_width=True):
            st.session_state["new_db_dialog_warning"] = ""
            st.rerun()


def _apply_startup_styles() -> None:
    st.markdown(
        """
        <style>
        [data-testid="stHeader"] {
            display: none !important;
            height: 0 !important;
        }

        .block-container,
        [data-testid="stAppViewBlockContainer"] {
            padding-top: 1.25rem !important;
            padding-bottom: 1.25rem !important;
        }
        </style>
        """,
        unsafe_allow_html=True,
    )


def _render_db_startup_screen(db_path: Path | str | None = DEFAULT_DB_FILE) -> None:
    """Prompt the user to select an existing SQLite database or create a new one."""
    base_db_path = Path(db_path if db_path is not None else DEFAULT_DB_FILE).expanduser()
    if not base_db_path.is_absolute():
        base_db_path = base_db_path.resolve()

    _apply_startup_styles()

    header_left, header_right = st.columns([9, 1], vertical_alignment="center")
    with header_left:
        st.title("🏺🪙 Personal Finance & Budget Tracker")
    with header_right:
        if st.button(
            "⏻ Exit",
            key="btn_quit_startup_app",
            use_container_width=True,
            help="Stop Streamlit server & unlock project folder",
        ):
            _shutdown_app()

    st.caption("Select or create a SQLite database before opening the tracker.")

    st.session_state.setdefault("existing_db_custom_path_input", "")
    st.session_state.setdefault("db_dialog_warning", "")
    st.session_state.setdefault("new_db_folder_input", str(base_db_path.parent))

    mode = st.radio(
        "How would you like to start?",
        options=["Use Existing Database", "Create New SQLite Database"],
        key="db_startup_mode",
    )

    if mode == "Use Existing Database":
        st.subheader("Use Existing SQLite Database")

        file_col, file_btn_col = st.columns([4, 1], vertical_alignment="bottom")
        with file_col:
            custom_existing = st.text_input(
                "Enter an existing database file path",
                placeholder=str(base_db_path),
                key="existing_db_custom_path_input",
            )

        with file_btn_col:
            st.button(
                "Browse File",
                key="btn_pick_db_file",
                use_container_width=True,
                on_click=_on_browse_file_click,
                args=(base_db_path,),
            )

        if st.session_state.get("db_dialog_warning"):
            st.warning(st.session_state["db_dialog_warning"])

        if st.button("Open Selected Database", type="primary", key="btn_open_existing_db"):
            db_candidate = Path(custom_existing.strip()).expanduser()
            if not custom_existing.strip():
                st.error("Please enter or browse to a database file path.")
            elif not db_candidate.exists() or not db_candidate.is_file():
                st.error(f"Database file not found: `{db_candidate}`")
            else:
                set_active_db_path(db_candidate)
                st.session_state["db_dialog_warning"] = ""
                st.rerun()

    else:
        st.subheader("Create New SQLite Database")
        st.caption(f"Target folder: `{st.session_state.get('new_db_folder_input', str(base_db_path.parent))}`")

        if st.button("Create New File", type="primary", key="btn_open_new_db_dialog"):
            _open_new_db_folder_dialog(base_db_path)


def _apply_tab_line_button_styles() -> None:
    st.markdown(
        """
        <style>
        /* Hide default Streamlit header bar so it adds no extra top gap */
        [data-testid="stHeader"] {
            display: none !important;
            height: 0 !important;
        }

        /* Main content spacing */
        .block-container,
        [data-testid="stAppViewBlockContainer"] {
            padding-top: 3.6rem !important;
            padding-bottom: 1.25rem !important;
        }

        /* Fixed single-row navbar container across all panels */
        div[data-testid="stHorizontalBlock"]:has(
            div[data-testid="stRadio"]
        ) {
            position: fixed !important;
            top: 0 !important;
            left: 0 !important;
            right: 0 !important;
            z-index: 999999 !important;

            width: 100% !important;
            box-sizing: border-box !important;

            display: flex !important;
            flex-direction: row !important;
            flex-wrap: nowrap !important;
            align-items: center !important;
            justify-content: space-between !important;

            background: #ffffff !important;
            border-bottom: 1px solid #cbd5e1 !important;

            padding: 8px 24px !important;
            gap: 16px !important;

            box-shadow: 0 3px 10px rgba(15,23,42,0.10) !important;
            overflow-x: auto !important;
        }

        /* Reset Streamlit column width & spacing wrappers inside the navbar */
        div[data-testid="stHorizontalBlock"]:has(
            div[data-testid="stRadio"]
        ) > div {
            width: auto !important;
            min-width: 0 !important;
            margin: 0 !important;
            padding: 0 !important;
        }

        div[data-testid="stHorizontalBlock"]:has(
            div[data-testid="stRadio"]
        ) [data-testid="stVerticalBlock"],
        div[data-testid="stHorizontalBlock"]:has(
            div[data-testid="stRadio"]
        ) [data-testid="stMarkdown"],
        div[data-testid="stHorizontalBlock"]:has(
            div[data-testid="stRadio"]
        ) [data-testid="stMarkdownContainer"] {
            margin: 0 !important;
            padding: 0 !important;
            width: 100% !important;
        }

        /* Left title panel */
        div[data-testid="stHorizontalBlock"]:has(
            div[data-testid="stRadio"]
        ) > div:nth-child(1) {
            flex: 0 0 auto !important;
            display: flex !important;
            align-items: center !important;
        }

        /* Middle tracker status panel centered in the middle gap */
        div[data-testid="stHorizontalBlock"]:has(
            div[data-testid="stRadio"]
        ) > div:nth-child(2) {
            flex: 1 1 0 !important;
            display: flex !important;
            justify-content: center !important;
            align-items: center !important;
        }

        /* Right navigation panel pushed flush right */
        div[data-testid="stHorizontalBlock"]:has(
            div[data-testid="stRadio"]
        ) > div:nth-child(3) {
            flex: 0 0 auto !important;
            margin-left: auto !important;
            display: flex !important;
            align-items: center !important;
        }

        /* Far-right Quit button */
        div[data-testid="stHorizontalBlock"]:has(
            div[data-testid="stRadio"]
        ) > div:nth-child(4) {
            flex: 0 0 auto !important;
            display: flex !important;
            align-items: center !important;
        }

        /* Navigation radio group */
        div[data-testid="stRadio"] div[role="radiogroup"] {
            position: static !important;
            display: flex !important;
            flex-direction: row !important;
            flex-wrap: nowrap !important;
            justify-content: flex-end !important;
            align-items: center !important;
            gap: 8px !important;
            background: transparent !important;
            border: none !important;
            padding: 0 !important;
            margin: 0 !important;
        }

        /* Navigation buttons */
        div[data-testid="stRadio"] div[role="radiogroup"] > label {
            background: #ffffff !important;
            color: #1e293b !important;
            border: 1px solid #cbd5e1 !important;
            border-bottom: 3px solid transparent !important;
            border-radius: 8px !important;
            padding: 7px 12px !important;
            margin: 0 !important;
            white-space: nowrap !important;
            flex-shrink: 0 !important;
            cursor: pointer !important;
        }

        div[data-testid="stRadio"] div[role="radiogroup"] > label > div:first-child {
            display: none !important;
        }

        /* Hover */
        div[data-testid="stRadio"] div[role="radiogroup"] > label:hover {
            border-color: #93c5fd !important;
        }

        /* Selected tab */
        div[data-testid="stRadio"] div[role="radiogroup"] > label:has(input:checked) {
            background: #eff6ff !important;
            color: #1d4ed8 !important;
            font-weight: 600 !important;
            border-color: #93c5fd !important;
            border-bottom: 3px solid #2563eb !important;
        }

        /* Compact horizontal padding on smaller screens while keeping one row */
        @media (max-width: 900px) {
            div[data-testid="stHorizontalBlock"]:has(
                div[data-testid="stRadio"]
            ) {
                padding: 8px 12px !important;
                gap: 10px !important;
            }

            .block-container,
            [data-testid="stAppViewBlockContainer"] {
                padding-top: 3.6rem !important;
            }
        }
        </style>
        """,
        unsafe_allow_html=True,
    )


def main() -> None:
    st.set_page_config(
        page_title="Finance & Budget Tracker",
        layout="wide",
    )

    if not st.session_state.get("active_db_path"):
        _render_db_startup_screen(db_path=DEFAULT_DB_FILE)
        return

    db_path = str(get_active_db_path())
    print(f"Current DB Path: {db_path}")

    _apply_tab_line_button_styles()

    # Single-row top navigation bar
    nav_left, nav_center, nav_right, nav_quit = st.columns(
        [3, 2, 5, 1],
        vertical_alignment="center",
        gap="small",
    )

    with nav_left:
        st.markdown(
            """
            <div style="
                font-size: 19px;
                font-weight: 700;
                color: #1e3a8a;
                white-space: nowrap;
                padding: 0;
                margin: 0;
                line-height: 1.2;
            ">
                🏺🪙 Personal Finance & Budget Tracker
            </div>
            """,
            unsafe_allow_html=True,
        )

    with nav_center:
        db_name = Path(db_path).name
        current_fy = _get_current_fy()
        st.markdown(
            f"""
            <div style="
                width: 100%;
                font-size: 13px;
                font-weight: 500;
                color: #475569;
                white-space: nowrap;
                padding: 0;
                margin: 0;
                line-height: 1.2;
                text-align: center;
            " title="{db_path}">
                {current_fy} • {db_name}
            </div>
            """,
            unsafe_allow_html=True,
        )

    with nav_right:
        active_tab = st.radio(
            "Navigation",
            options=TAB_OPTIONS,
            horizontal=True,
            label_visibility="collapsed",
            key="main_nav_tab_buttons",
        )

    with nav_quit:
        if st.button("⏻ Exit", key="btn_quit_app", help="Stop Streamlit server & unlock project folder"):
            _shutdown_app()

    # Selected page
    if active_tab == "Expenses Table":
        render_table_tab(key_prefix="table_tab", db_path=Path(db_path))

    elif active_tab == "Dashboard":
        render_dashboard_tab(key_prefix="dash_tab", db_path=Path(db_path))

    elif active_tab == "Portfolio Summary":
        render_portfolio_tab(
            key_prefix="portfolio_tab",
            db_path=db_path,
        )

    elif active_tab == "Investments":
        render_investments_tab(key_prefix="investments_tab", db_path=db_path)

    elif active_tab == "Budgeting Template":
        render_template_tab(
            key_prefix="template_tab",
            db_path=db_path,
        )

    elif active_tab == "Eclectic":
        render_eclectic_tab(
            key_prefix="eclectic_tab",
            db_path=db_path,
        )


def _shutdown_app() -> None:
    """Clear session state, display a closing notice, and terminate the Streamlit server."""
    st.session_state.clear()
    st.toast("Shutting down server and releasing files...", icon="🛑")
    time.sleep(0.5)
    os._exit(0)


def _get_current_fy(today: date | None = None) -> str:
    """Return Indian Financial Year string (e.g., 'FY 2026-27') based on today's date."""
    current_date = today or date.today()
    start_year = current_date.year if current_date.month >= 4 else current_date.year - 1
    end_year_short = (start_year + 1) % 100
    return f"FY {start_year}-{end_year_short:02d}"


if __name__ == "__main__":
    main()