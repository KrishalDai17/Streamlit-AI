"""MoneyStories AI — Streamlit Dashboard Entrypoint."""

from __future__ import annotations

import sys
from pathlib import Path

import streamlit as st

BASE_DIR = Path(__file__).resolve().parent
if str(BASE_DIR) not in sys.path:
    sys.path.insert(0, str(BASE_DIR))

import config  # noqa: E402
from dashboard.approved import render_approved_page  # noqa: E402
from dashboard.calendar import render_calendar_page  # noqa: E402
from dashboard.generate import render_generate_page  # noqa: E402
from dashboard.logs import render_logs_page  # noqa: E402
from dashboard.overview import render_overview_page  # noqa: E402
from dashboard.production import render_production_page  # noqa: E402
from dashboard.published import render_published_page  # noqa: E402
from dashboard.research import render_research_page  # noqa: E402
from dashboard.review import render_review_page  # noqa: E402
from dashboard.settings import render_settings_page  # noqa: E402
from dashboard.theme import inject_theme  # noqa: E402
from database.db import get_db  # noqa: E402

PAGES = [
    "Overview",
    "Generate Stories",
    "Research",
    "Video Production",
    "Review Videos",
    "Approved Videos",
    "Published Videos",
    "Content Calendar",
    "Settings",
    "Logs",
]


def main() -> None:
    config.setup_logging()
    db = get_db()
    settings = db.get_all_settings()

    st.set_page_config(
        page_title=config.APP_NAME,
        page_icon="🎬",
        layout="wide",
        initial_sidebar_state="expanded",
    )

    inject_theme(settings.get("theme", "dark"))

    if "nav_page" not in st.session_state or st.session_state["nav_page"] not in PAGES:
        st.session_state["nav_page"] = "Overview"

    metrics = db.get_dashboard_metrics()

    with st.sidebar:
        st.markdown(f"## 🎬 {config.APP_NAME}")
        st.caption(config.APP_TAGLINE)
        st.divider()

        def _format_nav(name: str) -> str:
            if name == "Review Videos" and metrics["awaiting_review"] > 0:
                return f"Review Videos ({metrics['awaiting_review']})"
            if name == "Approved Videos" and metrics["approved"] > 0:
                return f"Approved Videos ({metrics['approved']})"
            return name

        selected = st.radio(
            "Navigation",
            PAGES,
            index=PAGES.index(st.session_state["nav_page"]),
            format_func=_format_nav,
            label_visibility="collapsed",
        )
        if selected != st.session_state["nav_page"]:
            st.session_state["nav_page"] = selected
            st.rerun()

        st.divider()
        st.caption(
            f"Today: **{metrics['today_videos']}/{metrics['daily_target']}** Shorts  \n"
            f"Model: `{settings.get('ollama_model', 'gemma3:4b')}`  \n"
            f"Voice: `{settings.get('piper_voice', 'hi_IN-rohan-medium')}`"
        )

        cur_theme = settings.get("theme", "dark")
        toggle_label = "Switch to Light Theme" if cur_theme == "dark" else "Switch to Dark Theme"
        if st.button(toggle_label, use_container_width=True):
            db.set_setting("theme", "light" if cur_theme == "dark" else "dark")
            st.rerun()

    page = st.session_state["nav_page"]
    if page == "Overview":
        render_overview_page(db)
    elif page == "Generate Stories":
        render_generate_page(db)
    elif page == "Research":
        render_research_page(db)
    elif page == "Video Production":
        render_production_page(db)
    elif page == "Review Videos":
        render_review_page(db)
    elif page == "Approved Videos":
        render_approved_page(db)
    elif page == "Published Videos":
        render_published_page(db)
    elif page == "Content Calendar":
        render_calendar_page(db)
    elif page == "Settings":
        render_settings_page(db)
    elif page == "Logs":
        render_logs_page(db)


if __name__ == "__main__":
    main()
