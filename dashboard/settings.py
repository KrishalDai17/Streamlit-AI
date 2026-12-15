"""Settings page: Theme, Ollama AI, Piper Voice + Licenses, Subtitles, Stock APIs, YouTube OAuth & Scheduler."""

from __future__ import annotations

from datetime import datetime, time
from pathlib import Path

import streamlit as st

import config
from database.db import Database
from engine.llm import OllamaClient
from engine.scheduler import (
    TASK_NAME,
    check_windows_task_status,
    register_windows_task,
)
from engine.voice import ensure_voice_downloaded, is_voice_downloaded
from engine.youtube import (
    connect_youtube_channel,
    disconnect_youtube_channel,
    get_youtube_status,
)


def render_settings_page(db: Database) -> None:
    st.markdown(
        """
        <div class="ms-hero">
            <h1>Settings & Integrations</h1>
            <p>Configure theme, local Ollama model, Piper Hindi voices, subtitle styling, free stock APIs, YouTube OAuth & daily scheduler.</p>
        </div>
        """,
        unsafe_allow_html=True,
    )

    settings = db.get_all_settings()

    # 1. Appearance & Production Defaults
    with st.expander("1. Appearance & Production Defaults", expanded=True):
        c1, c2, c3, c4 = st.columns(4)
        with c1:
            theme = st.selectbox(
                "Dashboard Theme",
                ["dark", "light"],
                index=0 if settings.get("theme", "dark") == "dark" else 1,
            )
        with c2:
            daily_target = st.number_input(
                "Daily Shorts Target",
                min_value=1,
                max_value=6,
                value=int(settings.get("daily_target", "3") or "3"),
            )
        with c3:
            presets = ["ultrafast", "fast", "medium"]
            cur_p = settings.get("video_preset", "fast")
            video_preset = st.selectbox(
                "FFmpeg Encode Preset",
                presets,
                index=presets.index(cur_p) if cur_p in presets else 1,
                help="'fast' gives best speed vs quality for 8 GB RAM.",
            )
        with c4:
            watermark = st.text_input(
                "Top Brand Badge Text",
                value=settings.get("brand_watermark", "MoneyStories AI"),
            )

        if st.button("Save General Settings", type="primary"):
            db.set_many_settings(
                {
                    "theme": theme,
                    "daily_target": str(daily_target),
                    "video_preset": video_preset,
                    "brand_watermark": watermark.strip() or "MoneyStories AI",
                }
            )
            st.success("General settings saved! Reloading theme...")
            st.rerun()

    # 2. Local AI (Ollama)
    with st.expander("2. Local AI Engine (Ollama — 8 GB RAM Optimized)", expanded=True):
        o1, o2 = st.columns(2)
        with o1:
            ollama_url = st.text_input("Ollama Base URL", value=settings.get("ollama_base_url", "http://127.0.0.1:11434"))
        with o2:
            ollama_model = st.text_input("Ollama Model Tag", value=settings.get("ollama_model", "qwen2.5:3b"))

        b1, b2, b3 = st.columns(3)
        with b1:
            if st.button("Save Ollama Config", use_container_width=True):
                db.set_many_settings({"ollama_base_url": ollama_url.strip(), "ollama_model": ollama_model.strip()})
                st.success("Ollama settings updated.")
        with b2:
            if st.button("Test Ollama Connection", use_container_width=True):
                client = OllamaClient(base_url=ollama_url.strip(), model=ollama_model.strip())
                h = client.check_health(auto_start=True)
                if h["running"] and h["model_ready"]:
                    st.success(f"Ollama online! Installed models: {', '.join(h['models'])}")
                elif h["running"]:
                    st.warning(f"{h['error']} | Fix: {h['fix_hint']}")
                else:
                    st.error(f"{h['error']} | Fix: {h['fix_hint']}")
        with b3:
            if st.button("Unload Model from RAM", use_container_width=True):
                OllamaClient(base_url=ollama_url.strip(), model=ollama_model.strip()).unload_model()
                st.info("Sent unload signal (`keep_alive: 0`) to Ollama.")

    # 3. Piper Hindi TTS & Commercial License Verification
    with st.expander("3. Hindi Voice (Piper TTS) & License Verification", expanded=True):
        st.markdown("**Available Piper Hindi Voices & Commercial Licensing Status:**")
        lic_rows = []
        for vid, meta in config.PIPER_VOICE_CATALOG.items():
            lic_rows.append(
                {
                    "Voice ID": vid,
                    "Speaker": meta["display_name"],
                    "License": meta["license_name"],
                    "Commercial Status": meta["commercial_status"],
                    "Downloaded": "Yes" if is_voice_downloaded(vid) else "No",
                }
            )
        st.dataframe(lic_rows, use_container_width=True, hide_index=True)

        v1, v2, v3 = st.columns([2, 1, 1])
        voice_keys = list(config.PIPER_VOICE_CATALOG.keys())
        cur_v = settings.get("piper_voice", voice_keys[0])
        with v1:
            sel_voice = st.selectbox(
                "Active Hindi Voice",
                voice_keys,
                index=voice_keys.index(cur_v) if cur_v in voice_keys else 0,
                format_func=lambda v: config.PIPER_VOICE_CATALOG[v]["display_name"],
            )
        with v2:
            speak_speed = st.slider(
                "Speaking Speed",
                0.75,
                1.35,
                float(settings.get("speaking_speed", "1.0") or "1.0"),
                0.05,
            )
        with v3:
            bgm_vol = st.slider(
                "BGM Volume",
                0.03,
                0.30,
                float(settings.get("bgm_volume", "0.14") or "0.14"),
                0.01,
            )

        st.info(config.PIPER_VOICE_CATALOG[sel_voice]["license_note"])

        vb1, vb2 = st.columns(2)
        with vb1:
            if st.button("Save Voice & Audio Settings", use_container_width=True):
                db.set_many_settings(
                    {
                        "piper_voice": sel_voice,
                        "speaking_speed": str(speak_speed),
                        "bgm_volume": str(bgm_vol),
                    }
                )
                st.success("Voice settings saved.")
        with vb2:
            if st.button("Download Selected Voice Model", type="primary", use_container_width=True):
                with st.spinner(f"Downloading {sel_voice} ONNX weights from HuggingFace..."):
                    try:
                        onnx_p, _ = ensure_voice_downloaded(sel_voice)
                        st.success(f"Downloaded `{onnx_p.name}` into `{config.PIPER_MODELS_DIR}`")
                    except Exception as exc:
                        st.error(str(exc))

    # 4. Subtitle Styling
    with st.expander("4. Subtitle Styling & Safe Viewing Area"):
        s1, s2, s3 = st.columns(3)
        with s1:
            sub_size = st.slider("Font Size (px)", 48, 96, int(float(settings.get("subtitle_font_size", "72") or "72")))
            words_chunk = st.slider("Words per Caption Chunk", 2, 5, int(float(settings.get("subtitle_words_per_chunk", "3") or "3")))
        with s2:
            prim_col = st.color_picker("Primary Text Color", value=settings.get("subtitle_primary_color", "#FFFFFF"))
            hl_col = st.color_picker("Highlight Keyword Color", value=settings.get("subtitle_highlight_color", "#FFD166"))
        with s3:
            out_col = st.color_picker("Outline Color", value=settings.get("subtitle_outline_color", "#0A0E17"))
            margin_v = st.slider(
                "Bottom Safe Margin (px)",
                280,
                620,
                int(float(settings.get("subtitle_margin_v", "430") or "430")),
                help="400-460 px keeps captions cleanly above YouTube Shorts' bottom title bar.",
            )

        if st.button("Save Subtitle Styling"):
            db.set_many_settings(
                {
                    "subtitle_font_size": str(sub_size),
                    "subtitle_words_per_chunk": str(words_chunk),
                    "subtitle_primary_color": prim_col,
                    "subtitle_highlight_color": hl_col,
                    "subtitle_outline_color": out_col,
                    "subtitle_margin_v": str(margin_v),
                }
            )
            st.success("Subtitle styling saved.")

    # 5. Free Stock Media APIs (Optional)
    with st.expander("5. Free Stock Footage API Keys (Optional)"):
        st.caption(
            "Leave blank to use Wikimedia Commons (no key needed) + local Motion Graphics cards. "
            "Free keys from Pexels and Pixabay unlock vertical HD stock clips."
        )
        p1, p2 = st.columns(2)
        with p1:
            pexels_key = st.text_input("Pexels API Key (Free)", value=settings.get("pexels_api_key", ""), type="password")
        with p2:
            pixabay_key = st.text_input("Pixabay API Key (Free)", value=settings.get("pixabay_api_key", ""), type="password")
        if st.button("Save Stock API Keys"):
            db.set_many_settings({"pexels_api_key": pexels_key.strip(), "pixabay_api_key": pixabay_key.strip()})
            st.success("Stock API keys saved in local SQLite settings.")

    # 6. YouTube OAuth 2.0
    with st.expander("6. YouTube Channel Connection (OAuth 2.0 — No Passwords)"):
        yt_status = get_youtube_status()
        if yt_status["connected"]:
            st.success(f"Connected Channel: **{yt_status['channel_title']}**")
        else:
            st.info(yt_status["message"])

        uploaded_secret = st.file_uploader(
            "Upload Google Cloud OAuth 2.0 `client_secrets.json` (Desktop App)",
            type=["json"],
        )
        if uploaded_secret is not None:
            config.YOUTUBE_CLIENT_SECRETS.parent.mkdir(parents=True, exist_ok=True)
            config.YOUTUBE_CLIENT_SECRETS.write_bytes(uploaded_secret.getvalue())
            st.success(f"Saved OAuth client secrets to `{config.YOUTUBE_CLIENT_SECRETS}`.")

        priv_opts = ["private", "unlisted", "public"]
        cur_priv = settings.get("youtube_default_privacy", "private")
        def_priv = st.selectbox(
            "Initial Default Upload Privacy",
            priv_opts,
            index=priv_opts.index(cur_priv) if cur_priv in priv_opts else 0,
        )

        y1, y2, y3 = st.columns(3)
        with y1:
            if st.button("Save YouTube Defaults", use_container_width=True):
                db.set_setting("youtube_default_privacy", def_priv)
                st.success("Default YouTube upload privacy updated.")
        with y2:
            if st.button("Connect YouTube Channel", type="primary", use_container_width=True):
                try:
                    res = connect_youtube_channel()
                    st.success(f"Connected to {res['channel_title']}!")
                    st.rerun()
                except Exception as exc:
                    st.error(f"OAuth connection failed: {exc}")
        with y3:
            if st.button("Disconnect Channel", use_container_width=True):
                disconnect_youtube_channel()
                st.info("YouTube OAuth token removed.")
                st.rerun()

    # 7. Windows Task Scheduler
    with st.expander("7. Daily Windows Task Scheduler Automation"):
        ok_task, task_msg = check_windows_task_status()
        if ok_task:
            st.success(f"Windows Task `{TASK_NAME}` is active.")
            st.code(task_msg, language="text")
        else:
            st.info("Daily Windows Task is not registered yet.")

        cur_time_str = settings.get("scheduler_time", "08:00")
        try:
            hh, mm = map(int, cur_time_str.split(":"))
            init_t = time(hh, mm)
        except Exception:
            init_t = time(8, 0)

        sched_t = st.time_input("Daily Batch Run Time", value=init_t)
        time_hhmm = sched_t.strftime("%H:%M")

        if st.button("Register Daily Windows Task", type="primary"):
            db.set_setting("scheduler_time", time_hhmm)
            ok, msg = register_windows_task(time_hhmm=time_hhmm)
            if ok:
                st.success(msg)
            else:
                st.error(f"Could not auto-register Windows Task: {msg}")
                st.code(
                    f'schtasks /Create /TN "{TASK_NAME}" /TR "\\"D:\\MoneyStoriesAI\\run_daily.bat\\"" /SC DAILY /ST {time_hhmm} /F',
                    language="powershell",
                )
