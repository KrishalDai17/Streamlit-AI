"""Approved Videos page: YouTube Data API upload with confirmation gate & Studio fallback."""

from __future__ import annotations

from datetime import datetime, time, timedelta, timezone
from pathlib import Path

import streamlit as st

from database.db import Database
from engine.workflow import delete_video, mark_manually_published
from engine.youtube import (
    YouTubeUploadError,
    export_manual_studio_package,
    get_youtube_status,
    upload_approved_video,
)


def render_approved_page(db: Database) -> None:
    st.markdown(
        """
        <div class="ms-hero">
            <h1>Approved Videos — Ready to Upload</h1>
            <p>Only manually approved Shorts appear here. Uploading always defaults to Private and requires final confirmation.</p>
        </div>
        """,
        unsafe_allow_html=True,
    )

    yt_status = get_youtube_status()
    if yt_status["connected"]:
        st.success(f"YouTube OAuth Connected: **{yt_status['channel_title']}**")
    else:
        st.info(
            f"YouTube API not connected yet: {yt_status['message']} "
            "You can still export Manual YouTube Studio upload packages below."
        )

    videos = db.list_videos(status="approved", limit=50)
    if not videos:
        st.info("No approved videos waiting for upload. Approve videos in 'Review Videos' first.")
        return

    default_privacy = db.get_setting("youtube_default_privacy", "private")

    for vid in videos:
        vid_id = int(vid["id"])
        with st.container(border=True):
            st.markdown(f"### #{vid_id} — {vid.get('title', 'Untitled')}  (`{vid.get('duration_sec', 0):.1f}s`)")
            c_left, c_right = st.columns([4, 6], gap="large")

            with c_left:
                mp4 = Path(str(vid.get("video_path", "")))
                if mp4.is_file():
                    st.video(str(mp4))
                    st.caption(f"Approved File: `{mp4}`")
                else:
                    st.error(f"Approved MP4 missing: `{mp4}`")

            with c_right:
                title_edit = st.text_input("Upload Title", value=str(vid.get("title", "")), key=f"app_title_{vid_id}")
                desc_edit = st.text_area("Upload Description", value=str(vid.get("description", "")), height=110, key=f"app_desc_{vid_id}")
                tags_str = st.text_input(
                    "Hashtags (space-separated)",
                    value=" ".join(vid.get("hashtags") or ["#Shorts"]),
                    key=f"app_tags_{vid_id}",
                )

                p_choices = ["private", "unlisted", "public"]
                p_idx = p_choices.index(default_privacy) if default_privacy in p_choices else 0
                c_p1, c_p2 = st.columns(2)
                with c_p1:
                    privacy = st.selectbox("Visibility (Private default)", p_choices, index=p_idx, key=f"app_priv_{vid_id}")
                with c_p2:
                    enable_sched = st.checkbox("Schedule future publish time", value=False, key=f"app_sched_chk_{vid_id}")

                sched_iso_utc = ""
                if enable_sched:
                    sc1, sc2 = st.columns(2)
                    with sc1:
                        sched_date = st.date_input("Publish Date", value=datetime.now().date() + timedelta(days=1), key=f"app_sdate_{vid_id}")
                    with sc2:
                        sched_time = st.time_input("Publish Time (Local)", value=time(18, 0), key=f"app_stime_{vid_id}")
                    local_dt = datetime.combine(sched_date, sched_time).astimezone()
                    sched_iso_utc = local_dt.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
                    st.caption(f"Scheduled UTC timestamp: `{sched_iso_utc}` (YouTube sets video Private until publishAt).")

                if st.button("Save Upload Metadata", key=f"app_save_meta_{vid_id}"):
                    db.update_video(
                        vid_id,
                        {
                            "title": title_edit.strip(),
                            "description": desc_edit.strip(),
                            "hashtags": [t.strip() for t in tags_str.split() if t.strip()],
                            "youtube_privacy": privacy,
                        },
                    )
                    st.success("Upload metadata saved.")
                    st.rerun()

                st.divider()
                confirm_upload = st.checkbox(
                    "Final Confirmation: I have reviewed this video, its sources, and confirm uploading it to YouTube.",
                    value=False,
                    key=f"app_confirm_{vid_id}",
                )

                u1, u2, u3 = st.columns(3)
                with u1:
                    if st.button(
                        "Upload to YouTube",
                        type="primary",
                        disabled=(not confirm_upload or not yt_status["connected"]),
                        key=f"app_upload_{vid_id}",
                        use_container_width=True,
                    ):
                        db.update_video(
                            vid_id,
                            {
                                "title": title_edit.strip(),
                                "description": desc_edit.strip(),
                                "hashtags": [t.strip() for t in tags_str.split() if t.strip()],
                            },
                        )
                        with st.spinner("Uploading Short via YouTube Data API v3..."):
                            try:
                                res = upload_approved_video(
                                    video_id=vid_id,
                                    privacy_status=privacy,
                                    scheduled_iso_utc=sched_iso_utc,
                                    confirmed_by_user=confirm_upload,
                                    db=db,
                                )
                                st.success(f"Uploaded! Video URL: {res['youtube_url']}")
                                st.rerun()
                            except (YouTubeUploadError, Exception) as exc:
                                st.error(f"YouTube upload error: {exc}")

                with u2:
                    if st.button("Export YouTube Studio Pack", key=f"app_export_{vid_id}", use_container_width=True):
                        txt_path = export_manual_studio_package(vid)
                        st.success(f"Saved Studio metadata sheet: `{txt_path}`")

                with u3:
                    manual_url = st.text_input("Or paste Studio URL after manual upload", key=f"app_man_url_{vid_id}")
                    if st.button("Mark Manually Published", key=f"app_mark_pub_{vid_id}", use_container_width=True):
                        mark_manually_published(vid_id, youtube_url=manual_url, db=db)
                        st.success("Moved to Published Videos!")
                        st.rerun()

                if st.button("Delete Approved Video", key=f"app_del_{vid_id}"):
                    delete_video(vid_id, db=db)
                    st.rerun()
