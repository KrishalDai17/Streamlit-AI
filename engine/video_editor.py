"""FFmpeg 9:16 vertical video assembly engine with transitions, ducked BGM & HarfBuzz captions."""

from __future__ import annotations

import json
import logging
import math
import shutil
import subprocess
import uuid
from datetime import datetime
from pathlib import Path
from typing import Any, Callable

import config
from database.db import Database, get_db
from engine.assets_manager import (
    ensure_default_audio_assets,
    fetch_visual_for_scene,
    pick_bgm_track,
)
from engine.subtitles import generate_subtitles
from engine.voice import synthesize_script_audio

logger = logging.getLogger("moneystories.video_editor")

TRANSITIONS = ["fade", "slideleft", "smoothup", "slideright", "wipeleft"]


class VideoRenderError(RuntimeError):
    """Raised when FFmpeg is missing or rendering/validation fails."""


def _escape_ffmpeg_filter_path(path: Path) -> str:
    """Escape Windows path characters for FFmpeg filter arguments (ass=... / fontsdir=...)."""
    posix = path.resolve().as_posix()
    return posix.replace(":", "\\:").replace("'", "\\'")


def _run_ffmpeg(args: list[str], label: str) -> None:
    creation_flags = getattr(subprocess, "CREATE_NO_WINDOW", 0)
    proc = subprocess.run(
        args,
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        creationflags=creation_flags,
    )
    if proc.returncode != 0:
        err_tail = (proc.stderr or proc.stdout or "")[-1200:]
        raise VideoRenderError(f"FFmpeg {label} failed (code {proc.returncode}):\n{err_tail}")


def probe_video_metadata(video_path: Path | str) -> dict[str, Any]:
    """Inspect rendered MP4 properties using ffprobe."""
    ffprobe = config.find_ffprobe()
    if not ffprobe:
        raise VideoRenderError("ffprobe.exe is missing. Install FFmpeg to verify rendered videos.")
    path = Path(video_path)
    if not path.is_file():
        raise VideoRenderError(f"Video file not found: {path}")

    creation_flags = getattr(subprocess, "CREATE_NO_WINDOW", 0)
    proc = subprocess.run(
        [
            ffprobe,
            "-v",
            "error",
            "-show_entries",
            "format=duration,size:stream=codec_type,codec_name,width,height,r_frame_rate",
            "-of",
            "json",
            str(path),
        ],
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        creationflags=creation_flags,
    )
    if proc.returncode != 0:
        raise VideoRenderError(f"ffprobe failed on {path}: {proc.stderr}")

    info = json.loads(proc.stdout)
    streams = info.get("streams", [])
    v_stream = next((s for s in streams if s.get("codec_type") == "video"), None)
    a_stream = next((s for s in streams if s.get("codec_type") == "audio"), None)
    duration = float(info.get("format", {}).get("duration", 0.0) or 0.0)
    size_bytes = int(info.get("format", {}).get("size", 0) or 0)

    fps_raw = str((v_stream or {}).get("r_frame_rate", "30/1"))
    fps = 30.0
    if "/" in fps_raw:
        num, den = fps_raw.split("/", 1)
        if float(den) > 0:
            fps = round(float(num) / float(den), 2)

    return {
        "duration_sec": round(duration, 2),
        "size_mb": round(size_bytes / (1024 * 1024), 2),
        "width": int((v_stream or {}).get("width", 0)),
        "height": int((v_stream or {}).get("height", 0)),
        "fps": fps,
        "video_codec": str((v_stream or {}).get("codec_name", "")),
        "audio_codec": str((a_stream or {}).get("codec_name", "")),
        "has_video": v_stream is not None,
        "has_audio": a_stream is not None,
    }


