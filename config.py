"""Centralized configuration and environment discovery for MoneyStories AI."""

from __future__ import annotations

import logging
import os
import shutil
from logging.handlers import RotatingFileHandler
from pathlib import Path
from typing import Any

from dotenv import load_dotenv

BASE_DIR = Path(__file__).resolve().parent
load_dotenv(BASE_DIR / ".env")

ASSETS_DIR = BASE_DIR / "assets"
BACKGROUNDS_DIR = ASSETS_DIR / "backgrounds"
MUSIC_DIR = ASSETS_DIR / "music"
FONTS_DIR = ASSETS_DIR / "fonts"
BRANDING_DIR = ASSETS_DIR / "branding"

MODELS_DIR = BASE_DIR / "models"
PIPER_MODELS_DIR = MODELS_DIR / "piper"
OLLAMA_MODELS_DIR = MODELS_DIR / "ollama"

OUTPUT_DIR = BASE_DIR / "output"
RESEARCH_DIR = OUTPUT_DIR / "research"
SCRIPTS_DIR = OUTPUT_DIR / "scripts"
AUDIO_DIR = OUTPUT_DIR / "audio"
PENDING_DIR = OUTPUT_DIR / "pending"
APPROVED_DIR = OUTPUT_DIR / "approved"
REJECTED_DIR = OUTPUT_DIR / "rejected"
PUBLISHED_DIR = OUTPUT_DIR / "published"
TEMP_DIR = OUTPUT_DIR / "temp"

CONFIG_DIR = BASE_DIR / "config"
LOGS_DIR = BASE_DIR / "logs"
DB_DIR = BASE_DIR / "database"
DB_PATH = DB_DIR / "moneystories.db"
LOG_FILE = LOGS_DIR / "moneystories.log"

APP_NAME = "MoneyStories AI"
APP_TAGLINE = "Hindi Business & Money Shorts Studio"

STORY_CATEGORIES: list[str] = [
    "Billionaire stories",
    "Company success stories",
    "Business failures",
    "Startup stories",
    "Financial mysteries",
    "Money lessons",
    "Brand histories",
    "Business strategies",
]

CATEGORY_SEARCH_HINTS: dict[str, list[str]] = {
    "Billionaire stories": [
        "Warren Buffett",
        "Ratan Tata",
        "Dhirubhai Ambani",
        "Jeff Bezos",
        "Bernard Arnault",
        "Azim Premji",
    ],
    "Company success stories": [
        "Zerodha",
        "Amul",
        "Titan Company",
        "Zoho Corporation",
        "Netflix",
        "Nvidia",
    ],
    "Business failures": [
        "Kodak",
        "Nokia",
        "Blockbuster LLC",
        "Kingfisher Airlines",
        "Byju's",
        "Lehman Brothers",
    ],
    "Startup stories": [
        "Flipkart",
        "Airbnb",
        "Paytm",
        "Nykaa",
        "Aman Gupta BoAt",
        "Razorpay",
    ],
    "Financial mysteries": [
        "Tulip mania",
        "South Sea Company",
        "Nick Leeson",
        "Silver Thursday",
        "Harshad Mehta",
        "Satoshi Nakamoto",
    ],
    "Money lessons": [
        "Compound interest",
        "John C. Bogle",
        "Rule of 72",
        "Inflation",
        "Emergency fund",
        "Modern portfolio theory",
    ],
    "Brand histories": [
        "IKEA",
        "Nike, Inc.",
        "Bata Corporation",
        "Parle-G",
        "The Lego Group",
        "Haldiram's",
    ],
    "Business strategies": [
        "Razor and blades model",
        "Loss leader",
        "Freemium",
        "Network effect",
        "Franchising",
        "Subscription business model",
    ],
}

