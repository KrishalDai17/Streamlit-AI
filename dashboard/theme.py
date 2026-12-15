"""UI theme, typography, KPI cards, and reusable status badges for MoneyStories AI."""

from __future__ import annotations

import html
from typing import Any

import streamlit as st

import config
from database.db import Database
from engine.llm import OllamaClient
from engine.voice import is_voice_downloaded
from engine.youtube import get_youtube_status


def inject_theme(theme_mode: str = "dark") -> None:
    """Apply clean dark or light CSS styling with responsive cards and modern typography."""
    is_dark = theme_mode.lower() != "light"
    bg = "#0B1120" if is_dark else "#F8FAFC"
    surface = "#111827" if is_dark else "#FFFFFF"
    surface_alt = "#1E293B" if is_dark else "#F1F5F9"
    border = "#283548" if is_dark else "#E2E8F0"
    text_main = "#F1F5F9" if is_dark else "#0F172A"
    text_muted = "#94A3B8" if is_dark else "#475569"
    accent = "#F59E0B"
    accent_2 = "#10B981"

    st.markdown(
        f"""
        <style>
        @import url('https://fonts.googleapis.com/css2?family=Inter:wght@400;500;600;700&display=swap');

        html, body, [class*="css"] {{
            font-family: 'Inter', 'Segoe UI', sans-serif;
        }}
        .stApp {{
            background-color: {bg};
            color: {text_main};
        }}
        section[data-testid="stSidebar"] {{
            background-color: {surface};
            border-right: 1px solid {border};
        }}
        .ms-hero {{
            background: linear-gradient(135deg, {surface_alt} 0%, {surface} 100%);
            border: 1px solid {border};
            border-radius: 14px;
            padding: 1.25rem 1.5rem;
            margin-bottom: 1.1rem;
        }}
        .ms-hero h1 {{
            margin: 0;
            font-size: 1.65rem;
            font-weight: 700;
            color: {text_main};
        }}
        .ms-hero p {{
            margin: 0.35rem 0 0 0;
            color: {text_muted};
            font-size: 0.94rem;
        }}
        .ms-kpi {{
            background: {surface};
            border: 1px solid {border};
            border-radius: 12px;
            padding: 1rem 1.1rem;
            box-shadow: 0 2px 10px rgba(0,0,0,0.08);
        }}
        .ms-kpi-label {{
            color: {text_muted};
            font-size: 0.78rem;
            text-transform: uppercase;
            letter-spacing: 0.05em;
            font-weight: 600;
        }}
        .ms-kpi-val {{
            color: {text_main};
            font-size: 1.85rem;
            font-weight: 700;
            margin-top: 0.25rem;
        }}
        .ms-kpi-sub {{
            color: {accent};
            font-size: 0.78rem;
            margin-top: 0.15rem;
        }}
        .ms-badge {{
            display: inline-block;
            padding: 0.2rem 0.6rem;
            border-radius: 999px;
            font-size: 0.74rem;
            font-weight: 600;
            border: 1px solid {border};
            background: {surface_alt};
            color: {text_main};
        }}
        .ms-badge-ok {{
            border-color: rgba(16,185,129,0.45);
            background: rgba(16,185,129,0.14);
            color: {accent_2};
        }}
        .ms-badge-warn {{
            border-color: rgba(245,158,11,0.45);
            background: rgba(245,158,11,0.14);
            color: {accent};
        }}
        .ms-badge-err {{
            border-color: rgba(239,68,68,0.45);
            background: rgba(239,68,68,0.14);
            color: #F87171;
        }}
        .ms-card {{
            background: {surface};
            border: 1px solid {border};
            border-radius: 12px;
            padding: 1rem 1.2rem;
            margin-bottom: 0.85rem;
        }}
        div.stButton > button[kind="primary"] {{
            background: linear-gradient(90deg, #F59E0B, #D97706);
            color: #0B1120;
            font-weight: 600;
            border: none;
        }}
        </style>
        """,
        unsafe_allow_html=True,
    )


def render_kpi_card(label: str, value: str | int, subtitle: str = "") -> None:
    st.markdown(
        f"""
        <div class="ms-kpi">
            <div class="ms-kpi-label">{html.escape(str(label))}</div>
            <div class="ms-kpi-val">{html.escape(str(value))}</div>
            <div class="ms-kpi-sub">{html.escape(str(subtitle))}</div>
        </div>
        """,
        unsafe_allow_html=True,
    )


def collect_system_health(db: Database) -> dict[str, Any]:
    """Safely check Ollama, FFmpeg, Piper TTS, SQLite, and YouTube status without raising."""
    settings = db.get_all_settings()
    ollama_info: dict[str, Any]
    try:
        ollama_info = OllamaClient(
            base_url=settings.get("ollama_base_url"),
            model=settings.get("ollama_model"),
        ).check_health(auto_start=False)
    except Exception as exc:
        ollama_info = {"installed": False, "running": False, "model_ready": False, "error": str(exc), "fix_hint": "Check Ollama."}

    ffmpeg_path = config.find_ffmpeg()
    voice_id = settings.get("piper_voice", "hi_IN-rohan-medium")
    try:
        import piper_tts  # noqa: F401
        piper_pkg = True
    except Exception:
        piper_pkg = False

    yt_info = get_youtube_status()

    return {
        "ollama": ollama_info,
        "ffmpeg_ok": bool(ffmpeg_path),
        "ffmpeg_path": ffmpeg_path or "",
        "piper_pkg": piper_pkg,
        "voice_id": voice_id,
        "voice_downloaded": is_voice_downloaded(voice_id),
        "youtube": yt_info,
        "db_ok": config.DB_PATH.is_file(),
    }
