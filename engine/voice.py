"""Local Hindi AI voice generation via Piper TTS with exact timing & license checks."""

from __future__ import annotations

import gc
import logging
import re
import wave
from pathlib import Path
from typing import Any, Callable

import numpy as np
import requests

import config
from database.db import Database, get_db

logger = logging.getLogger("moneystories.voice")


class VoiceGenerationError(RuntimeError):
    """Raised when Piper TTS or its Hindi voice model cannot be loaded or synthesized."""


def get_voice_license_info(voice_id: str) -> dict[str, Any]:
    """Return license & commercial-usage verification metadata for a Piper voice."""
    return dict(
        config.PIPER_VOICE_CATALOG.get(
            voice_id,
            {
                "display_name": voice_id,
                "license_name": "Unknown",
                "commercial_status": "REVIEW_REQUIRED",
                "license_note": "Verify the model card license before commercial publication.",
            },
        )
    )


def get_voice_paths(voice_id: str) -> tuple[Path, Path, Path]:
    """Return local paths for .onnx, .onnx.json, and MODEL_CARD."""
    onnx_path = config.PIPER_MODELS_DIR / f"{voice_id}.onnx"
    json_path = config.PIPER_MODELS_DIR / f"{voice_id}.onnx.json"
    card_path = config.PIPER_MODELS_DIR / f"{voice_id}.MODEL_CARD.md"
    return onnx_path, json_path, card_path


def is_voice_downloaded(voice_id: str) -> bool:
    onnx_path, json_path, _ = get_voice_paths(voice_id)
    return onnx_path.is_file() and onnx_path.stat().st_size > 1_000_000 and json_path.is_file()


def _download_file(url: str, dest: Path, progress_cb: Callable[[str], None] | None = None) -> None:
    dest.parent.mkdir(parents=True, exist_ok=True)
    tmp_path = dest.with_suffix(dest.suffix + ".part")
    if progress_cb:
        progress_cb(f"Downloading {dest.name}...")
    with requests.get(url, stream=True, timeout=60) as resp:
        resp.raise_for_status()
        with open(tmp_path, "wb") as f:
            for chunk in resp.iter_content(chunk_size=1024 * 256):
                if chunk:
                    f.write(chunk)
    tmp_path.replace(dest)


def ensure_voice_downloaded(
    voice_id: str, progress_cb: Callable[[str], None] | None = None
) -> tuple[Path, Path]:
    """Ensure the requested Piper Hindi voice ONNX + JSON config exist locally."""
    if voice_id not in config.PIPER_VOICE_CATALOG:
        raise VoiceGenerationError(
            f"Unknown Piper voice '{voice_id}'. Available voices: "
            f"{', '.join(config.PIPER_VOICE_CATALOG.keys())}"
        )

    onnx_path, json_path, card_path = get_voice_paths(voice_id)
    meta = config.PIPER_VOICE_CATALOG[voice_id]

    try:
        if not is_voice_downloaded(voice_id):
            _download_file(meta["onnx_url"], onnx_path, progress_cb)
            _download_file(meta["json_url"], json_path, progress_cb)
        if not card_path.is_file() and meta.get("card_url"):
            try:
                _download_file(meta["card_url"], card_path, None)
            except Exception:
                pass
    except Exception as exc:
        raise VoiceGenerationError(
            f"Could not download Piper Hindi voice '{voice_id}': {exc}. "
            f"Check internet connection or manually download {meta['onnx_url']} and "
            f"{meta['json_url']} into {config.PIPER_MODELS_DIR}."
        ) from exc

    return onnx_path, json_path


def preprocess_hindi_for_tts(text: str) -> str:
    """Clean Hindi narration so Piper speaks numbers, symbols, acronyms, and punctuation smoothly."""
    cleaned = text.strip()
    cleaned = re.sub(r"[*_`#]+", "", cleaned)
    cleaned = cleaned.replace("₹", " रुपये ")
    cleaned = cleaned.replace("$", " डॉलर ")
    cleaned = cleaned.replace("%", " प्रतिशत ")
    cleaned = cleaned.replace("&", " और ")
    cleaned = cleaned.replace("।", ".")
    acronyms = {
        r"\bSEBI\b": "सेबी",
        r"\bRBI\b": "आरबीआई",
        r"\bCEO\b": "सीईओ",
        r"\bIPO\b": "आईपीओ",
        r"\bGDP\b": "जीडीपी",
        r"\bAI\b": "एआई",
        r"\bUSA\b": "अमेरिका",
        r"\bUS\b": "यूएस",
    }
    for pattern, repl in acronyms.items():
        cleaned = re.sub(pattern, repl, cleaned, flags=re.IGNORECASE)
    cleaned = re.sub(r"\s+", " ", cleaned)
    return cleaned.strip()