PIPER_VOICE_CATALOG: dict[str, dict[str, Any]] = {
    "hi_IN-rohan-medium": {
        "display_name": "Rohan (Male, Natural Hindi - Medium)",
        "language": "hi_IN",
        "gender": "Male",
        "quality": "medium",
        "sample_rate": 22050,
        "dataset": "IIT Madras IndicTTS (Hindi Mono Male)",
        "license_name": "IndicTTS Consortium License",
        "commercial_status": "REVIEW_REQUIRED",
        "license_note": (
            "Trained on IIT Madras IndicTTS (copyright notice reserves rights; check "
            "https://www.iitm.ac.in/donlab/indictts/downloads/license.pdf before commercial monetization)."
        ),
        "onnx_url": "https://huggingface.co/rhasspy/piper-voices/resolve/main/hi/hi_IN/rohan/medium/hi_IN-rohan-medium.onnx",
        "json_url": "https://huggingface.co/rhasspy/piper-voices/resolve/main/hi/hi_IN/rohan/medium/hi_IN-rohan-medium.onnx.json",
        "card_url": "https://huggingface.co/rhasspy/piper-voices/resolve/main/hi/hi_IN/rohan/medium/MODEL_CARD",
        "default_length_scale": 1.0,
        "noise_scale": 0.5,
        "noise_w_scale": 0.333,
    },
    "hi_IN-pratham-medium": {
        "display_name": "Pratham (Male, Clear Hindi - Medium)",
        "language": "hi_IN",
        "gender": "Male",
        "quality": "medium",
        "sample_rate": 22050,
        "dataset": "AI4Bharat IndicNLP Corpus",
        "license_name": "CC BY-NC-SA 4.0 (Non-Commercial)",
        "commercial_status": "NON_COMMERCIAL",
        "license_note": (
            "Dataset licensed under CC BY-NC-SA 4.0 (Non-Commercial). Use for local testing and "
            "non-commercial drafts only; do not use for monetized videos without permission."
        ),
        "onnx_url": "https://huggingface.co/rhasspy/piper-voices/resolve/main/hi/hi_IN/pratham/medium/hi_IN-pratham-medium.onnx",
        "json_url": "https://huggingface.co/rhasspy/piper-voices/resolve/main/hi/hi_IN/pratham/medium/hi_IN-pratham-medium.onnx.json",
        "card_url": "https://huggingface.co/rhasspy/piper-voices/resolve/main/hi/hi_IN/pratham/medium/MODEL_CARD",
        "default_length_scale": 1.0,
        "noise_scale": 0.667,
        "noise_w_scale": 0.8,
    },
    "hi_IN-priyamvada-medium": {
        "display_name": "Priyamvada (Female, Clear Hindi - Medium)",
        "language": "hi_IN",
        "gender": "Female",
        "quality": "medium",
        "sample_rate": 22050,
        "dataset": "AI4Bharat IndicNLP Corpus",
        "license_name": "CC BY-NC-SA 4.0 (Non-Commercial)",
        "commercial_status": "NON_COMMERCIAL",
        "license_note": (
            "Dataset licensed under CC BY-NC-SA 4.0 (Non-Commercial). Use for local testing and "
            "non-commercial drafts only; do not use for monetized videos without permission."
        ),
        "onnx_url": "https://huggingface.co/rhasspy/piper-voices/resolve/main/hi/hi_IN/priyamvada/medium/hi_IN-priyamvada-medium.onnx",
        "json_url": "https://huggingface.co/rhasspy/piper-voices/resolve/main/hi/hi_IN/priyamvada/medium/hi_IN-priyamvada-medium.onnx.json",
        "card_url": "https://huggingface.co/rhasspy/piper-voices/resolve/main/hi/hi_IN/priyamvada/medium/MODEL_CARD",
        "default_length_scale": 1.0,
        "noise_scale": 0.667,
        "noise_w_scale": 0.8,
    },
}

DEFAULT_SETTINGS: dict[str, str] = {
    "theme": os.getenv("DEFAULT_THEME", "dark"),
    "ollama_base_url": os.getenv("OLLAMA_BASE_URL", "http://127.0.0.1:11434"),
    "ollama_model": os.getenv("OLLAMA_MODEL", "gemma3:4b"),
    "piper_voice": os.getenv("PIPER_VOICE_MODEL", "hi_IN-rohan-medium"),
    "speaking_speed": os.getenv("PIPER_SPEAKING_SPEED", "1.0"),
    "daily_target": os.getenv("DAILY_TARGET", "3"),
    "bgm_volume": os.getenv("BGM_VOLUME", "0.14"),
    "subtitle_font_size": "72",
    "subtitle_primary_color": "#FFFFFF",
    "subtitle_highlight_color": "#FFD166",
    "subtitle_outline_color": "#0A0E17",
    "subtitle_margin_v": "430",
    "subtitle_words_per_chunk": "3",
    "video_preset": "fast",
    "youtube_default_privacy": os.getenv("YOUTUBE_DEFAULT_PRIVACY", "private"),
    "scheduler_time": "08:00",
    "pexels_api_key": os.getenv("PEXELS_API_KEY", ""),
    "pixabay_api_key": os.getenv("PIXABAY_API_KEY", ""),
    "brand_watermark": "MoneyStories AI",
    "preferred_visual_mode": "auto",
}

OLLAMA_TIMEOUT_SEC = int(os.getenv("OLLAMA_TIMEOUT_SEC", "180"))
VIDEO_WIDTH = int(os.getenv("VIDEO_WIDTH", "1080"))
VIDEO_HEIGHT = int(os.getenv("VIDEO_HEIGHT", "1920"))
VIDEO_FPS = int(os.getenv("VIDEO_FPS", "30"))
YOUTUBE_CLIENT_SECRETS = Path(
    os.getenv("YOUTUBE_CLIENT_SECRETS", str(CONFIG_DIR / "client_secrets.json"))
)
YOUTUBE_TOKEN_FILE = Path(
    os.getenv("YOUTUBE_TOKEN_FILE", str(CONFIG_DIR / "youtube_token.json"))
)


