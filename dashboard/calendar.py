"""Content Calendar page: daily 3-Short target tracking, category rotation & scheduled uploads."""

from __future__ import annotations

from datetime import date, timedelta

import streamlit as st

import config
from database.db import Database


def render_calendar_page(db: Database) -> None:
    st.markdown(
        """
        <div class="ms-hero">
            <h1>Content Calendar & Category Rotation</h1>
            <p>Track daily 3-Short production progress, upcoming 8-niche story rotation, and scheduled YouTube uploads.</p>
        </div>
        """,
        unsafe_allow_html=True,
    )

    col_left, col_right = st.columns([3, 2], gap="large")

    with col_left:
        st.subheader("Daily Production Log (Last 14 Days)")
        schedules = db.list_schedules(limit=14)
        all_videos = db.list_videos(include_deleted=False, limit=300)

        # Build daily video counts from actual DB videos as well
        videos_by_day: dict[str, list[dict]] = {}
        for v in all_videos:
            day = str(v.get("created_at", ""))[:10]
            if day:
                videos_by_day.setdefault(day, []).append(v)

        sched_map = {s["schedule_date"]: s for s in schedules}
        today = date.today()
        target = int(db.get_setting("daily_target", "3") or "3")

        rows_data = []
        for offset in range(7):
            d_str = (today - timedelta(days=offset)).isoformat()
            vids = videos_by_day.get(d_str, [])
            sched = sched_map.get(d_str, {})
            rows_data.append(
                {
                    "Date": d_str,
                    "Produced": len(vids),
                    "Target": sched.get("target_count", target),
                    "Pending": sum(1 for v in vids if v["status"] == "pending"),
                    "Approved": sum(1 for v in vids if v["status"] == "approved"),
                    "Published": sum(1 for v in vids if v["status"] == "published"),
                    "Batch Status": sched.get("status", "idle" if not vids else "done"),
                }
            )
        st.dataframe(rows_data, use_container_width=True, hide_index=True)

        st.subheader("Scheduled YouTube Uploads")
        scheduled_vids = [v for v in all_videos if v.get("scheduled_for")]
        if not scheduled_vids:
            st.caption("No scheduled future YouTube publications yet. Configure scheduling in 'Approved Videos'.")
        else:
            for sv in scheduled_vids:
                st.markdown(
                    f"- **#{sv['id']} {sv['title']}** — Scheduled UTC: `{sv['scheduled_for']}` (`{sv['status']}`)"
                )

    with col_right:
        st.subheader("8-Category Niche Rotation")
        next_cat = db.get_next_category()
        st.success(f"Next Recommended Category: **{next_cat}**")

        stories = db.list_stories(limit=200)
        counts = {c: 0 for c in config.STORY_CATEGORIES}
        for s in stories:
            t = s.get("topic", "")
            if t in counts:
                counts[t] += 1

        rot_rows = [
            {"Category": cat, "Stories Researched": counts[cat], "Next": "👉" if cat == next_cat else ""}
            for cat in config.STORY_CATEGORIES
        ]
        st.dataframe(rot_rows, use_container_width=True, hide_index=True)
