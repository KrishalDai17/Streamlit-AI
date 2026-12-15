"""Production Logs & Diagnostic Inspector page."""

from __future__ import annotations

import streamlit as st

import config
from database.db import Database


def render_logs_page(db: Database) -> None:
    st.markdown(
        """
        <div class="ms-hero">
            <h1>Production & Error Logs</h1>
            <p>Inspect SQLite pipeline events, error diagnostics, and rotating log file entries.</p>
        </div>
        """,
        unsafe_allow_html=True,
    )

    f1, f2, f3 = st.columns([2, 2, 2])
    with f1:
        lvl = st.selectbox("Level", ["All", "INFO", "WARNING", "ERROR"])
    with f2:
        stage = st.selectbox(
            "Stage",
            ["All", "research", "scriptwriter", "voice", "video_editor", "review", "youtube", "scheduler", "system"],
        )
    with f3:
        st.write("")
        st.write("")
        if st.button("Clear SQLite Logs", use_container_width=True):
            db.clear_logs()
            st.success("Database logs cleared.")
            st.rerun()

    logs = db.list_logs(level=lvl, stage=stage, limit=200)
    if not logs:
        st.info("No log entries match the current filter.")
    else:
        st.dataframe(logs, use_container_width=True, hide_index=True)

    with st.expander("File Log Tail (logs/moneystories.log)"):
        if config.LOG_FILE.is_file():
            lines = config.LOG_FILE.read_text(encoding="utf-8", errors="replace").splitlines()
            st.code("\n".join(lines[-80:]), language="text")
        else:
            st.caption("Log file not created yet.")
