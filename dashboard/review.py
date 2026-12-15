"""Video Review Dashboard: preview, edit, regenerate, approve, reject, or delete Shorts."""

from __future__ import annotations

from pathlib import Path

import streamlit as st

from database.db import Database
from engine.workflow import (
    approve_video,
    delete_video,
    regenerate_video,
    reject_video,
    save_script_edits_from_review,
)


def render_review_page(db: Database) -> None:
    st.markdown(
        """
        <div class="ms-hero">
            <h1>Review Videos (Manual Approval Gate)</h1>
            <p>Inspect every video before publishing. Edit titles/scripts, regenerate voice or video, and explicitly Approve or Reject.</p>
        </div>
        """,
        unsafe_allow_html=True,
    )

    filter_status = st.radio(
        "Filter Queue",
        ["pending", "rejected", "All"],
        horizontal=True,
        format_func=lambda s: {"pending": "Awaiting Review", "rejected": "Rejected", "All": "All Non-Deleted"}[s],
    )
    videos = db.list_videos(status=None if filter_status == "All" else filter_status, limit=60)
    if filter_status == "All":
        videos = [v for v in videos if v.get("status") != "deleted"]

    if not videos:
        st.info("No videos in this review queue right now. Produce or run a daily batch from Overview.")
        return

    for vid in videos:
        vid_id = int(vid["id"])
        status = str(vid.get("status", "pending")).upper()
        dur = float(vid.get("duration_sec", 0.0) or 0.0)

        with st.container(border=True):
            st.markdown(
                f"### #{vid_id} — {vid.get('title', 'Untitled')}  "
                f"`{status}`  •  `{dur:.1f}s`  •  `{vid.get('width', 1080)}x{vid.get('height', 1920)} @ {vid.get('fps', 30)}fps`  •  "
                f"Category: **{vid.get('story_topic', 'General')}**"
            )

            col_vid, col_meta = st.columns([4, 6], gap="large")

            with col_vid:
                mp4_path = Path(str(vid.get("video_path", "")))
                if mp4_path.is_file():
                    st.video(str(mp4_path))
                    st.caption(f"File: `{mp4_path}`")
                else:
                    st.warning("Video MP4 file missing on disk. Click 'Regenerate Video' to rebuild it.")

                audio_path = Path(str(vid.get("audio_path", "")))
                if audio_path.is_file():
                    with st.expander("Preview Isolated Voice Narration"):
                        st.audio(str(audio_path))

                with st.expander("Research Sources & Asset Licenses"):
                    sources = vid.get("story_source_urls") or []
                    st.markdown("**Research Sources:**")
                    if sources:
                        for src_u in sources:
                            st.markdown(f"- [{src_u}]({src_u})")
                    else:
                        st.caption("No external URLs recorded.")

                    unverified = vid.get("story_unverified_claims") or []
                    if unverified:
                        st.warning("**Flagged Unverified Claims:**\n" + "\n".join(f"- {u}" for u in unverified))

                    attrs = vid.get("asset_attributions") or []
                    if attrs:
                        st.markdown("**Visual & Audio Attributions:**")
                        for attr in attrs:
                            st.caption(
                                f"Scene {attr.get('scene_no', 0)}: {attr.get('provider')} "
                                f"({attr.get('license')}) — {attr.get('url', '')}"
                            )

            with col_meta:
                new_title = st.text_input(
                    "Title",
                    value=str(vid.get("title", "")),
                    key=f"rev_title_{vid_id}",
                )
                new_desc = st.text_area(
                    "Description",
                    value=str(vid.get("description", "")),
                    height=120,
                    key=f"rev_desc_{vid_id}",
                )
                new_narr = st.text_area(
                    "Hindi Script (Narration)",
                    value=str(vid.get("script_narration", "")),
                    height=135,
                    key=f"rev_narr_{vid_id}",
                )

                # Save & Regeneration row
                r1, r2, r3 = st.columns(3)
                with r1:
                    if st.button("Save Edits", key=f"rev_save_{vid_id}", use_container_width=True):
                        save_script_edits_from_review(
                            video_id=vid_id,
                            new_title=new_title,
                            new_description=new_desc,
                            new_narration=new_narr,
                            db=db,
                        )
                        st.success("Title, description, and script saved!")
                        st.rerun()

                with r2:
                    if st.button("Regenerate Narration & Video", key=f"rev_regen_aud_{vid_id}", use_container_width=True):
                        save_script_edits_from_review(
                            video_id=vid_id,
                            new_title=new_title,
                            new_description=new_desc,
                            new_narration=new_narr,
                            db=db,
                        )
                        with st.spinner("Regenerating Hindi Piper voiceover & re-rendering MP4..."):
                            try:
                                regenerate_video(vid_id, regenerate_audio=True, db=db)
                                st.success("Narration and video regenerated!")
                                st.rerun()
                            except Exception as exc:
                                st.error(f"Regeneration failed: {exc}")

                with r3:
                    if st.button("Regenerate Video", key=f"rev_regen_vid_{vid_id}", use_container_width=True):
                        save_script_edits_from_review(
                            video_id=vid_id,
                            new_title=new_title,
                            new_description=new_desc,
                            new_narration=new_narr,
                            db=db,
                        )
                        with st.spinner("Re-rendering 9:16 MP4 with updated subtitles & visuals..."):
                            try:
                                regenerate_video(vid_id, regenerate_audio=False, db=db)
                                st.success("Video regenerated!")
                                st.rerun()
                            except Exception as exc:
                                st.error(f"Video rebuild failed: {exc}")

                st.divider()
                review_note = st.text_input(
                    "Review Notes (optional)",
                    value=str(vid.get("review_notes", "")),
                    key=f"rev_note_{vid_id}",
                )
                delete_on_reject = st.checkbox(
                    "Delete media files if rejecting",
                    value=False,
                    key=f"rev_del_on_rej_{vid_id}",
                )

                a1, a2, a3 = st.columns(3)
                with a1:
                    if st.button("Approve Video", type="primary", key=f"rev_approve_{vid_id}", use_container_width=True):
                        save_script_edits_from_review(
                            video_id=vid_id,
                            new_title=new_title,
                            new_description=new_desc,
                            new_narration=new_narr,
                            db=db,
                        )
                        approve_video(vid_id, review_notes=review_note, db=db)
                        st.success(f"Video #{vid_id} approved and moved to Approved folder!")
                        st.rerun()

                with a2:
                    if st.button("Reject", key=f"rev_reject_{vid_id}", use_container_width=True):
                        reject_video(vid_id, delete_files=delete_on_reject, review_notes=review_note, db=db)
                        st.warning(f"Video #{vid_id} marked rejected.")
                        st.rerun()

                with a3:
                    if st.button("Delete Permanently", key=f"rev_delete_{vid_id}", use_container_width=True):
                        delete_video(vid_id, db=db)
                        st.info(f"Video #{vid_id} permanently deleted.")
                        st.rerun()
