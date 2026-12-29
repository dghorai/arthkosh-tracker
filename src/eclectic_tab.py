# -*- coding: utf-8 -*-
from __future__ import annotations

import html
import json
from pathlib import Path
import sqlite3

import pandas as pd
import streamlit as st


NUM_COLS = 15
DATA_COLUMNS = [f"C{i}" for i in range(1, NUM_COLS + 1)]
DEFAULT_N_ROWS = 26

COLOR_OPTIONS: list[tuple[str, str | None]] = [
    ("Yellow", "#fff59d"),
    ("Green", "#c8e6c9"),
    ("Blue", "#bbdefb"),
    ("Amber", "#ffe0b2"),
    ("Rose", "#ffcdd2"),
    ("Mint", "#b2dfdb"),
    ("None (Clear)", None),
]

HEX_TO_NAME: dict[str, str] = {
    hex_val.lower(): label
    for label, hex_val in COLOR_OPTIONS
    if hex_val is not None
}


def _apply_compact_eclectic_styles() -> None:
    """Apply a 1-row top gap and compact vertical/element spacing for the Eclectic tab."""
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

        .ecl-top-header {
            font-size: 1.3rem;
            font-weight: 700;
            line-height: 1.45rem;
            margin: 0 0 0.3rem 0 !important;
            padding-top: 0.25rem !important;
        }

        div[data-testid="stHorizontalBlock"] {
            align-items: center !important;
            margin-top: 0 !important;
            margin-bottom: 0.2rem !important;
            gap: 0.4rem !important;
        }

        div[data-testid="stButton"] > button {
            margin: 0 !important;
            height: 2.05rem;
            line-height: 1.15;
            padding-top: 0.2rem;
            padding-bottom: 0.2rem;
            white-space: nowrap;
        }

        div[data-testid="stSelectbox"] {
            margin-bottom: 0 !important;
        }

        div[data-testid="stSelectbox"] > div > div {
            min-height: 2.05rem !important;
        }

        div[data-testid="stToggle"] {
            display: flex !important;
            justify-content: flex-end !important;
            margin-top: 0 !important;
            margin-bottom: 0 !important;
            padding-top: 0 !important;
        }

        div[data-testid="stToggle"] > label {
            margin-bottom: 0 !important;
            justify-content: flex-end !important;
        }

        iframe {
            display: block !important;
            margin-top: 0 !important;
            margin-bottom: 0 !important;
        }
        </style>
        """,
        unsafe_allow_html=True,
    )


def _get_conn(db_path: str | Path = None) -> sqlite3.Connection:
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
    conn.execute("CREATE TABLE IF NOT EXISTS categories (name TEXT PRIMARY KEY)")
    conn.commit()
    return conn


def _normalize_eclectic_df(
    df: pd.DataFrame | None,
    min_rows: int = DEFAULT_N_ROWS,
) -> pd.DataFrame:
    target_min_rows = max(1, int(min_rows))

    if df is None or df.empty:
        data = {col: [""] * target_min_rows for col in DATA_COLUMNS}
        out = pd.DataFrame(data, columns=DATA_COLUMNS)
    else:
        out = df.copy()
        for idx, col in enumerate(DATA_COLUMNS, start=1):
            if col not in out.columns:
                legacy_col = f"Col {idx}"
                out[col] = out[legacy_col] if legacy_col in out.columns else ""
        out = out[DATA_COLUMNS]
        for col in DATA_COLUMNS:
            out[col] = out[col].fillna("").astype(str)

    out = out.reset_index(drop=True)
    out.index = range(1, len(out) + 1)
    return out


def _normalize_color_map(
    raw_map: dict | None,
    row_count: int,
) -> dict[str, dict[str, str]]:
    """Return {str(row_idx): {col_name: hex_color}} filtered to valid rows and cols."""
    cleaned: dict[str, dict[str, str]] = {}
    if not isinstance(raw_map, dict):
        return cleaned

    for r_key, cols in raw_map.items():
        try:
            r_num = int(r_key)
        except (TypeError, ValueError):
            continue
        if r_num < 1 or r_num > row_count or not isinstance(cols, dict):
            continue
        valid_cols = {
            c: hex_val
            for c, hex_val in cols.items()
            if c in DATA_COLUMNS and isinstance(hex_val, str) and hex_val.strip()
        }
        if valid_cols:
            cleaned[str(r_num)] = valid_cols
    return cleaned


def _apply_range_color(
    color_map: dict[str, dict[str, str]],
    start_row: int,
    end_row: int,
    start_col: str,
    end_col: str,
    hex_val: str | None,
    row_count: int,
) -> dict[str, dict[str, str]]:
    if row_count <= 0:
        return {}

    r_lo = max(1, min(int(start_row), int(end_row)))
    r_hi = min(row_count, max(int(start_row), int(end_row)))

    c_start_idx = DATA_COLUMNS.index(start_col) if start_col in DATA_COLUMNS else 0
    c_end_idx = DATA_COLUMNS.index(end_col) if end_col in DATA_COLUMNS else len(DATA_COLUMNS) - 1
    c_lo, c_hi = min(c_start_idx, c_end_idx), max(c_start_idx, c_end_idx)
    target_cols = DATA_COLUMNS[c_lo : c_hi + 1]

    updated = {k: dict(v) for k, v in color_map.items()}
    for r_num in range(r_lo, r_hi + 1):
        r_key = str(r_num)
        for col_name in target_cols:
            if hex_val is None:
                if r_key in updated:
                    updated[r_key].pop(col_name, None)
            else:
                updated.setdefault(r_key, {})[col_name] = hex_val
        if r_key in updated and not updated[r_key]:
            updated.pop(r_key, None)

    return _normalize_color_map(updated, row_count=row_count)


def _delete_row_and_shift_colors(
    df: pd.DataFrame,
    color_map: dict[str, dict[str, str]],
    del_row: int,
) -> tuple[pd.DataFrame, dict[str, dict[str, str]]]:
    norm = _normalize_eclectic_df(df, min_rows=0)
    if len(norm) <= 1 or del_row < 1 or del_row > len(norm):
        return norm, _normalize_color_map(color_map, row_count=len(norm))

    remaining = norm.drop(index=del_row).reset_index(drop=True)
    remaining.index = range(1, len(remaining) + 1)

    shifted_colors: dict[str, dict[str, str]] = {}
    for r_key, cols in color_map.items():
        try:
            r_num = int(r_key)
        except (TypeError, ValueError):
            continue
        if r_num < del_row:
            shifted_colors[str(r_num)] = dict(cols)
        elif r_num > del_row:
            shifted_colors[str(r_num - 1)] = dict(cols)

    return remaining, _normalize_color_map(shifted_colors, row_count=len(remaining))


def _append_blank_row(df: pd.DataFrame) -> pd.DataFrame:
    base = _normalize_eclectic_df(df, min_rows=0)
    blank_row = pd.DataFrame([{col: "" for col in DATA_COLUMNS}], columns=DATA_COLUMNS)
    combined = pd.concat([base, blank_row], ignore_index=True)
    combined.index = range(1, len(combined) + 1)
    return combined


def _compute_grid_total(df: pd.DataFrame) -> float:
    """Sum numeric values entered across C1..C15."""
    total = 0.0
    for col in DATA_COLUMNS:
        if col in df.columns:
            numeric_series = pd.to_numeric(df[col], errors="coerce").fillna(0.0)
            total += float(numeric_series.sum())
    return total


def _load_eclectic_from_sqlite(conn: sqlite3.Connection, scope_key: str) -> pd.DataFrame | None:
    cur = conn.execute(
        "SELECT columns_json, rows_json FROM planning_table_snapshots WHERE scope_key = ?",
        (scope_key,),
    )
    row = cur.fetchone()
    if row is None:
        return None

    records = json.loads(row[1])
    if not records:
        return pd.DataFrame(columns=DATA_COLUMNS)
    df = pd.DataFrame(records)
    return _normalize_eclectic_df(df, min_rows=0)


def _load_colors_from_sqlite(
    conn: sqlite3.Connection,
    color_scope_key: str,
    row_count: int,
) -> dict[str, dict[str, str]]:
    cur = conn.execute(
        "SELECT rows_json FROM planning_table_snapshots WHERE scope_key = ?",
        (color_scope_key,),
    )
    row = cur.fetchone()
    if row is None:
        return {}
    try:
        parsed = json.loads(row[0])
    except (TypeError, json.JSONDecodeError):
        return {}
    return _normalize_color_map(parsed, row_count=row_count)


def _save_eclectic_to_sqlite(
    key_prefix: str,
    df: pd.DataFrame,
    color_map: dict[str, dict[str, str]] | None = None,
    db_path: str | Path = None,
) -> None:
    norm = _normalize_eclectic_df(df, min_rows=0)
    payload_rows = norm.to_dict(orient="records")
    scope_key = f"{key_prefix}_items"
    color_scope_key = f"{key_prefix}_colors"
    clean_colors = _normalize_color_map(color_map, row_count=len(norm))

    conn = _get_conn(db_path=db_path)
    try:
        with conn:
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
                    json.dumps(list(norm.columns)),
                    json.dumps(payload_rows, default=str),
                ),
            )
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
                    color_scope_key,
                    json.dumps(["row", "column", "color"]),
                    json.dumps(clean_colors),
                ),
            )
    finally:
        conn.close()


def _default_eclectic_df(n_rows: int = DEFAULT_N_ROWS) -> pd.DataFrame:
    return _normalize_eclectic_df(None, min_rows=n_rows)


def _render_total_banner(
    total_amt: float,
    row_count: int,
    colored_count: int,
    status_note: str = "",
) -> None:
    note_part = f" · {html.escape(status_note)}" if status_note else ""
    st.markdown(
        "<div style='background-color: #f1f3f4; color: #202124; "
        "border-left: 5px solid #5f6368; padding: 5px 10px; "
        f"border-radius: 6px; font-weight: 600; margin: 2px 0; font-size: 0.9rem;'>"
        f"Eclectic ({row_count} rows × {NUM_COLS} cols) — Numeric Total: {total_amt:,.2f}"
        f" · Colored Cells: {colored_count}{note_part}</div>",
        unsafe_allow_html=True,
    )


def _consume_inline_cell_edit(key_prefix: str, db_path: str | Path) -> None:
    """Apply any inline cell edit passed via query params from the editable color table."""
    param_key = f"{key_prefix}_edit"
    raw_edit = st.query_params.get(param_key)
    if not raw_edit:
        return

    try:
        payload = json.loads(raw_edit)
        r_num = int(payload.get("row", 0))
        col_name = str(payload.get("col", ""))
        new_val = str(payload.get("val", ""))
    except (TypeError, ValueError, json.JSONDecodeError):
        st.query_params.pop(param_key, None)
        return

    st.query_params.pop(param_key, None)

    state_key = f"{key_prefix}_df"
    color_state_key = f"{key_prefix}_colors"
    status_key = f"{key_prefix}_color_status"

    current_df = _normalize_eclectic_df(st.session_state.get(state_key), min_rows=0)
    current_colors = _normalize_color_map(
        st.session_state.get(color_state_key), row_count=len(current_df)
    )

    if r_num in current_df.index and col_name in current_df.columns:
        if str(current_df.loc[r_num, col_name]) != new_val:
            updated_df = current_df.copy()
            updated_df.loc[r_num, col_name] = new_val
            updated_df = _normalize_eclectic_df(updated_df, min_rows=0)
            st.session_state[state_key] = updated_df
            st.session_state[status_key] = f"Updated R{r_num}, {col_name}"
            _save_eclectic_to_sqlite(
                key_prefix=key_prefix,
                df=updated_df,
                color_map=current_colors,
                db_path=db_path,
            )


def _estimate_wrapped_table_height(df: pd.DataFrame, *, fit_to_width: bool = False) -> int:
    """Estimate frame height tightly around the table and horizontal scrollbar."""
    total_px = 30.0
    for _, row in df.iterrows():
        max_lines = 1.0
        for col in DATA_COLUMNS:
            text = str(row[col])
            if not text:
                continue
            explicit_lines = text.splitlines() or [text]
            wrapped_lines = sum(max(1.0, len(line) / 14.0) for line in explicit_lines)
            if wrapped_lines > max_lines:
                max_lines = wrapped_lines
        total_px += max(24.0, max_lines * 16.0 + 4.0)
    scroller_px = 0.0 if fit_to_width else 14.0
    return int(min(1800, max(320, total_px + scroller_px)))


def _render_html_frame(doc_html: str, height: int) -> None:
    """Render an HTML/JS iframe using st.iframe with fallback for older Streamlit versions."""
    if hasattr(st, "iframe"):
        st.iframe(doc_html, height=height)
        return
    import streamlit.components.v1 as components  # type: ignore

    components.html(doc_html, height=height, scrolling=False)


def _render_editable_color_table(
    key_prefix: str,
    df: pd.DataFrame,
    color_map: dict[str, dict[str, str]],
    *,
    fit_to_width: bool = False,
) -> None:
    """Render an inline-editable C1..C15 color table with sticky row numbers and arrow navigation."""
    if fit_to_width:
        hdr_style = (
            "border:1px solid #d1d5db; padding:3px 2px; background:#f8fafc; "
            "color:#111827; font-size:0.68rem; text-align:center; overflow-wrap:anywhere;"
        )
        cell_base = (
            "padding:3px 3px; font-size:0.68rem; line-height:1.25; "
            "white-space:pre-wrap; overflow-wrap:anywhere; word-break:break-word; "
            "vertical-align:top; outline:none;"
        )
        wrap_overflow = "overflow-x:hidden;"
        wrap_pad_bottom = "0px"
        table_layout_css = "table-layout:fixed;"
    else:
        hdr_style = (
            "border:1px solid #d1d5db; padding:4px 6px; background:#f8fafc; "
            "color:#111827; font-size:0.75rem; text-align:center; min-width:86px;"
        )
        cell_base = (
            "padding:3px 6px; font-size:0.75rem; line-height:1.3; "
            "white-space:pre-wrap; overflow-wrap:anywhere; word-break:break-word; "
            "vertical-align:top; outline:none;"
        )
        wrap_overflow = "overflow-x:auto;"
        wrap_pad_bottom = "2px"
        table_layout_css = "table-layout:auto;"

    header_cells = (
        "<th class='sticky-col sticky-hdr' style='border:1px solid #d1d5db; padding:4px 4px; background:#f1f5f9; "
        "color:#111827; font-size:0.72rem; text-align:center; width:36px; min-width:36px;'>#</th>"
        + "".join(
            f"<th style='{hdr_style}'>{html.escape(col)}</th>"
            for col in DATA_COLUMNS
        )
    )
    body_rows: list[str] = []
    for r_idx, row in df.iterrows():
        row_colors = color_map.get(str(r_idx), {})
        tds: list[str] = [
            f"<td tabindex='0' data-row='{r_idx}' data-col-idx='-1' class='sticky-col' "
            f"style='border:1px solid #d1d5db; padding:3px 4px; font-size:0.72rem; "
            f"background:#f8fafc; color:#4b5563; font-weight:600; text-align:center; vertical-align:top; outline:none;'>{r_idx}</td>"
        ]
        for c_idx, col in enumerate(DATA_COLUMNS):
            val_str = html.escape(str(row[col]))
            bg_hex = row_colors.get(col)
            cell_style = (
                f"border:1px solid #9ca3af; {cell_base} "
                f"background-color:{html.escape(bg_hex)}; color:#111827; font-weight:700;"
                if bg_hex
                else f"border:1px solid #d1d5db; {cell_base} "
                "background-color:#ffffff; color:#1f2937;"
            )
            tds.append(
                f"<td contenteditable='true' data-row='{r_idx}' data-col='{html.escape(col)}' "
                f"data-col-idx='{c_idx}' style='{cell_style}'>{val_str}</td>"
            )
        body_rows.append(f"<tr>{''.join(tds)}</tr>")

    table_id = f"{key_prefix}_color_grid"
    param_key_js = json.dumps(f"{key_prefix}_edit")
    num_rows_js = len(df)
    num_cols_js = len(DATA_COLUMNS)
    initial_height = _estimate_wrapped_table_height(df, fit_to_width=fit_to_width)

    doc_html = f"""
    <!DOCTYPE html>
    <html>
    <head>
      <meta charset="utf-8" />
      <style>
        body {{
          margin: 0;
          padding: 0;
          font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, sans-serif;
          background: transparent;
        }}
        .grid-wrap {{
          {wrap_overflow}
          overflow-y: visible;
          padding-bottom: {wrap_pad_bottom};
          border: 1px solid #d1d5db;
          border-radius: 6px;
          background: #ffffff;
          outline: none;
        }}
        table {{
          width: 100%;
          {table_layout_css}
          border-collapse: separate;
          border-spacing: 0;
        }}
        .sticky-col {{
          position: sticky;
          left: 0;
          z-index: 2;
          box-shadow: 2px 0 4px rgba(15, 23, 42, 0.06);
        }}
        .sticky-hdr {{
          z-index: 3;
        }}
        td[contenteditable="true"]:focus,
        td[tabindex="0"]:focus {{
          box-shadow: inset 0 0 0 2px #2563eb;
        }}
      </style>
    </head>
    <body>
      <div class="grid-wrap" id="{html.escape(table_id)}_wrap" tabindex="0">
        <table id="{html.escape(table_id)}">
          <thead><tr>{header_cells}</tr></thead>
          <tbody>{''.join(body_rows)}</tbody>
        </table>
      </div>
      <script>
        (function() {{
          const table = document.getElementById({json.dumps(table_id)});
          const wrap = document.getElementById({json.dumps(table_id + "_wrap")});
          if (!table || !wrap) return;
          const paramKey = {param_key_js};
          const maxRow = {num_rows_js};
          const maxColIdx = {num_cols_js} - 1;

          const cellLookup = new Map();
          table.querySelectorAll("td[data-row][data-col-idx]").forEach((td) => {{
            const r = Number(td.getAttribute("data-row"));
            const ci = Number(td.getAttribute("data-col-idx"));
            cellLookup.set(r + ":" + ci, td);
          }});

          function syncFrameHeight() {{
            const h = Math.max(280, wrap.getBoundingClientRect().height);
            if (window.frameElement) {{
              window.frameElement.style.height = h + "px";
            }}
          }}

          function commitCell(cell) {{
            if (!cell || !cell.matches('td[contenteditable="true"]')) return;
            const r = Number(cell.getAttribute("data-row"));
            const c = cell.getAttribute("data-col");
            const val = cell.innerText.replace(/\\r/g, "").trim();
            syncFrameHeight();
            const payload = JSON.stringify({{ row: r, col: c, val: val }});
            try {{
              const url = new URL(window.parent.location.href);
              url.searchParams.set(paramKey, payload);
              window.parent.history.replaceState({{}}, "", url.toString());
              window.parent.dispatchEvent(new PopStateEvent("popstate"));
            }} catch (e) {{}}
          }}

          function isCaretAtEdge(cell, dir) {{
            const sel = window.getSelection();
            if (!sel || sel.rangeCount === 0) return true;
            const range = sel.getRangeAt(0);
            if (!range.collapsed) return false;
            const fullText = cell.innerText || "";
            if (!fullText.length) return true;
            const probe = range.cloneRange();
            if (dir === "left") {{
              probe.setStart(cell, 0);
              return probe.toString().length === 0;
            }} else {{
              probe.setEnd(cell, cell.childNodes.length);
              return probe.toString().length === 0;
            }}
          }}

          function ensureCellVisibleInParent(target) {{
            try {{
              if (!window.frameElement || !window.parent) return;
              const frameRect = window.frameElement.getBoundingClientRect();
              const cellRect = target.getBoundingClientRect();
              const topInParent = frameRect.top + cellRect.top;
              const bottomInParent = frameRect.top + cellRect.bottom;
              const vh = window.parent.innerHeight || 0;
              const pad = 48;
              if (topInParent < pad) {{
                window.parent.scrollBy({{ top: topInParent - pad, left: 0, behavior: "auto" }});
              }} else if (bottomInParent > vh - pad) {{
                window.parent.scrollBy({{ top: bottomInParent - (vh - pad), left: 0, behavior: "auto" }});
              }}
            }} catch (e) {{}}
          }}

          function focusCell(r, ci, resetLeftIfFirstCol) {{
            const clampedR = Math.max(1, Math.min(maxRow, r));
            const clampedCi = Math.max(0, Math.min(maxColIdx, ci));
            const target = cellLookup.get(clampedR + ":" + clampedCi);
            if (!target) return;
            if (resetLeftIfFirstCol && clampedCi === 0) {{
              wrap.scrollLeft = 0;
            }}
            target.focus({{ preventScroll: true }});
            if (!(resetLeftIfFirstCol && clampedCi === 0)) {{
              target.scrollIntoView({{ block: "nearest", inline: "nearest" }});
            }}
            ensureCellVisibleInParent(target);
          }}

          function handleArrowStep(ev) {{
            if (ev.metaKey || ev.ctrlKey || ev.shiftKey) return;
            const key = ev.key;
            if (!["ArrowLeft", "ArrowRight", "ArrowUp", "ArrowDown"].includes(key)) return;

            const active = document.activeElement;
            const isEditable = Boolean(active && active.matches('td[contenteditable="true"]'));
            const curR = active && active.hasAttribute("data-row") ? Number(active.getAttribute("data-row")) : 1;
            const curCi = active && active.hasAttribute("data-col-idx") ? Number(active.getAttribute("data-col-idx")) : 0;
            const baseCi = Math.max(0, curCi);

            if (key === "ArrowLeft") {{
              if (!isEditable || ev.altKey || isCaretAtEdge(active, "left")) {{
                ev.preventDefault();
                focusCell(curR, baseCi - 1, baseCi <= 0);
              }}
            }} else if (key === "ArrowRight") {{
              if (!isEditable || ev.altKey || isCaretAtEdge(active, "right")) {{
                ev.preventDefault();
                focusCell(curR, baseCi + 1, false);
              }}
            }} else if (key === "ArrowUp") {{
              ev.preventDefault();
              focusCell(curR - 1, baseCi, false);
            }} else if (key === "ArrowDown") {{
              ev.preventDefault();
              focusCell(curR + 1, baseCi, false);
            }}
          }}

          table.querySelectorAll('td[contenteditable="true"]').forEach((cell) => {{
            cell.addEventListener("input", syncFrameHeight);
            cell.addEventListener("blur", () => commitCell(cell));
            cell.addEventListener("keydown", (ev) => {{
              if (ev.key === "Enter" && !ev.shiftKey) {{
                ev.preventDefault();
                cell.blur();
                return;
              }}
              handleArrowStep(ev);
            }});
          }});

          table.querySelectorAll('td[tabindex="0"]').forEach((gutterCell) => {{
            gutterCell.addEventListener("keydown", handleArrowStep);
          }});

          document.addEventListener("keydown", (ev) => {{
            if (document.activeElement && document.activeElement.matches("td[data-row]")) return;
            handleArrowStep(ev);
          }});

          if (typeof ResizeObserver !== "undefined") {{
            const ro = new ResizeObserver(syncFrameHeight);
            ro.observe(wrap);
          }}
          window.addEventListener("load", syncFrameHeight);
          setTimeout(syncFrameHeight, 50);
        }})();
      </script>
    </body>
    </html>
    """
    _render_html_frame(doc_html, height=initial_height)


def _handle_apply_color_range(key_prefix: str, db_path: str | Path) -> None:
    state_key = f"{key_prefix}_df"
    color_state_key = f"{key_prefix}_colors"
    status_key = f"{key_prefix}_color_status"
    picker_key = f"{key_prefix}_color_picker"
    r_from_key = f"{key_prefix}_range_row_from"
    r_to_key = f"{key_prefix}_range_row_to"
    c_from_key = f"{key_prefix}_range_col_from"
    c_to_key = f"{key_prefix}_range_col_to"

    current_df = _normalize_eclectic_df(st.session_state.get(state_key), min_rows=0)
    current_colors = _normalize_color_map(
        st.session_state.get(color_state_key), row_count=len(current_df)
    )

    r_from = int(st.session_state.get(r_from_key, 1))
    r_to = int(st.session_state.get(r_to_key, min(3, len(current_df))))
    c_from = str(st.session_state.get(c_from_key, DATA_COLUMNS[0]))
    c_to = str(st.session_state.get(c_to_key, DATA_COLUMNS[min(9, len(DATA_COLUMNS) - 1)]))
    chosen_label = str(st.session_state.get(picker_key, "Yellow"))

    label_to_hex = dict(COLOR_OPTIONS)
    hex_val = label_to_hex.get(chosen_label, "#fff59d")

    updated_colors = _apply_range_color(
        color_map=current_colors,
        start_row=r_from,
        end_row=r_to,
        start_col=c_from,
        end_col=c_to,
        hex_val=hex_val,
        row_count=len(current_df),
    )

    r_lo, r_hi = min(r_from, r_to), max(r_from, r_to)
    c_i1 = DATA_COLUMNS.index(c_from) if c_from in DATA_COLUMNS else 0
    c_i2 = DATA_COLUMNS.index(c_to) if c_to in DATA_COLUMNS else len(DATA_COLUMNS) - 1
    c_lo_name, c_hi_name = DATA_COLUMNS[min(c_i1, c_i2)], DATA_COLUMNS[max(c_i1, c_i2)]

    st.session_state[state_key] = current_df
    st.session_state[color_state_key] = updated_colors
    st.session_state[status_key] = (
        f"Cleared R{r_lo}..R{r_hi}, {c_lo_name}..{c_hi_name}"
        if hex_val is None
        else f"Set R{r_lo}..R{r_hi}, {c_lo_name}..{c_hi_name} to {chosen_label}"
    )
    _save_eclectic_to_sqlite(
        key_prefix=key_prefix,
        df=current_df,
        color_map=updated_colors,
        db_path=db_path,
    )


def _handle_delete_row(key_prefix: str, db_path: str | Path) -> None:
    state_key = f"{key_prefix}_df"
    color_state_key = f"{key_prefix}_colors"
    status_key = f"{key_prefix}_color_status"
    del_row_key = f"{key_prefix}_delete_row_select"

    current_df = _normalize_eclectic_df(st.session_state.get(state_key), min_rows=0)
    current_colors = _normalize_color_map(
        st.session_state.get(color_state_key), row_count=len(current_df)
    )
    if len(current_df) <= 1:
        st.session_state[status_key] = "At least 1 row is required"
        return

    del_row = int(st.session_state.get(del_row_key, len(current_df)))
    updated_df, updated_colors = _delete_row_and_shift_colors(
        df=current_df,
        color_map=current_colors,
        del_row=del_row,
    )
    st.session_state[state_key] = updated_df
    st.session_state[color_state_key] = updated_colors
    st.session_state[del_row_key] = min(del_row, len(updated_df))
    st.session_state[status_key] = f"Deleted row {del_row}"
    _save_eclectic_to_sqlite(
        key_prefix=key_prefix,
        df=updated_df,
        color_map=updated_colors,
        db_path=db_path,
    )


def _handle_reset_colors(key_prefix: str, db_path: str | Path) -> None:
    state_key = f"{key_prefix}_df"
    color_state_key = f"{key_prefix}_colors"
    status_key = f"{key_prefix}_color_status"
    picker_key = f"{key_prefix}_color_picker"

    current_df = _normalize_eclectic_df(st.session_state.get(state_key), min_rows=0)
    st.session_state[state_key] = current_df
    st.session_state[color_state_key] = {}
    st.session_state[picker_key] = "None (Clear)"
    st.session_state[status_key] = "Cleared all colors"
    _save_eclectic_to_sqlite(
        key_prefix=key_prefix,
        df=current_df,
        color_map={},
        db_path=db_path,
    )


def init_eclectic_state(
    key_prefix: str = "eclectic",
    db_path: str | Path = None,
    n_rows: int = DEFAULT_N_ROWS,
) -> None:
    state_key = f"{key_prefix}_df"
    color_state_key = f"{key_prefix}_colors"

    if state_key in st.session_state:
        norm_df = _normalize_eclectic_df(st.session_state[state_key], min_rows=0)
        st.session_state[state_key] = norm_df
        st.session_state[color_state_key] = _normalize_color_map(
            st.session_state.get(color_state_key), row_count=len(norm_df)
        )
        return

    conn = _get_conn(db_path=db_path)
    try:
        loaded = _load_eclectic_from_sqlite(conn, f"{key_prefix}_items")
        norm_df = (
            _normalize_eclectic_df(loaded, min_rows=0)
            if loaded is not None
            else _default_eclectic_df(n_rows=n_rows)
        )
        st.session_state[state_key] = norm_df
        st.session_state[color_state_key] = _load_colors_from_sqlite(
            conn, f"{key_prefix}_colors", row_count=len(norm_df)
        )
    finally:
        conn.close()


def _count_colored_cells(color_map: dict[str, dict[str, str]]) -> int:
    return sum(len(cols) for cols in color_map.values())


def render_eclectic_tab(
    key_prefix: str = "eclectic",
    db_path: str | Path = None,
    n_rows: int = DEFAULT_N_ROWS,
) -> None:
    init_eclectic_state(key_prefix=key_prefix, db_path=db_path, n_rows=n_rows)
    _consume_inline_cell_edit(key_prefix=key_prefix, db_path=db_path)
    _apply_compact_eclectic_styles()

    state_key = f"{key_prefix}_df"
    color_state_key = f"{key_prefix}_colors"
    status_key = f"{key_prefix}_color_status"

    st.markdown(
        "<div class='ecl-top-header'>Eclectic</div>",
        unsafe_allow_html=True,
    )

    current_df = _normalize_eclectic_df(st.session_state[state_key], min_rows=0)
    current_colors = _normalize_color_map(
        st.session_state.get(color_state_key), row_count=len(current_df)
    )
    status_note = str(st.session_state.get(status_key, ""))
    total_amt = _compute_grid_total(current_df)

    row_options = list(range(1, len(current_df) + 1))
    del_row_key = f"{key_prefix}_delete_row_select"
    if del_row_key not in st.session_state or st.session_state[del_row_key] not in row_options:
        st.session_state[del_row_key] = len(current_df)

    top_bar_left, top_bar_add, top_bar_del_sel, top_bar_del_btn = st.columns([4.4, 0.85, 0.75, 1.0])
    with top_bar_left:
        _render_total_banner(
            total_amt,
            len(current_df),
            _count_colored_cells(current_colors),
            status_note=status_note,
        )
    with top_bar_add:
        if st.button("+ Add Row", key=f"{key_prefix}_add_row_btn", width="stretch"):
            expanded_df = _append_blank_row(current_df)
            st.session_state[state_key] = expanded_df
            st.session_state[del_row_key] = len(expanded_df)
            st.session_state[status_key] = f"Added row {len(expanded_df)}"
            _save_eclectic_to_sqlite(
                key_prefix=key_prefix,
                df=expanded_df,
                color_map=current_colors,
                db_path=db_path,
            )
            st.rerun()
    with top_bar_del_sel:
        st.selectbox(
            "Delete Row Number",
            options=row_options,
            key=del_row_key,
            label_visibility="collapsed",
        )
    with top_bar_del_btn:
        st.button(
            "Delete Row",
            key=f"{key_prefix}_delete_row_btn",
            width="stretch",
            disabled=len(current_df) <= 1,
            on_click=_handle_delete_row,
            args=(key_prefix, db_path),
        )

    picker_key = f"{key_prefix}_color_picker"
    option_labels = [label for label, _ in COLOR_OPTIONS]
    if picker_key not in st.session_state:
        st.session_state[picker_key] = "Yellow"

    default_to_row = min(3, len(current_df))
    default_to_col = DATA_COLUMNS[min(9, len(DATA_COLUMNS) - 1)]

    controls_cols = st.columns([0.9, 0.9, 0.9, 0.9, 1.3, 1.0, 0.95])
    with controls_cols[0]:
        st.selectbox(
            "From Row",
            options=row_options,
            index=0,
            key=f"{key_prefix}_range_row_from",
            label_visibility="collapsed",
        )
    with controls_cols[1]:
        st.selectbox(
            "To Row",
            options=row_options,
            index=row_options.index(default_to_row),
            key=f"{key_prefix}_range_row_to",
            label_visibility="collapsed",
        )
    with controls_cols[2]:
        st.selectbox(
            "From Col",
            options=DATA_COLUMNS,
            index=0,
            key=f"{key_prefix}_range_col_from",
            label_visibility="collapsed",
        )
    with controls_cols[3]:
        st.selectbox(
            "To Col",
            options=DATA_COLUMNS,
            index=DATA_COLUMNS.index(default_to_col),
            key=f"{key_prefix}_range_col_to",
            label_visibility="collapsed",
        )
    with controls_cols[4]:
        st.selectbox(
            "Color",
            options=option_labels,
            key=picker_key,
            label_visibility="collapsed",
        )
    with controls_cols[5]:
        st.button(
            "Apply",
            key=f"{key_prefix}_apply_range_btn",
            width="stretch",
            on_click=_handle_apply_color_range,
            args=(key_prefix, db_path),
        )
    with controls_cols[6]:
        st.button(
            "Reset All",
            key=f"{key_prefix}_clear_colors_btn",
            width="stretch",
            on_click=_handle_reset_colors,
            args=(key_prefix, db_path),
        )

    fit_toggle_key = f"{key_prefix}_fit_to_width"
    if fit_toggle_key not in st.session_state:
        st.session_state[fit_toggle_key] = True

    _render_editable_color_table(
        key_prefix=key_prefix,
        df=current_df,
        color_map=current_colors,
        fit_to_width=bool(st.session_state[fit_toggle_key]),
    )

    _, toggle_col = st.columns([15.8, 2.2], vertical_alignment="center", gap="small")
    with toggle_col:
        st.toggle(
            "Fit to Width",
            key=fit_toggle_key,
            help="On: fit all C1..C15 columns inside container width. Off: allow horizontal scrolling.",
        )