def _render_scene_clip(
    ffmpeg_bin: str,
    asset_info: dict[str, Any],
    duration_sec: float,
    scene_no: int,
    out_clip: Path,
    preset: str = "fast",
) -> None:
    """Render one 1080x1920 30fps visual scene clip with Ken Burns motion or cropped stock video."""
    w, h, fps = config.VIDEO_WIDTH, config.VIDEO_HEIGHT, config.VIDEO_FPS
    media_path = Path(asset_info["path"])
    media_type = asset_info.get("media_type", "image")
    frames = max(30, int(math.ceil(duration_sec * fps)) + 4)

    if media_type == "video" and media_path.is_file():
        # Loop video if shorter, cover-crop to 1080x1920, apply crisp dark editorial vignette
        vf = (
            f"scale={w}:{h}:force_original_aspect_ratio=increase,"
            f"crop={w}:{h},fps={fps},"
            f"eq=contrast=1.06:saturation=1.06:brightness=-0.06,"
            f"drawbox=x=0:y=0:w=iw:h=ih:color=black@0.26:t=fill,"
            f"format=yuv420p"
        )
        cmd = [
            ffmpeg_bin,
            "-y",
            "-stream_loop",
            "-1",
            "-i",
            str(media_path),
            "-t",
            f"{duration_sec:.3f}",
            "-vf",
            vf,
            "-an",
            "-c:v",
            "libx264",
            "-preset",
            preset,
            "-crf",
            "22",
            str(out_clip),
        ]
    else:
        # Pre-scale image and apply smooth centered Ken Burns zoom/pan at 30fps
        zoom_step = 0.00055
        if scene_no % 2 == 0:
            zp_expr = (
                f"scale=1240:2204:force_original_aspect_ratio=increase,"
                f"crop=1240:2204,"
                f"zoompan=z='min(zoom+{zoom_step},1.14)':x='iw/2-(iw/zoom/2)':y='ih/2-(ih/zoom/2)':"
                f"d={frames}:s={w}x{h}:fps={fps}"
            )
        else:
            zp_expr = (
                f"scale=1240:2204:force_original_aspect_ratio=increase,"
                f"crop=1240:2204,"
                f"zoompan=z='if(eq(on,1),1.12,max(1.0,zoom-{zoom_step}))':x='iw/2-(iw/zoom/2)':y='ih/2-(ih/zoom/2)':"
                f"d={frames}:s={w}x{h}:fps={fps}"
            )
        is_editorial_card = "_editorial" in media_path.name
        darken_filter = "" if is_editorial_card else "drawbox=x=0:y=0:w=iw:h=ih:color=black@0.32:t=fill,"
        vf = (
            f"{zp_expr},"
            f"{darken_filter}"
            f"format=yuv420p"
        )
        cmd = [
            ffmpeg_bin,
            "-y",
            "-loop",
            "1",
            "-i",
            str(media_path),
            "-t",
            f"{duration_sec:.3f}",
            "-vf",
            vf,
            "-an",
            "-c:v",
            "libx264",
            "-preset",
            preset,
            "-crf",
            "21",
            str(out_clip),
        ]

    _run_ffmpeg(cmd, f"scene {scene_no}")