def ensure_directories() -> None:
    """Create all required project directories if they do not exist."""
    for folder in (
        ASSETS_DIR,
        BACKGROUNDS_DIR,
        MUSIC_DIR,
        FONTS_DIR,
        BRANDING_DIR,
        MODELS_DIR,
        PIPER_MODELS_DIR,
        OLLAMA_MODELS_DIR,
        OUTPUT_DIR,
        RESEARCH_DIR,
        SCRIPTS_DIR,
        AUDIO_DIR,
        PENDING_DIR,
        APPROVED_DIR,
        REJECTED_DIR,
        PUBLISHED_DIR,
        TEMP_DIR,
        CONFIG_DIR,
        LOGS_DIR,
        DB_DIR,
    ):
        folder.mkdir(parents=True, exist_ok=True)


def _find_binary(name: str, env_var: str, extra_candidates: list[Path]) -> str | None:
    """Locate an executable via env override, PATH, or known Windows install locations."""
    override = os.getenv(env_var, "").strip()
    if override and Path(override).is_file():
        return override

    found = shutil.which(name)
    if found:
        return found

    for candidate in extra_candidates:
        if candidate.is_file():
            return str(candidate)
    return None


def find_ffmpeg() -> str | None:
    """Return absolute path to ffmpeg.exe if available."""
    local_app = Path(os.getenv("LOCALAPPDATA", ""))
    return _find_binary(
        "ffmpeg",
        "FFMPEG_PATH",
        [
            BASE_DIR / "bin" / "ffmpeg.exe",
            local_app / "Microsoft" / "WinGet" / "Links" / "ffmpeg.exe",
            Path(r"C:\ffmpeg\bin\ffmpeg.exe"),
            Path(r"C:\Program Files\ffmpeg\bin\ffmpeg.exe"),
        ],
    )


def find_ffprobe() -> str | None:
    """Return absolute path to ffprobe.exe if available."""
    local_app = Path(os.getenv("LOCALAPPDATA", ""))
    ffmpeg_path = find_ffmpeg()
    candidates = [
        BASE_DIR / "bin" / "ffprobe.exe",
        local_app / "Microsoft" / "WinGet" / "Links" / "ffprobe.exe",
        Path(r"C:\ffmpeg\bin\ffprobe.exe"),
        Path(r"C:\Program Files\ffmpeg\bin\ffprobe.exe"),
    ]
    if ffmpeg_path:
        candidates.insert(0, Path(ffmpeg_path).parent / "ffprobe.exe")
    return _find_binary("ffprobe", "FFPROBE_PATH", candidates)


def find_ollama() -> str | None:
    """Return absolute path to ollama.exe if available."""
    local_app = Path(os.getenv("LOCALAPPDATA", ""))
    return _find_binary(
        "ollama",
        "OLLAMA_PATH",
        [
            local_app / "Programs" / "Ollama" / "ollama.exe",
            Path(r"C:\Program Files\Ollama\ollama.exe"),
        ],
    )


def get_hindi_font_path() -> Path:
    """Return the best available Hindi Devanagari font file path."""
    candidates = [
        FONTS_DIR / "NotoSansDevanagari-Bold.ttf",
        FONTS_DIR / "NotoSansDevanagari-Regular.ttf",
        Path(r"C:\Windows\Fonts\NirmalaB.ttf"),
        Path(r"C:\Windows\Fonts\Nirmala.ttc"),
        Path(r"C:\Windows\Fonts\mangalb.ttf"),
        Path(r"C:\Windows\Fonts\mangal.ttf"),
    ]
    for candidate in candidates:
        if candidate.is_file():
            return candidate
    return Path(r"C:\Windows\Fonts\Nirmala.ttc")


def get_hindi_font_family() -> str:
    """Return the font family name for libass subtitles."""
    if (FONTS_DIR / "NotoSansDevanagari-Bold.ttf").is_file() or (
        FONTS_DIR / "NotoSansDevanagari-Regular.ttf"
    ).is_file():
        return "Noto Sans Devanagari"
    return "Nirmala UI"


def setup_logging(level: int = logging.INFO) -> logging.Logger:
    """Configure rotating file + console logging for MoneyStories AI."""
    ensure_directories()
    logger = logging.getLogger("moneystories")
    if logger.handlers:
        return logger

    logger.setLevel(level)
    formatter = logging.Formatter(
        "%(asctime)s | %(levelname)-7s | %(name)s | %(message)s",
        datefmt="%Y-%m-%d %H:%M:%S",
    )

    file_handler = RotatingFileHandler(
        LOG_FILE, maxBytes=2 * 1024 * 1024, backupCount=3, encoding="utf-8"
    )
    file_handler.setFormatter(formatter)
    logger.addHandler(file_handler)

    stream_handler = logging.StreamHandler()
    stream_handler.setFormatter(formatter)
    logger.addHandler(stream_handler)
    return logger
