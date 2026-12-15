"""Free stock media retrieval, Wikimedia fallback, editorial graphics & CC0 BGM generator."""

from __future__ import annotations

import logging
import math
import random
import re
import wave
from pathlib import Path
from typing import Any

import numpy as np
import requests
from PIL import Image, ImageDraw

import config

logger = logging.getLogger("moneystories.assets")

USER_AGENT = "MoneyStoriesAI/1.0 (+https://github.com/local/moneystories; educational shorts)"

MOOD_PALETTES: dict[str, tuple[tuple[int, int, int], tuple[int, int, int], tuple[int, int, int]]] = {
    "curiosity": ((12, 18, 36), (22, 42, 78), (255, 209, 102)),
    "tension": ((28, 12, 22), (62, 18, 36), (255, 99, 132)),
    "success": ((10, 28, 26), (18, 66, 56), (6, 214, 160)),
    "insight": ((15, 23, 42), (38, 36, 78), (56, 189, 248)),
}

ALLOWED_WIKIMEDIA_LICENSES = ("cc0", "public domain", "cc by", "cc-by", "pdm", "pd")


def ensure_default_audio_assets() -> dict[str, Path]:
    """
    Create clean, 100% CC0 copyright-free ambient music loops and a subtle
    transition whoosh SFX locally if no music files exist yet.
    """
    config.MUSIC_DIR.mkdir(parents=True, exist_ok=True)
    corporate_bgm = config.MUSIC_DIR / "corporate_pulse_cc0.wav"
    documentary_bgm = config.MUSIC_DIR / "deep_documentary_cc0.wav"
    whoosh_sfx = config.MUSIC_DIR / "sfx_whoosh_cc0.wav"

    sr = 44100
    if not corporate_bgm.is_file():
        _synth_ambient_bgm(corporate_bgm, sr=sr, duration_sec=24.0, base_freqs=(110.0, 146.83, 164.81, 130.81), pulse_hz=2.0)
    if not documentary_bgm.is_file():
        _synth_ambient_bgm(documentary_bgm, sr=sr, duration_sec=24.0, base_freqs=(98.0, 116.54, 130.81, 146.83), pulse_hz=1.5)
    if not whoosh_sfx.is_file():
        _synth_whoosh_sfx(whoosh_sfx, sr=sr, duration_sec=0.42)

    return {
        "corporate_bgm": corporate_bgm,
        "documentary_bgm": documentary_bgm,
        "whoosh_sfx": whoosh_sfx,
    }


