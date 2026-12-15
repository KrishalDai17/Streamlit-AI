"""Overview dashboard page: KPI metrics, today's 3-Short progress, readiness & recent logs."""

from __future__ import annotations

import streamlit as st

from dashboard.theme import collect_system_health, render_kpi_card
from database.db import Database
from engine.scheduler import run_daily_pipeline


def render_overview_page(db: Database) -> None:
    metrics = db.get_dashboard_metrics()
    health = collect_system_health(db)

    st.markdown(
        """
        <div class="ms-hero">
            <h1>MoneyStories AI — Studio Overview</h1>
            <p>Faceless Hindi Business & Money YouTube Shorts Pipeline (9:16 • Local AI • Manual Approval Required)</p>
        </div>
        """,
        unsafe_allow_html=True,
    )

    if metrics["unseen_ready_batches"] > 0 or metrics["awaiting_review"] > 0:
        c_msg, c_btn1, c_btn2 = st.columns([6, 2, 2])
        with c_msg:
            st.info(
                f"You have **{metrics['awaiting_review']} Short(s)** waiting in the Review queue. "
                "Nothing is ever published without your manual approval."
            )
        with c_btn1:
            if st.button("Go to Review", type="primary", use_container_width=True):
                st.session_state["nav_page"] = "Review Videos"
                st.rerun()
        with c_btn2:
            if metrics["unseen_ready_batches"] > 0 and st.button("Dismiss Alert", use_container_width=True):
                db.mark_schedule_notifications_seen()
                st.rerun()

    # Primary KPI grid
    k1, k2, k3, k4, k5 = st.columns(5)
    with k1:
        render_kpi_card("Total Generated", metrics["total_videos"], f"{metrics['total_stories']} researched stories")
    with k2:
        render_kpi_card("Awaiting Review", metrics["awaiting_review"], "Requires manual approval")
    with k3:
        render_kpi_card("Approved", metrics["approved"], "Ready for YouTube upload")
    with k4:
        render_kpi_card("Rejected", metrics["rejected"], "Kept or discarded")
    with k5:
        render_kpi_card("Published", metrics["published"], "Live or private on YouTube")

    st.write("")
    left_col, right_col = st.columns([3, 2], gap="large")

    with left_col:
        st.subheader("Today's Production Progress")
        target = max(1, metrics["daily_target"])
        done_today = metrics["today_videos"]
        pct = min(1.0, done_today / target)
        st.progress(pct, text=f"Today: {done_today} / {target} Shorts produced")

        c_run1, c_run2 = st.columns(2)
        with c_run1:
            if st.button("Run Daily Batch (3 Shorts)", type="primary", use_container_width=True):
                status_box = st.status("Running automated daily batch...", expanded=True)
                try:
                    res = run_daily_pipeline(
                        target_count=target,
                        db=db,
                        progress_cb=lambda msg: status_box.write(msg),
                    )
                    if res["completed"] > 0:
                        status_box.update(
                            label=f"Batch complete: {res['completed']}/{res['target']} Shorts ready for review!",
                            state="complete",
                        )
                    else:
                        status_box.update(label="Batch finished with errors — check logs.", state="error")
                    for err in res["errors"]:
                        st.warning(err)
                except Exception as exc:
                    status_box.update(label=f"Batch failed: {exc}", state="error")
                    st.error(str(exc))

        with c_run2:
            if st.button("Create 1 Single Short Now", use_container_width=True):
                status_box = st.status("Producing 1 Hindi Short...", expanded=True)
                try:
                    res = run_daily_pipeline(
                        target_count=1,
                        db=db,
                        progress_cb=lambda msg: status_box.write(msg),
                    )
                    if res["completed"] > 0:
                        status_box.update(label="1 Short ready in Review Videos!", state="complete")
                    else:
                        status_box.update(label="Production failed — check details.", state="error")
                    for err in res["errors"]:
                        st.warning(err)
                except Exception as exc:
                    status_box.update(label=f"Failed: {exc}", state="error")
                    st.error(str(exc))

        st.subheader("Recent Production Activity")
        logs = metrics["recent_activity"]
        if not logs:
            st.caption("No activity recorded yet. Start by researching a story or running a batch.")
        else:
            for item in logs[:8]:
                lvl = item.get("level", "INFO")
                icon = "✅" if lvl == "INFO" else ("⚠️" if lvl == "WARNING" else "❌")
                st.markdown(
                    f"{icon} `{item['created_at']}` **[{item['stage']}]** — {item['message']}"
                )

    with right_col:
        st.subheader("System Health & Readiness")
        ollama = health["ollama"]
        if ollama["running"] and ollama["model_ready"]:
            st.success(f"Ollama Ready — `{ollama['configured_model']}`")
        elif ollama["running"]:
            st.warning(f"Ollama running, model missing: {ollama['fix_hint']}")
        else:
            st.error(f"Ollama issue: {ollama['error']} — {ollama['fix_hint']}")

        if health["ffmpeg_ok"]:
            st.success(f"FFmpeg Ready (`{health['ffmpeg_path']}`)")
        else:
            st.error("FFmpeg missing — run `winget install Gyan.FFmpeg` and restart app.")

        if health["piper_pkg"] and health["voice_downloaded"]:
            st.success(f"Piper TTS Ready (`{health['voice_id']}` downloaded)")
        elif health["piper_pkg"]:
            st.warning(
                f"Piper TTS installed; voice `{health['voice_id']}` will auto-download on first run "
                "(or download it now in Settings)."
            )
        else:
            st.error("piper-tts missing in .venv — run `pip install piper-tts`.")

        yt = health["youtube"]
        if yt["connected"]:
            st.success(f"YouTube Connected ({yt['channel_title']})")
        else:
            st.info(f"YouTube OAuth not connected yet ({yt['message']})")
