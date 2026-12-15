"""Video Production page: turn Hindi scripts into vertical 1080x1920 MP4 Shorts."""

from __future__ import annotations

import streamlit as st

import config
from database.db import Database
from engine.video_editor import produce_short_video


def render_production_page(db: Database) -> None:
    st.markdown(
        """
        <div class="ms-hero">
            <h1>Video Production Studio</h1>
            <p>Synthesizes Hindi Piper TTS narration, syncs HarfBuzz captions, pulls visuals & renders 1080x1920 Shorts via FFmpeg.</p>
        </div>
        """,
        unsafe_allow_html=True,
    )

    scripts = db.list_scripts(limit=50)
    if not scripts:
        st.info("No scripts available yet. Generate a Hindi script first in 'Generate Stories'.")
        return

    settings = db.get_all_settings()
    voice_options = list(config.PIPER_VOICE_CATALOG.keys())
    cur_voice = settings.get("piper_voice", voice_options[0])
    if cur_voice not in voice_options:
        cur_voice = voice_options[0]

    c1, c2, c3 = st.columns(3)
    with c1:
        selected_voice = st.selectbox(
            "Piper Hindi Voice",
            voice_options,
            index=voice_options.index(cur_voice),
            format_func=lambda v: config.PIPER_VOICE_CATALOG[v]["display_name"],
        )
    with c2:
        speed = st.slider(
            "Speaking Speed",
            min_value=0.75,
            max_value=1.35,
            value=float(settings.get("speaking_speed", "1.0") or "1.0"),
            step=0.05,
        )
    with c3:
        vis_mode = st.selectbox(
            "Visual Source Mode",
            ["auto", "graphics_only"],
            index=0 if settings.get("preferred_visual_mode", "auto") == "auto" else 1,
            help="'auto' uses Pexels/Pixabay/Wikimedia with editorial graphics fallback; 'graphics_only' uses offline motion graphics.",
        )

    # Show voice license warning cleanly
    v_meta = config.PIPER_VOICE_CATALOG[selected_voice]
    if v_meta["commercial_status"] == "NON_COMMERCIAL":
        st.warning(f"License Notice ({v_meta['license_name']}): {v_meta['license_note']}")
    else:
        st.info(f"Voice License ({v_meta['license_name']}): {v_meta['license_note']}")

    script_map = {
        f"Script #{sc['id']} — {sc['video_title']} (~{sc['estimated_duration_sec']}s)": sc
        for sc in scripts
    }
    chosen_label = st.selectbox("Select Script to Produce", list(script_map.keys()))
    chosen_script = script_map[chosen_label]

    col_btn1, col_btn2 = st.columns(2)
    with col_btn1:
        if st.button("Produce Video Now", type="primary", use_container_width=True):
            db.set_many_settings(
                {
                    "piper_voice": selected_voice,
                    "speaking_speed": str(speed),
                    "preferred_visual_mode": vis_mode,
                }
            )
            status_box = st.status("Producing 9:16 Hindi Short...", expanded=True)
            try:
                vid = produce_short_video(
                    script=chosen_script,
                    db=db,
                    progress_cb=lambda msg: status_box.write(msg),
                )
                status_box.update(
                    label=f"Video #{vid['id']} rendered ({vid['duration_sec']}s) — saved to Review Videos!",
                    state="complete",
                )
                st.video(vid["video_path"])
            except Exception as exc:
                status_box.update(label=f"Render failed: {exc}", state="error")
                st.error(str(exc))

    with col_btn2:
        existing_videos = db.list_videos(include_deleted=False, limit=200)
        produced_script_ids = {int(v["script_id"]) for v in existing_videos}
        unproduced = [sc for sc in scripts if int(sc["id"]) not in produced_script_ids]
        st.caption(f"{len(unproduced)} script(s) have not been rendered yet.")
        if st.button("Render All Unproduced Scripts", disabled=(len(unproduced) == 0), use_container_width=True):
            db.set_many_settings(
                {
                    "piper_voice": selected_voice,
                    "speaking_speed": str(speed),
                    "preferred_visual_mode": vis_mode,
                }
            )
            status_box = st.status(f"Rendering {len(unproduced)} script(s)...", expanded=True)
            done = 0
            for sc in unproduced:
                try:
                    status_box.write(f"Rendering Script #{sc['id']}: {sc['video_title']}...")
                    produce_short_video(script=sc, db=db, progress_cb=lambda m: status_box.write(m))
                    done += 1
                except Exception as exc:
                    st.error(f"Script #{sc['id']} failed: {exc}")
            status_box.update(label=f"Rendered {done}/{len(unproduced)} Short(s)!", state="complete")
