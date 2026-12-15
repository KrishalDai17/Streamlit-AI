"""Generate Stories & Hindi Scripts page."""

from __future__ import annotations

import streamlit as st

import config
from database.db import Database
from engine.llm import OllamaClient
from engine.research import discover_story
from engine.scriptwriter import estimate_hindi_duration_sec, generate_hindi_script


def render_generate_page(db: Database) -> None:
    st.markdown(
        """
        <div class="ms-hero">
            <h1>Generate Hindi Scripts</h1>
            <p>Create original 35-60s conversational Hindi YouTube Shorts scripts with hooks, scene breakdowns, and verified sources.</p>
        </div>
        """,
        unsafe_allow_html=True,
    )

    tab1, tab2 = st.tabs(["1-Click Research + Script", "Script from Existing Research"])

    with tab1:
        c1, c2, c3 = st.columns([2, 2, 2])
        with c1:
            cat_choice = st.selectbox("Story Niche", ["Auto Rotate"] + config.STORY_CATEGORIES, key="gen_cat")
        with c2:
            custom_topic = st.text_input("Optional Topic Keyword", placeholder="Leave blank to auto-pick")
        with c3:
            how_many = st.number_input("Scripts to Generate", min_value=1, max_value=3, value=1)

        if st.button("Generate Story & Hindi Script(s)", type="primary"):
            settings = db.get_all_settings()
            llm = OllamaClient(settings.get("ollama_base_url"), settings.get("ollama_model"))
            for i in range(int(how_many)):
                with st.status(f"Generating story & script {i + 1}/{int(how_many)}...", expanded=True) as status:
                    try:
                        cat_arg = None if cat_choice == "Auto Rotate" else cat_choice
                        story = discover_story(
                            category=cat_arg,
                            custom_query=custom_topic if i == 0 else None,
                            db=db,
                            ollama_client=llm,
                            unload_after=False,
                        )
                        status.write(f"Story researched: {story['title']}")
                        script = generate_hindi_script(
                            story=story,
                            db=db,
                            ollama_client=llm,
                            unload_after=(i == int(how_many) - 1),
                        )
                        status.update(
                            label=f"Created script #{script['id']}: {script['video_title']} (~{script['estimated_duration_sec']}s)",
                            state="complete",
                        )
                    except Exception as exc:
                        status.update(label=f"Failed: {exc}", state="error")
                        st.error(str(exc))

    with tab2:
        stories = db.list_stories(limit=50)
        if not stories:
            st.info("No researched stories yet. Use the '1-Click Research + Script' tab or Research page.")
        else:
            story_map = {f"#{s['id']} — {s['title']} [{s['topic']}]": s for s in stories}
            chosen_label = st.selectbox("Select Researched Story", list(story_map.keys()))
            if st.button("Write Hindi Script for Selected Story", type="primary"):
                chosen_story = story_map[chosen_label]
                with st.spinner("Generating conversational Hindi Short script..."):
                    try:
                        sc = generate_hindi_script(chosen_story, db=db, unload_after=True)
                        st.success(f"Generated Script #{sc['id']}: {sc['video_title']}")
                    except Exception as exc:
                        st.error(f"Script generation error: {exc}")

    st.divider()
    st.subheader("Generated Hindi Scripts")
    scripts = db.list_scripts(limit=30)
    if not scripts:
        st.caption("No scripts generated yet.")
        return

    for sc in scripts:
        title = sc.get("video_title", "Untitled")
        dur = sc.get("estimated_duration_sec", 0.0)
        with st.expander(f"Script #{sc['id']} — {title}  ({dur}s est. | {sc.get('story_topic', '')})"):
            new_title = st.text_input("Video Title", value=title, key=f"sc_title_{sc['id']}")
            new_hook = st.text_input("Opening Hook", value=sc.get("opening_hook", ""), key=f"sc_hook_{sc['id']}")
            new_narr = st.text_area(
                "Main Hindi Narration",
                value=sc.get("main_narration", ""),
                height=130,
                key=f"sc_narr_{sc['id']}",
            )
            new_takeaway = st.text_input(
                "Final Takeaway", value=sc.get("final_takeaway", ""), key=f"sc_take_{sc['id']}"
            )
            st.markdown("**Scene Breakdown:**")
            for scene in sc.get("scenes") or []:
                st.markdown(
                    f"- **Scene {scene.get('scene_no')}** (`{scene.get('on_screen_text', '')}` | "
                    f"Visual: _{scene.get('visual_suggestion', '')}_): {scene.get('narration', '')}"
                )
            st.caption("Hashtags: " + " ".join(sc.get("hashtags") or []))

            if st.button("Save Script Edits", key=f"save_sc_{sc['id']}"):
                speed = float(db.get_setting("speaking_speed", "1.0") or "1.0")
                db.update_script(
                    int(sc["id"]),
                    {
                        "video_title": new_title,
                        "opening_hook": new_hook,
                        "main_narration": new_narr,
                        "final_takeaway": new_takeaway,
                        "estimated_duration_sec": estimate_hindi_duration_sec(new_narr, speed),
                    },
                )
                st.success("Script updated!")
                st.rerun()
