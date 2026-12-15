"""Published Videos archive page."""

from __future__ import annotations

from pathlib import Path

import streamlit as st

from database.db import Database


def render_published_page(db: Database) -> None:
    st.markdown(
        """
        <div class="ms-hero">
            <h1>Published Videos Archive</h1>
            <p>Track uploaded Shorts, YouTube Studio links, visibility status, and publication timestamps.</p>
        </div>
        """,
        unsafe_allow_html=True,
    )

    videos = db.list_videos(status="published", limit=100)
    if not videos:
        st.info("No published videos yet. Approve videos and upload them from 'Approved Videos'.")
        return

    for vid in videos:
        with st.container(border=True):
            c1, c2 = st.columns([3, 7])
            with c1:
                mp4 = Path(str(vid.get("video_path", "")))
                if mp4.is_file():
                    st.video(str(mp4))
                else:
                    st.caption("Archived MP4 not present locally.")
            with c2:
                st.markdown(f"### #{vid['id']} — {vid.get('title')}")
                st.markdown(
                    f"**Visibility:** `{vid.get('youtube_privacy', 'private')}`  •  "
                    f"**Upload Method:** `{vid.get('upload_status', 'uploaded')}`  •  "
                    f"**Published At:** `{vid.get('published_at', '')}`"
                )
                if vid.get("youtube_url"):
                    st.markdown(f"**YouTube Link:** [{vid['youtube_url']}]({vid['youtube_url']})")
                if vid.get("scheduled_for"):
                    st.info(f"Scheduled publishAt (UTC): `{vid['scheduled_for']}`")
                st.text_area("Description", value=str(vid.get("description", "")), height=90, disabled=True, key=f"pub_d_{vid['id']}")