def _synth_ambient_bgm(
    out_path: Path,
    sr: int = 44100,
    duration_sec: float = 24.0,
    base_freqs: tuple[float, ...] = (110.0, 146.83, 164.81, 130.81),
    pulse_hz: float = 2.0,
) -> None:
    """Generate a warm, low-fatigue ambient pad loop suitable under Hindi voiceover."""
    n_samples = int(sr * duration_sec)
    t = np.linspace(0.0, duration_sec, n_samples, endpoint=False, dtype=np.float32)
    mix = np.zeros(n_samples, dtype=np.float32)

    seg_len = n_samples // len(base_freqs)
    for i, root in enumerate(base_freqs):
        start = i * seg_len
        end = n_samples if i == len(base_freqs) - 1 else (i + 1) * seg_len
        seg_t = t[start:end] - t[start]
        # Smooth chord envelope
        fade = min(int(sr * 0.4), (end - start) // 4)
        env = np.ones(end - start, dtype=np.float32)
        if fade > 0:
            env[:fade] = np.linspace(0.2, 1.0, fade, dtype=np.float32)
            env[-fade:] = np.linspace(1.0, 0.2, fade, dtype=np.float32)
        chord = (
            0.45 * np.sin(2 * math.pi * root * seg_t)
            + 0.25 * np.sin(2 * math.pi * (root * 1.5) * seg_t)
            + 0.15 * np.sin(2 * math.pi * (root * 2.0) * seg_t)
            + 0.10 * np.sin(2 * math.pi * (root * 2.5) * seg_t)
        )
        # Subtle rhythmic pulse
        lfo = 0.72 + 0.28 * np.sin(2 * math.pi * pulse_hz * seg_t)
        mix[start:end] += chord * env * lfo

    # Soft low-pass smoothing via 5-tap moving average to keep BGM warm & non-intrusive
    kernel = np.ones(7, dtype=np.float32) / 7.0
    mix = np.convolve(mix, kernel, mode="same")
    max_val = float(np.max(np.abs(mix))) or 1.0
    pcm = np.clip((mix / max_val) * 0.45 * 32767.0, -32768, 32767).astype(np.int16)
    stereo = np.column_stack([pcm, pcm]).ravel()

    with wave.open(str(out_path), "wb") as wf:
        wf.setnchannels(2)
        wf.setsampwidth(2)
        wf.setframerate(sr)
        wf.writeframes(stereo.tobytes())


def _synth_whoosh_sfx(out_path: Path, sr: int = 44100, duration_sec: float = 0.42) -> None:
    """Generate a subtle soft air whoosh for scene transitions."""
    n = int(sr * duration_sec)
    t = np.linspace(0.0, duration_sec, n, endpoint=False, dtype=np.float32)
    rng = np.random.default_rng(42)
    noise = rng.normal(0.0, 1.0, n).astype(np.float32)
    # Smooth noise into soft whoosh
    kernel = np.ones(45, dtype=np.float32) / 45.0
    filtered = np.convolve(noise, kernel, mode="same")
    env = np.sin(math.pi * (t / duration_sec)) ** 2
    tone = 0.18 * np.sin(2 * math.pi * (180.0 + 240.0 * (t / duration_sec)) * t)
    sig = (filtered * 2.4 + tone) * env
    max_val = float(np.max(np.abs(sig))) or 1.0
    pcm = np.clip((sig / max_val) * 0.35 * 32767.0, -32768, 32767).astype(np.int16)
    stereo = np.column_stack([pcm, pcm]).ravel()

    with wave.open(str(out_path), "wb") as wf:
        wf.setnchannels(2)
        wf.setsampwidth(2)
        wf.setframerate(sr)
        wf.writeframes(stereo.tobytes())


def pick_bgm_track(preferred_mood: str = "curiosity") -> tuple[Path, dict[str, str]]:
    """Select an available royalty-free background music track and return its license info."""
    defaults = ensure_default_audio_assets()
    user_tracks = [
        p
        for p in sorted(config.MUSIC_DIR.iterdir())
        if p.suffix.lower() in {".mp3", ".wav", ".m4a"} and not p.name.startswith("sfx_")
    ]
    custom_tracks = [p for p in user_tracks if not p.name.endswith("_cc0.wav")]
    if custom_tracks:
        chosen = random.choice(custom_tracks)
        return chosen, {
            "provider": "Local Music Folder",
            "title": chosen.name,
            "license": "User-provided track in assets/music (verify rights)",
            "url": str(chosen),
        }

    chosen = defaults["documentary_bgm"] if preferred_mood in {"tension", "insight"} else defaults["corporate_bgm"]
    return chosen, {
        "provider": "MoneyStories AI Procedural Audio",
        "title": chosen.name,
        "license": "CC0-1.0 (Royalty-free procedural synthesis)",
        "url": "local://assets/music",
    }


def _download_binary(url: str, dest: Path, timeout: int = 35) -> Path:
    dest.parent.mkdir(parents=True, exist_ok=True)
    tmp = dest.with_suffix(dest.suffix + ".part")
    with requests.get(url, headers={"User-Agent": USER_AGENT}, stream=True, timeout=timeout) as resp:
        resp.raise_for_status()
        with open(tmp, "wb") as f:
            for chunk in resp.iter_content(chunk_size=128 * 1024):
                if chunk:
                    f.write(chunk)
    tmp.replace(dest)
    return dest


def _search_pexels(query: str, api_key: str, dest_dir: Path, used_urls: set[str], idx: int) -> dict[str, Any] | None:
    if not api_key.strip():
        return None
    headers = {"Authorization": api_key.strip(), "User-Agent": USER_AGENT}
    try:
        r = requests.get(
            "https://api.pexels.com/videos/search",
            headers=headers,
            params={"query": query, "orientation": "portrait", "per_page": 5, "size": "medium"},
            timeout=12,
        )
        if r.status_code == 200:
            for vid in r.json().get("videos", []):
                page_url = str(vid.get("url", ""))
                if page_url in used_urls:
                    continue
                files = sorted(
                    vid.get("video_files", []),
                    key=lambda x: abs((x.get("height") or 0) - 1280),
                )
                mp4_files = [vf for vf in files if vf.get("file_type") == "video/mp4" and vf.get("link")]
                if mp4_files:
                    chosen_file = mp4_files[0]
                    out_file = _download_binary(chosen_file["link"], dest_dir / f"scene_{idx}_pexels.mp4")
                    used_urls.add(page_url)
                    return {
                        "media_type": "video",
                        "path": str(out_file),
                        "attribution": {
                            "scene_no": idx,
                            "provider": "Pexels Video",
                            "creator": str(vid.get("user", {}).get("name", "Pexels Creator")),
                            "license": "Pexels Free License",
                            "url": page_url,
                        },
                    }
    except Exception as exc:
        logger.debug("Pexels video lookup skipped: %s", exc)

    try:
        r = requests.get(
            "https://api.pexels.com/v1/search",
            headers=headers,
            params={"query": query, "orientation": "portrait", "per_page": 5},
            timeout=12,
        )
        if r.status_code == 200:
            for photo in r.json().get("photos", []):
                page_url = str(photo.get("url", ""))
                if page_url in used_urls:
                    continue
                img_url = photo.get("src", {}).get("large2x") or photo.get("src", {}).get("large")
                if img_url:
                    out_file = _download_binary(img_url, dest_dir / f"scene_{idx}_pexels.jpg")
                    used_urls.add(page_url)
                    return {
                        "media_type": "image",
                        "path": str(out_file),
                        "attribution": {
                            "scene_no": idx,
                            "provider": "Pexels Photo",
                            "creator": str(photo.get("photographer", "Pexels Photographer")),
                            "license": "Pexels Free License",
                            "url": page_url,
                        },
                    }
    except Exception as exc:
        logger.debug("Pexels photo lookup skipped: %s", exc)
    return None


def _search_pixabay(query: str, api_key: str, dest_dir: Path, used_urls: set[str], idx: int) -> dict[str, Any] | None:
    if not api_key.strip():
        return None
    try:
        r = requests.get(
            "https://pixabay.com/api/videos/",
            params={"key": api_key.strip(), "q": query, "per_page": 5, "safesearch": "true"},
            timeout=12,
        )
        if r.status_code == 200:
            for hit in r.json().get("hits", []):
                page_url = str(hit.get("pageURL", ""))
                if page_url in used_urls:
                    continue
                videos = hit.get("videos", {})
                candidate = videos.get("medium") or videos.get("small") or videos.get("large")
                if candidate and candidate.get("url"):
                    out_file = _download_binary(candidate["url"], dest_dir / f"scene_{idx}_pixabay.mp4")
                    used_urls.add(page_url)
                    return {
                        "media_type": "video",
                        "path": str(out_file),
                        "attribution": {
                            "scene_no": idx,
                            "provider": "Pixabay Video",
                            "creator": str(hit.get("user", "Pixabay Creator")),
                            "license": "Pixabay Content License",
                            "url": page_url,
                        },
                    }
    except Exception as exc:
        logger.debug("Pixabay video lookup skipped: %s", exc)

    try:
        r = requests.get(
            "https://pixabay.com/api/",
            params={"key": api_key.strip(), "q": query, "image_type": "photo", "per_page": 5, "safesearch": "true"},
            timeout=12,
        )
        if r.status_code == 200:
            for hit in r.json().get("hits", []):
                page_url = str(hit.get("pageURL", ""))
                if page_url in used_urls:
                    continue
                img_url = hit.get("largeImageURL")
                if img_url:
                    out_file = _download_binary(img_url, dest_dir / f"scene_{idx}_pixabay.jpg")
                    used_urls.add(page_url)
                    return {
                        "media_type": "image",
                        "path": str(out_file),
                        "attribution": {
                            "scene_no": idx,
                            "provider": "Pixabay Photo",
                            "creator": str(hit.get("user", "Pixabay Photographer")),
                            "license": "Pixabay Content License",
                            "url": page_url,
                        },
                    }
    except Exception as exc:
        logger.debug("Pixabay photo lookup skipped: %s", exc)
    return None


def _fetch_wikipedia_lead_image(
    story_title: str, dest_dir: Path, used_urls: set[str], idx: int
) -> dict[str, Any] | None:
    """Fetch the exact Wikipedia article's lead image (zero API key, relevant to subject)."""
    clean_title = story_title.split("(")[0].strip()
    if not clean_title:
        return None
    try:
        resp = requests.get(
            "https://en.wikipedia.org/w/api.php",
            headers={"User-Agent": USER_AGENT},
            params={
                "action": "query",
                "titles": clean_title,
                "prop": "pageimages|info",
                "piprop": "thumbnail|name",
                "pithumbsize": 1280,
                "inprop": "url",
                "redirects": 1,
                "format": "json",
            },
            timeout=12,
        )
        if resp.status_code != 200:
            return None
        pages = resp.json().get("query", {}).get("pages", {})
        for pid, page in pages.items():
            if str(pid) == "-1":
                continue
            thumb = page.get("thumbnail") or {}
            img_url = str(thumb.get("source", ""))
            w = int(thumb.get("width", 0))
            h = int(thumb.get("height", 0))
            if not img_url or w < 450 or h < 350:
                continue
            if img_url in used_urls:
                continue
            lower_url = img_url.lower()
            if not any(lower_url.endswith(ext) for ext in (".jpg", ".jpeg", ".png")):
                continue
            suffix = ".png" if lower_url.endswith(".png") else ".jpg"
            out_file = _download_binary(img_url, dest_dir / f"scene_{idx}_wiki{suffix}")
            used_urls.add(img_url)
            page_url = str(page.get("fullurl", f"https://en.wikipedia.org/wiki/{clean_title.replace(' ', '_')}"))
            return {
                "media_type": "image",
                "path": str(out_file),
                "attribution": {
                    "scene_no": idx,
                    "provider": "Wikipedia Lead Media",
                    "creator": str(page.get("pageimage", "Wikipedia Media")),
                    "license": "Wikimedia / Public Reference (verify reuse rights before commercial use)",
                    "url": page_url,
                },
            }
    except Exception as exc:
        logger.debug("Wikipedia lead image lookup skipped for '%s': %s", story_title, exc)
    return None


def generate_editorial_card(
    out_path: Path,
    scene_no: int,
    total_scenes: int,
    mood: str = "insight",
    category: str = "Business Story",
) -> dict[str, Any]:
    """
    Create a crisp 1080x1920 dark-finance motion-graphics backdrop card using Pillow.
    All Hindi text overlays are handled separately by FFmpeg libass/HarfBuzz so
    Devanagari characters never break.
    """
    w, h = config.VIDEO_WIDTH, config.VIDEO_HEIGHT
    top_rgb, bot_rgb, accent_rgb = MOOD_PALETTES.get(mood, MOOD_PALETTES["insight"])

    # Fast vertical gradient via NumPy
    y_ratio = np.linspace(0.0, 1.0, h, dtype=np.float32)[:, None, None]
    top_arr = np.array(top_rgb, dtype=np.float32)[None, None, :]
    bot_arr = np.array(bot_rgb, dtype=np.float32)[None, None, :]
    grad = np.clip(top_arr * (1.0 - y_ratio) + bot_arr * y_ratio, 0, 255).astype(np.uint8)
    bg_arr = np.repeat(grad, w, axis=1)

    img = Image.fromarray(bg_arr, mode="RGB").convert("RGBA")
    overlay = Image.new("RGBA", (w, h), (0, 0, 0, 0))
    draw = ImageDraw.Draw(overlay)

    # Subtle architectural financial grid
    grid_color = (255, 255, 255, 16)
    for gx in range(60, w, 90):
        draw.line([(gx, 120), (gx, h - 180)], fill=grid_color, width=1)
    for gy in range(160, h - 160, 90):
        draw.line([(40, gy), (w - 40, gy)], fill=grid_color, width=1)

    # Glowing geometric accent aura
    ar, ag, ab = accent_rgb
    for radius, alpha in ((380, 16), (260, 22), (150, 28)):
        cx, cy = (w // 2) + ((scene_no % 2) * 140 - 70), 860 + (scene_no * 35) % 160
        draw.ellipse(
            [cx - radius, cy - radius, cx + radius, cy + radius],
            fill=(ar, ag, ab, alpha),
        )

    # Visual motif varies across scenes so every segment feels fresh
    motif = scene_no % 4
    rng = random.Random(scene_no * 1337 + len(category))
    chart_left, chart_right = 110, w - 110
    chart_top, chart_bot = 520, 1140
    draw.rounded_rectangle(
        [chart_left - 24, chart_top - 30, chart_right + 24, chart_bot + 30],
        radius=28,
        fill=(10, 15, 28, 135),
        outline=(ar, ag, ab, 95),
        width=2,
    )

    if motif in (1, 2):
        # Stylized financial bars & trend curve
        bar_count = 10
        bar_span = (chart_right - chart_left) // bar_count
        pts: list[tuple[int, int]] = []
        cur_val = rng.uniform(0.35, 0.65)
        for b in range(bar_count):
            delta = rng.uniform(-0.12, 0.22) if mood != "tension" else rng.uniform(-0.22, 0.10)
            cur_val = max(0.15, min(0.92, cur_val + delta))
            bx = chart_left + b * bar_span + bar_span // 2
            by = int(chart_bot - cur_val * (chart_bot - chart_top - 80))
            pts.append((bx, by))
            bar_w = max(20, bar_span // 3)
            draw.rounded_rectangle(
                [bx - bar_w // 2, by, bx + bar_w // 2, chart_bot - 20],
                radius=6,
                fill=(ar, ag, ab, 60 if b < bar_count - 1 else 130),
            )
        for i in range(len(pts) - 1):
            draw.line([pts[i], pts[i + 1]], fill=(ar, ag, ab, 220), width=6)
        for px, py in pts:
            draw.ellipse([px - 9, py - 9, px + 9, py + 9], fill=(255, 255, 255, 240), outline=(ar, ag, ab, 255), width=3)
    elif motif == 3:
        # Concentric radial growth target rings
        rcx, rcy = w // 2, (chart_top + chart_bot) // 2
        for idx_r, rad in enumerate((230, 170, 110, 55)):
            alpha_ring = 55 + idx_r * 45
            draw.arc([rcx - rad, rcy - rad, rcx + rad, rcy + rad], start=20 * idx_r, end=270 + 20 * idx_r, fill=(ar, ag, ab, alpha_ring), width=14)
        draw.ellipse([rcx - 26, rcy - 26, rcx + 26, rcy + 26], fill=(255, 255, 255, 230))
    else:
        # Milestone timeline nodes
        line_y = (chart_top + chart_bot) // 2
        draw.line([(chart_left + 40, line_y), (chart_right - 40, line_y)], fill=(ar, ag, ab, 170), width=6)
        for n_i in range(4):
            nx = chart_left + 80 + n_i * ((chart_right - chart_left - 160) // 3)
            active = n_i == (scene_no % 4)
            rad = 26 if active else 16
            draw.ellipse([nx - rad, line_y - rad, nx + rad, line_y + rad], fill=(ar, ag, ab, 235 if active else 120), outline=(255, 255, 255, 220), width=3)
            bar_h = 80 + (n_i * 35)
            y_end = line_y - bar_h if n_i % 2 == 0 else line_y + bar_h
            draw.line([(nx, line_y), (nx, y_end)], fill=(255, 255, 255, 110), width=3)
            draw.rounded_rectangle([nx - 45, y_end - 18, nx + 45, y_end + 18], radius=9, fill=(ar, ag, ab, 80))

    # Scene indicator dots near lower middle
    dot_y = 1220
    dot_gap = 34
    start_dx = w // 2 - ((total_scenes - 1) * dot_gap) // 2
    for s_idx in range(1, total_scenes + 1):
        dx = start_dx + (s_idx - 1) * dot_gap
        r_dot = 9 if s_idx == scene_no else 6
        fill_dot = (ar, ag, ab, 255) if s_idx == scene_no else (255, 255, 255, 85)
        draw.ellipse([dx - r_dot, dot_y - r_dot, dx + r_dot, dot_y + r_dot], fill=fill_dot)

    combined = Image.alpha_composite(img, overlay).convert("RGB")
    out_path.parent.mkdir(parents=True, exist_ok=True)
    combined.save(out_path, format="PNG", optimize=True)

    return {
        "media_type": "image",
        "path": str(out_path),
        "attribution": {
            "scene_no": scene_no,
            "provider": "MoneyStories AI Motion Graphics",
            "creator": "Local Editorial Canvas",
            "license": "CC0-1.0 (Generated locally)",
            "url": "local://generated",
        },
    }


def fetch_visual_for_scene(
    query: str,
    scene_no: int,
    total_scenes: int,
    mood: str,
    category: str,
    dest_dir: Path,
    used_urls: set[str],
    pexels_key: str = "",
    pixabay_key: str = "",
    visual_mode: str = "auto",
    story_title: str = "",
) -> dict[str, Any]:
    """
    Acquire the best visual asset for a scene using Pexels -> Pixabay ->
    exact Wikipedia Subject Lead Photo (Scene 1) -> Local Editorial Motion Graphics fallback.
    """
    if visual_mode != "graphics_only":
        if pexels_key:
            res = _search_pexels(query, pexels_key, dest_dir, used_urls, scene_no)
            if res:
                return res
        if pixabay_key:
            res = _search_pixabay(query, pixabay_key, dest_dir, used_urls, scene_no)
            if res:
                return res
        if scene_no == 1 and story_title:
            res = _fetch_wikipedia_lead_image(story_title, dest_dir, used_urls, scene_no)
            if res:
                return res

    card_path = dest_dir / f"scene_{scene_no}_editorial.png"
    return generate_editorial_card(
        out_path=card_path,
        scene_no=scene_no,
        total_scenes=total_scenes,
        mood=mood,
        category=category,
    )