def produce_short_video(
    script: dict[str, Any],
    story: dict[str, Any] | None = None,
    db: Database | None = None,
    existing_video_id: int | None = None,
    reuse_audio_data: dict[str, Any] | None = None,
    progress_cb: Callable[[str], None] | None = None,
) -> dict[str, Any]:
    """
    Full end-to-end production pipeline for one Hindi YouTube Short:
    1. Synthesize Hindi voice narration via Piper TTS (or reuse existing audio timings)
    2. Generate HarfBuzz-ready ASS + SRT synchronized subtitles
    3. Fetch stock footage / Wikimedia images / editorial motion-graphics cards
    4. Render 1080x1920 30fps MP4 with smooth transitions, progress bar, ducked BGM & SFX
    5. Save video into output/pending/ and record full provenance in SQLite
    """
    database = db or get_db()
    settings = database.get_all_settings()

    ffmpeg_bin = config.find_ffmpeg()
    if not ffmpeg_bin:
        raise VideoRenderError(
            "FFmpeg is not installed or not found. Install FFmpeg (winget install Gyan.FFmpeg) "
            "or set FFMPEG_PATH in .env."
        )

    story_data = story or database.get_story(int(script["story_id"])) or {}
    category = str(story_data.get("topic") or "Business Stories")

    stamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    job_id = f"{stamp}_{uuid.uuid4().hex[:6]}"
    job_temp = config.TEMP_DIR / job_id
    job_assets = job_temp / "assets"
    job_temp.mkdir(parents=True, exist_ok=True)
    job_assets.mkdir(parents=True, exist_ok=True)

    try:
        # 1. Voice Narration
        if reuse_audio_data and Path(reuse_audio_data.get("audio_path", "")).is_file():
            voice_data = reuse_audio_data
        else:
            audio_out = config.AUDIO_DIR / f"narration_{job_id}.wav"
            voice_data = synthesize_script_audio(
                script=script,
                output_wav_path=audio_out,
                voice_id=settings.get("piper_voice"),
                speaking_speed=float(settings.get("speaking_speed", "1.0") or "1.0"),
                db=database,
                progress_cb=progress_cb,
            )

        audio_path = Path(voice_data["audio_path"])
        total_duration = float(voice_data["duration_sec"])
        scene_timings = list(voice_data["scene_timings"])
        sentence_timings = list(voice_data["sentence_timings"])

        # 2. Synchronized Subtitles + Kinetic Scene Cards
        if progress_cb:
            progress_cb("Generating synchronized Hindi captions (ASS + SRT)...")
        ass_path = config.TEMP_DIR / f"subtitles_{job_id}.ass"
        srt_path = config.AUDIO_DIR / f"subtitles_{job_id}.srt"
        sub_res = generate_subtitles(
            sentence_timings=sentence_timings,
            scene_timings=scene_timings,
            ass_path=ass_path,
            srt_path=srt_path,
            style_settings=settings,
            brand_watermark=settings.get("brand_watermark", "MoneyStories AI"),
            topic_label=category,
        )

        # 3. Visual Asset Collection per scene
        if progress_cb:
            progress_cb("Collecting stock visuals & editorial motion graphics...")
        used_urls: set[str] = set()
        attributions: list[dict[str, Any]] = []
        scene_clips: list[Path] = []
        min_scene_dur = min(
            (max(0.8, float(sc.get("duration_sec", 6.0))) for sc in scene_timings),
            default=4.0,
        )
        transition_sec = round(min(0.35, min_scene_dur * 0.4), 2) if len(scene_timings) > 1 else 0.0
        preset = settings.get("video_preset", "fast") or "fast"
        pexels_key = settings.get("pexels_api_key", "")
        pixabay_key = settings.get("pixabay_api_key", "")
        visual_mode = settings.get("preferred_visual_mode", "auto")

        scene_base_durs: list[float] = []
        for idx, sc in enumerate(scene_timings):
            sc_no = int(sc.get("scene_no", idx + 1))
            base_dur = max(0.8, float(sc.get("duration_sec", 6.0)))
            scene_base_durs.append(base_dur)
            # Pad interior overlap so xfade keeps total video duration == audio duration
            clip_dur = base_dur + (transition_sec if idx < len(scene_timings) - 1 else 0.0)
            asset_info = fetch_visual_for_scene(
                query=str(sc.get("visual_suggestion", "business finance office")),
                scene_no=sc_no,
                total_scenes=len(scene_timings),
                mood=str(sc.get("mood", "insight")),
                category=category,
                dest_dir=job_assets,
                used_urls=used_urls,
                pexels_key=pexels_key,
                pixabay_key=pixabay_key,
                visual_mode=visual_mode,
                story_title=str(story_data.get("title", "")),
            )
            attributions.append(asset_info["attribution"])
            clip_out = job_temp / f"scene_clip_{idx + 1}.mp4"
            if progress_cb:
                progress_cb(f"Rendering scene {idx + 1}/{len(scene_timings)}...")
            _render_scene_clip(
                ffmpeg_bin=ffmpeg_bin,
                asset_info=asset_info,
                duration_sec=clip_dur,
                scene_no=sc_no,
                out_clip=clip_out,
                preset=preset,
            )
            scene_clips.append(clip_out)

        # 4. Background Music & SFX
        audio_assets = ensure_default_audio_assets()
        bgm_path, bgm_attr = pick_bgm_track(
            preferred_mood=str(scene_timings[0].get("mood", "curiosity")) if scene_timings else "curiosity"
        )
        attributions.append({"scene_no": 0, **bgm_attr})
        attributions.append(
            {
                "scene_no": 0,
                "provider": "Google Fonts",
                "creator": "Noto Sans Devanagari / System Nirmala UI",
                "license": "OFL-1.1 / Windows System Font",
                "url": "https://fonts.google.com/noto/specimen/Noto+Sans+Devanagari",
            }
        )

        # 5. Final FFmpeg Composite: xfade scenes + progress bar + ASS burn-in + ducked BGM + whoosh SFX
        if progress_cb:
            progress_cb("Compositing final 1080x1920 Short with subtitles & audio mix...")

        pending_mp4 = config.PENDING_DIR / f"short_{job_id}.mp4"
        thumb_jpg = config.PENDING_DIR / f"thumb_{job_id}.jpg"
        final_ass_copy = config.PENDING_DIR / f"captions_{job_id}.ass"
        shutil.copy2(ass_path, final_ass_copy)

        cmd: list[str] = [ffmpeg_bin, "-y"]
        for clip in scene_clips:
            cmd.extend(["-i", str(clip)])
        narration_idx = len(scene_clips)
        bgm_idx = narration_idx + 1
        sfx_idx = narration_idx + 2
        cmd.extend(["-i", str(audio_path)])
        cmd.extend(["-stream_loop", "-1", "-i", str(bgm_path)])
        cmd.extend(["-i", str(audio_assets["whoosh_sfx"])])

        filter_parts: list[str] = []
        # Video transition chain
        if len(scene_clips) == 1:
            current_v = "[0:v]"
        else:
            prev_label = "[0:v]"
            for idx in range(1, len(scene_clips)):
                xfade_offset = round(sum(scene_base_durs[:idx]), 3)
                trans_name = TRANSITIONS[(idx - 1) % len(TRANSITIONS)]
                out_label = f"[vxf{idx}]"
                filter_parts.append(
                    f"{prev_label}[{idx}:v]xfade=transition={trans_name}:duration={transition_sec}:offset={xfade_offset:.3f}{out_label}"
                )
                prev_label = out_label
            current_v = prev_label

        # Animated top reading progress bar (via overlay t) + HarfBuzz ASS captions + scene cards
        ass_escaped = _escape_ffmpeg_filter_path(final_ass_copy)
        fonts_dir_escaped = _escape_ffmpeg_filter_path(config.FONTS_DIR)
        dur_safe = max(1.0, total_duration)
        filter_parts.append(
            f"color=c=#1E293B@0.85:s={config.VIDEO_WIDTH}x10:r={config.VIDEO_FPS},format=rgba[pbg];"
            f"color=c=#FFD166@0.95:s={config.VIDEO_WIDTH}x10:r={config.VIDEO_FPS},format=rgba[pfg];"
            f"{current_v}[pbg]overlay=x=0:y=0:shortest=1[vp1];"
            f"[vp1][pfg]overlay=x='-{config.VIDEO_WIDTH}+min({config.VIDEO_WIDTH},{config.VIDEO_WIDTH}*t/{dur_safe:.3f})':y=0:shortest=1,"
            f"ass=filename='{ass_escaped}':fontsdir='{fonts_dir_escaped}',"
            f"format=yuv420p[vout]"
        )

        # Audio chain: normalize narration, duck BGM under narration, add subtle transition whooshes
        bgm_vol = max(0.03, min(0.35, float(settings.get("bgm_volume", "0.14") or "0.14")))
        fade_out_start = max(0.5, total_duration - 1.2)
        filter_parts.append(
            f"[{narration_idx}:a]aformat=sample_rates=48000:channel_layouts=stereo,apad=whole_dur={total_duration:.3f}[narr_pad];"
            f"[narr_pad]asplit=2[narr_main][narr_sc];"
            f"[{bgm_idx}:a]aformat=sample_rates=48000:channel_layouts=stereo,"
            f"atrim=0:{total_duration:.3f},volume={bgm_vol:.3f},"
            f"afade=t=in:st=0:d=0.8,afade=t=out:st={fade_out_start:.3f}:d=1.1[bgm_trim];"
            f"[bgm_trim][narr_sc]sidechaincompress=threshold=0.025:ratio=5:attack=20:release=260[bgm_duck]"
        )

        audio_mix_inputs = "[narr_main][bgm_duck]"
        mix_count = 2
        if len(scene_timings) > 1:
            # Place up to 4 subtle scene transition whooshes at scene boundaries
            boundary_ms: list[int] = []
            for sc in scene_timings[1:5]:
                b_ms = max(0, int(sc.get("start_ms", 0)) - 180)
                boundary_ms.append(b_ms)
            if boundary_ms:
                sfx_splits = "".join(f"[sfx{i}]" for i in range(len(boundary_ms)))
                filter_parts.append(
                    f"[{sfx_idx}:a]aformat=sample_rates=48000:channel_layouts=stereo,volume=0.22,"
                    f"asplit={len(boundary_ms)}{sfx_splits}"
                )
                for i, d_ms in enumerate(boundary_ms):
                    filter_parts.append(f"[sfx{i}]adelay={d_ms}|{d_ms}[sfxd{i}]")
                    audio_mix_inputs += f"[sfxd{i}]"
                    mix_count += 1

        filter_parts.append(
            f"{audio_mix_inputs}amix=inputs={mix_count}:duration=first:normalize=0,"
            f"alimiter=limit=0.95[aout]"
        )

        cmd.extend(
            [
                "-filter_complex",
                ";".join(filter_parts),
                "-map",
                "[vout]",
                "-map",
                "[aout]",
                "-t",
                f"{total_duration:.3f}",
                "-c:v",
                "libx264",
                "-preset",
                preset,
                "-crf",
                "20",
                "-r",
                str(config.VIDEO_FPS),
                "-pix_fmt",
                "yuv420p",
                "-c:a",
                "aac",
                "-b:a",
                "192k",
                "-movflags",
                "+faststart",
                str(pending_mp4),
            ]
        )

        _run_ffmpeg(cmd, "final composite")

        # 6. Extract crisp thumbnail frame at 1.2s (or 25% duration)
        thumb_time = min(1.5, max(0.3, total_duration * 0.2))
        _run_ffmpeg(
            [
                ffmpeg_bin,
                "-y",
                "-ss",
                f"{thumb_time:.2f}",
                "-i",
                str(pending_mp4),
                "-frames:v",
                "1",
                "-q:v",
                "3",
                str(thumb_jpg),
            ],
            "thumbnail capture",
        )

        # 7. Verify output integrity via ffprobe
        probe = probe_video_metadata(pending_mp4)
        if not probe["has_video"] or not probe["has_audio"]:
            raise VideoRenderError("Rendered MP4 is missing video or audio stream.")
        if probe["width"] != config.VIDEO_WIDTH or probe["height"] != config.VIDEO_HEIGHT:
            raise VideoRenderError(
                f"Expected {config.VIDEO_WIDTH}x{config.VIDEO_HEIGHT}, got {probe['width']}x{probe['height']}"
            )

        video_payload: dict[str, Any] = {
            "story_id": int(script["story_id"]),
            "script_id": int(script["id"]),
            "title": str(script.get("video_title", "MoneyStories AI Short")),
            "description": str(script.get("description", "")),
            "hashtags": list(script.get("hashtags", [])),
            "status": "pending",
            "audio_path": str(audio_path),
            "video_path": str(pending_mp4),
            "subtitle_path": sub_res["srt_path"] or str(final_ass_copy),
            "thumbnail_path": str(thumb_jpg) if thumb_jpg.is_file() else "",
            "duration_sec": probe["duration_sec"],
            "width": probe["width"],
            "height": probe["height"],
            "fps": int(round(probe["fps"])),
            "voice_model": str(voice_data["voice_model"]),
            "voice_speed": float(voice_data["speaking_speed"]),
            "bgm_track": bgm_path.name,
            "asset_attributions": attributions,
            "youtube_privacy": settings.get("youtube_default_privacy", "private"),
            "upload_status": "not_uploaded",
        }

        if existing_video_id:
            database.update_video(existing_video_id, video_payload)
            video_id = existing_video_id
        else:
            video_id = database.create_video(video_payload)

        video_payload["id"] = video_id
        database.add_log(
            message=f"Rendered Short #{video_id}: {video_payload['title']} ({probe['duration_sec']}s, {probe['width']}x{probe['height']})",
            level="INFO",
            stage="video_editor",
            video_id=video_id,
            story_id=int(script["story_id"]),
        )
        return video_payload

    finally:
        shutil.rmtree(job_temp, ignore_errors=True)
