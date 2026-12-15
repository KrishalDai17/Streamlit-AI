"""Daily Content Research page: discover, verify, inspect, and filter business stories."""

from __future__ import annotations

import streamlit as st

import config
from database.db import Database
from engine.research import ResearchError, discover_story


def render_research_page(db: Database) -> None:
    st.markdown(
        """
        <div class="ms-hero">
            <h1>Content Research & Fact Verification</h1>
            <p>Discovers real stories across 8 rotating business/money categories from public sources and flags unverified claims.</p>
        </div>
        """,
        unsafe_allow_html=True,
    )

    with st.expander("Discover a New Verified Story", expanded=True):
        c1, c2, c3 = st.columns([2, 3, 2])
        with c1:
            cat_options = ["Auto Rotate (Recommended)"] + config.STORY_CATEGORIES
            chosen_cat = st.selectbox("Category", cat_options)
        with c2:
            custom_q = st.text_input(
                "Custom Topic / Company / Person (optional)",
                placeholder="e.g. Zerodha Nithin Kamath, Kodak failure, Tulip mania...",
            )
        with c3:
            st.write("")
            st.write("")
            run_btn = st.button("Research Story", type="primary", use_container_width=True)

        if run_btn:
            cat_arg = None if chosen_cat.startswith("Auto Rotate") else chosen_cat
            with st.spinner("Fetching public sources (Wikipedia / Google News RSS) & verifying facts with Ollama..."):
                try:
                    story = discover_story(category=cat_arg, custom_query=custom_q, db=db)
                    st.success(f"Researched & stored: **{story['title']}** [{story['topic']}]")
                except (ResearchError, Exception) as exc:
                    st.error(f"Research could not complete: {exc}")

    st.divider()
    f1, f2 = st.columns([2, 4])
    with f1:
        filter_cat = st.selectbox("Filter by Category", ["All"] + config.STORY_CATEGORIES)
    stories = db.list_stories(topic=filter_cat, limit=60)

    if not stories:
        st.info("No stories in this category yet. Click 'Research Story' above to discover one.")
        return

    for st_item in stories:
        unverified = st_item.get("unverified_claims") or []
        badge = f"⚠️ {len(unverified)} flagged claim(s)" if unverified else "✅ Verified"
        with st.expander(f"#{st_item['id']} — {st_item['title']}  |  {st_item['topic']}  |  {badge}"):
            st.write(st_item.get("summary") or "")
            col_a, col_b = st.columns(2)
            with col_a:
                st.markdown("**Verified Main Facts:**")
                for fact in st_item.get("main_facts") or []:
                    st.markdown(f"- {fact}")
                if st_item.get("supporting_info"):
                    st.markdown(f"**Supporting Context:** {st_item['supporting_info']}")
            with col_b:
                st.markdown("**Relevant Dates:** " + (", ".join(st_item.get("relevant_dates") or []) or "—"))
                st.markdown("**Important Figures:**")
                for fig in st_item.get("important_figures") or []:
                    st.markdown(f"- {fig}")
                st.markdown("**Source URLs:**")
                for url in st_item.get("source_urls") or []:
                    st.markdown(f"- [{url}]({url})")

            if unverified:
                st.warning("**Flagged / Unverified Claims (excluded from factual claims):**\n" + "\n".join(f"- {c}" for c in unverified))