def _split_sentences(text: str) -> list[str]:
    """Split Hindi paragraph into speakable sentences while preserving display text."""
    parts = [p.strip() for p in re.split(r"(?<=[।\.!\?])\s+", text.strip()) if p.strip()]
    return parts if parts else ([text.strip()] if text.strip() else [])


def _chunk_to_int16(chunk: Any) -> np.ndarray:
    """Extract normalized 16-bit PCM numpy array from a Piper AudioChunk."""
    if hasattr(chunk, "audio_int16_array") and chunk.audio_int16_array is not None:
        return np.asarray(chunk.audio_int16_array, dtype=np.int16)
    arr = np.asarray(chunk.audio_float_array, dtype=np.float32)
    arr = np.clip(arr, -1.0, 1.0)
    return (arr * 32767.0).astype(np.int16)


def synthesize_script_audio(
    script: dict[str, Any],
    output_wav_path: Path | str,
    voice_id: str | None = None,
    speaking_speed: float | None = None,
    db: Database | None = None,
    progress_cb: Callable[[str], None] | None = None,
) -> dict[str, Any]:
    """
    Synthesize Hindi narration scene-by-scene with Piper TTS, returning exact
    per-sentence and per-scene timings (in milliseconds) for tight caption sync.
    """
    database = db or get_db()
    settings = database.get_all_settings()
    chosen_voice = voice_id or settings.get("piper_voice", "hi_IN-rohan-medium")
    speed = float(speaking_speed or settings.get("speaking_speed", "1.0") or "1.0")
    speed = max(0.65, min(1.5, speed))

    try:
        from piper_tts import PiperVoice, SynthesisConfig
    except Exception as exc:
        raise VoiceGenerationError(
            f"piper-tts package is not available in this Python environment: {exc}. "
            "Install it inside .venv with: pip install piper-tts"
        ) from exc

    onnx_path, json_path = ensure_voice_downloaded(chosen_voice, progress_cb=progress_cb)
    meta = get_voice_license_info(chosen_voice)
    base_ls = float(meta.get("default_length_scale", 1.0))
    syn_cfg = SynthesisConfig(
        length_scale=round(base_ls / speed, 3),
        noise_scale=float(meta.get("noise_scale", 0.5)),
        noise_w_scale=float(meta.get("noise_w_scale", 0.333)),
        normalize_audio=True,
        volume=1.0,
        sentence_silence=0.12,
    )

    if progress_cb:
        progress_cb(f"Loading Piper Hindi voice '{chosen_voice}'...")

    voice = PiperVoice.load(str(onnx_path), config_path=str(json_path), use_cuda=False)
    sample_rate = int(getattr(voice.config, "sample_rate", meta.get("sample_rate", 22050)))

    lead_silence = np.zeros(int(sample_rate * 0.16), dtype=np.int16)
    sentence_gap = np.zeros(int(sample_rate * 0.14), dtype=np.int16)
    scene_gap = np.zeros(int(sample_rate * 0.24), dtype=np.int16)
    tail_silence = np.zeros(int(sample_rate * 0.35), dtype=np.int16)

    audio_parts: list[np.ndarray] = [lead_silence]
    current_samples = len(lead_silence)

    scenes = list(script.get("scenes") or [])
    if not scenes:
        scenes = [
            {
                "scene_no": 1,
                "narration": str(script.get("main_narration", "")),
                "visual_suggestion": "business office finance",
                "on_screen_text": str(script.get("video_title", "MoneyStories AI"))[:32],
                "highlight_words": [],
            }
        ]

    scene_timings: list[dict[str, Any]] = []
    sentence_timings: list[dict[str, Any]] = []

    try:
        for idx, sc in enumerate(scenes):
            raw_text = str(sc.get("narration", "")).strip()
            if not raw_text:
                continue
            scene_start_ms = int(round((current_samples / sample_rate) * 1000))
            sentences = _split_sentences(raw_text)
            highlights = list(sc.get("highlight_words") or [])

            for s_idx, sentence in enumerate(sentences):
                tts_input = preprocess_hindi_for_tts(sentence)
                if not tts_input:
                    continue
                seg_start_ms = int(round((current_samples / sample_rate) * 1000))
                chunk_arrays: list[np.ndarray] = []
                for chunk in voice.synthesize(tts_input, syn_config=syn_cfg):
                    arr = _chunk_to_int16(chunk)
                    if arr.size > 0:
                        chunk_arrays.append(arr)

                if not chunk_arrays:
                    continue

                joined = np.concatenate(chunk_arrays)
                audio_parts.append(joined)
                current_samples += len(joined)
                seg_end_ms = int(round((current_samples / sample_rate) * 1000))

                sentence_timings.append(
                    {
                        "scene_no": int(sc.get("scene_no", idx + 1)),
                        "text": sentence,
                        "start_ms": seg_start_ms,
                        "end_ms": seg_end_ms,
                        "highlight_words": highlights,
                    }
                )

                if s_idx < len(sentences) - 1:
                    audio_parts.append(sentence_gap)
                    current_samples += len(sentence_gap)

            scene_end_ms = int(round((current_samples / sample_rate) * 1000))
            if idx < len(scenes) - 1:
                audio_parts.append(scene_gap)
                current_samples += len(scene_gap)
                scene_end_ms = int(round((current_samples / sample_rate) * 1000))

            scene_timings.append(
                {
                    "scene_no": int(sc.get("scene_no", idx + 1)),
                    "start_ms": scene_start_ms,
                    "end_ms": scene_end_ms,
                    "duration_sec": round((scene_end_ms - scene_start_ms) / 1000.0, 3),
                    "visual_suggestion": str(sc.get("visual_suggestion", "business office")),
                    "on_screen_text": str(sc.get("on_screen_text", "")),
                    "mood": str(sc.get("mood", "insight")),
                }
            )
    finally:
        # Release ONNX model promptly to stay lightweight on 8 GB RAM systems
        del voice
        gc.collect()

    audio_parts.append(tail_silence)
    full_audio = np.concatenate(audio_parts)
    if full_audio.size <= len(lead_silence) + len(tail_silence):
        raise VoiceGenerationError("No audio samples were generated from the script narration.")

    # Peak-normalize safely to -1.5 dBFS
    peak = int(np.max(np.abs(full_audio)))
    if peak > 0:
        target_peak = int(32767 * 0.84)
        scale = target_peak / peak
        if scale < 1.5:
            full_audio = np.clip(full_audio.astype(np.float32) * scale, -32768, 32767).astype(np.int16)

    out_path = Path(output_wav_path)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    with wave.open(str(out_path), "wb") as wf:
        wf.setnchannels(1)
        wf.setsampwidth(2)
        wf.setframerate(sample_rate)
        wf.writeframes(full_audio.tobytes())

    total_duration_sec = round(len(full_audio) / sample_rate, 3)
    if scene_timings:
        # Extend final scene end to match full tail duration cleanly
        scene_timings[-1]["end_ms"] = int(round(total_duration_sec * 1000))
        scene_timings[-1]["duration_sec"] = round(
            (scene_timings[-1]["end_ms"] - scene_timings[-1]["start_ms"]) / 1000.0, 3
        )

    database.add_log(
        message=f"Synthesized Hindi audio ({total_duration_sec:.1f}s) using {chosen_voice}",
        level="INFO",
        stage="voice",
        story_id=script.get("story_id"),
        details=f"License: {meta.get('license_name')}",
    )

    return {
        "audio_path": str(out_path),
        "sample_rate": sample_rate,
        "duration_sec": total_duration_sec,
        "voice_model": chosen_voice,
        "speaking_speed": speed,
        "license_info": meta,
        "scene_timings": scene_timings,
        "sentence_timings": sentence_timings,
    }
