"""Video review, editing, regeneration, approval, rejection, and deletion workflows."""

from __future__ import annotations

import logging
import shutil
from pathlib import Path
from typing import Any

import config
from database.db import Database, get_db, utc_now_iso
from engine.scriptwriter import estimate_hindi_duration_sec
from engine.video_editor import produce_short_video

logger = logging.getLogger("moneystories.workflow")


def _move_associated_file(src_str: str, target_dir: Path) -> str:
    if not src_str:
        return ""
    src = Path(src_str)
    if not src.is_file():
        return src_str
    target_dir.mkdir(parents=True, exist_ok=True)
    dest = target_dir / src.name
    if src.resolve() == dest.resolve():
        return str(dest)
    shutil.move(str(src), str(dest))
    return str(dest)


def _unlink_if_exists(path_str: str) -> None:
    if not path_str:
        return
    p = Path(path_str)
    if p.is_file():
        try:
            p.unlink()
        except OSError as exc:
            logger.warning("Could not delete file %s: %s", p, exc)


def approve_video(video_id: int, review_notes: str = "", db: Database | None = None) -> dict[str, Any]:
    """Approve a pending video and move MP4 + thumbnail into output/approved/."""
    database = db or get_db()
    video = database.get_video(video_id)
    if not video:
        raise ValueError(f"Video #{video_id} not found.")

    new_mp4 = _move_associated_file(str(video.get("video_path", "")), config.APPROVED_DIR)
    new_thumb = _move_associated_file(str(video.get("thumbnail_path", "")), config.APPROVED_DIR)

    database.update_video(
        video_id,
        {
            "status": "approved",
            "video_path": new_mp4,
            "thumbnail_path": new_thumb,
            "review_notes": review_notes,
            "approved_at": utc_now_iso(),
        },
    )
    database.add_log(
        message=f"Approved video #{video_id}: {video.get('title')}",
        level="INFO",
        stage="review",
        video_id=video_id,
    )
    return database.get_video(video_id) or {}


def reject_video(
    video_id: int,
    delete_files: bool = False,
    review_notes: str = "",
    db: Database | None = None,
) -> dict[str, Any]:
    """Reject a video and either move it to output/rejected/ or delete its files."""
    database = db or get_db()
    video = database.get_video(video_id)
    if not video:
        raise ValueError(f"Video #{video_id} not found.")

    if delete_files:
        _unlink_if_exists(str(video.get("video_path", "")))
        _unlink_if_exists(str(video.get("thumbnail_path", "")))
        _unlink_if_exists(str(video.get("audio_path", "")))
        _unlink_if_exists(str(video.get("subtitle_path", "")))
        database.update_video(
            video_id,
            {
                "status": "rejected",
                "video_path": "",
                "thumbnail_path": "",
                "review_notes": review_notes or "Rejected and files deleted by reviewer",
            },
        )
    else:
        new_mp4 = _move_associated_file(str(video.get("video_path", "")), config.REJECTED_DIR)
        new_thumb = _move_associated_file(str(video.get("thumbnail_path", "")), config.REJECTED_DIR)
        database.update_video(
            video_id,
            {
                "status": "rejected",
                "video_path": new_mp4,
                "thumbnail_path": new_thumb,
                "review_notes": review_notes,
            },
        )

    database.add_log(
        message=f"Rejected video #{video_id} (delete_files={delete_files}): {video.get('title')}",
        level="INFO",
        stage="review",
        video_id=video_id,
    )
    return database.get_video(video_id) or {}


def delete_video(video_id: int, db: Database | None = None) -> None:
    """Permanently delete a video's rendered files and remove its database record."""
    database = db or get_db()
    video = database.get_video(video_id)
    if not video:
        return
    _unlink_if_exists(str(video.get("video_path", "")))
    _unlink_if_exists(str(video.get("thumbnail_path", "")))
    _unlink_if_exists(str(video.get("audio_path", "")))
    _unlink_if_exists(str(video.get("subtitle_path", "")))
    database.delete_video_record(video_id)
    database.add_log(
        message=f"Deleted video #{video_id}: {video.get('title')}",
        level="INFO",
        stage="review",
    )


def mark_manually_published(
    video_id: int, youtube_url: str = "", db: Database | None = None
) -> dict[str, Any]:
    """Mark an approved video as published after manual upload via YouTube Studio."""
    database = db or get_db()
    video = database.get_video(video_id)
    if not video:
        raise ValueError(f"Video #{video_id} not found.")
    new_mp4 = _move_associated_file(str(video.get("video_path", "")), config.PUBLISHED_DIR)
    new_thumb = _move_associated_file(str(video.get("thumbnail_path", "")), config.PUBLISHED_DIR)
    database.update_video(
        video_id,
        {
            "status": "published",
            "video_path": new_mp4,
            "thumbnail_path": new_thumb,
            "youtube_url": youtube_url.strip(),
            "upload_status": "manual_studio",
            "published_at": utc_now_iso(),
        },
    )
    database.add_log(
        message=f"Marked video #{video_id} as manually published via YouTube Studio.",
        level="INFO",
        stage="youtube",
        video_id=video_id,
    )
    return database.get_video(video_id) or {}


def save_script_edits_from_review(
    video_id: int,
    new_title: str,
    new_description: str,
    new_narration: str,
    edited_scenes: list[dict[str, Any]] | None = None,
    db: Database | None = None,
) -> dict[str, Any]:
    """Persist title, description, and script edits made during review."""
    database = db or get_db()
    video = database.get_video(video_id)
    if not video:
        raise ValueError(f"Video #{video_id} not found.")

    script = database.get_script(int(video["script_id"]))
    if not script:
        raise ValueError(f"Script #{video['script_id']} not found.")

    speed = float(database.get_setting("speaking_speed", "1.0") or "1.0")
    scenes = edited_scenes if edited_scenes else list(script.get("scenes") or [])

    # If main narration changed directly without scene-by-scene edits, redistribute or keep 1 clean scene
    if edited_scenes is None and new_narration.strip() != str(script.get("main_narration", "")).strip():
        lines = [ln.strip() for ln in new_narration.split("\n") if ln.strip()]
        if len(lines) == len(scenes):
            for idx, sc in enumerate(scenes):
                sc["narration"] = lines[idx]
                sc["duration_sec"] = max(4.0, estimate_hindi_duration_sec(lines[idx], speed))
        else:
            # Split cleanly into balanced sentences across existing scenes
            words = new_narration.strip().split()
            n_sc = max(1, len(scenes))
            chunk_size = max(1, (len(words) + n_sc - 1) // n_sc)
            rebuilt: list[dict[str, Any]] = []
            for i in range(n_sc):
                part = " ".join(words[i * chunk_size : (i + 1) * chunk_size]).strip()
                if not part:
                    continue
                base = dict(scenes[i]) if i < len(scenes) else {"scene_no": i + 1, "visual_suggestion": "business finance"}
                base["scene_no"] = len(rebuilt) + 1
                base["narration"] = part
                base["duration_sec"] = max(4.0, estimate_hindi_duration_sec(part, speed))
                rebuilt.append(base)
            scenes = rebuilt

    joined_narration = " ".join(str(s.get("narration", "")).strip() for s in scenes if s.get("narration")).strip()
    if not joined_narration:
        joined_narration = new_narration.strip()

    database.update_script(
        int(script["id"]),
        {
            "video_title": new_title.strip(),
            "description": new_description.strip(),
            "main_narration": joined_narration,
            "scenes": scenes,
            "estimated_duration_sec": estimate_hindi_duration_sec(joined_narration, speed),
        },
    )
    database.update_video(
        video_id,
        {
            "title": new_title.strip(),
            "description": new_description.strip(),
        },
    )
    database.add_log(
        message=f"Saved review edits for video #{video_id}",
        level="INFO",
        stage="review",
        video_id=video_id,
    )
    return database.get_video(video_id) or {}


def regenerate_video(
    video_id: int,
    regenerate_audio: bool = True,
    db: Database | None = None,
) -> dict[str, Any]:
    """Re-synthesize Piper narration (if requested) and re-render the 9:16 MP4."""
    database = db or get_db()
    video = database.get_video(video_id)
    if not video:
        raise ValueError(f"Video #{video_id} not found.")
    script = database.get_script(int(video["script_id"]))
    if not script:
        raise ValueError(f"Script #{video['script_id']} not found.")
    story = database.get_story(int(video["story_id"])) or {}

    # Remove old MP4 before rendering fresh copy in pending/
    if regenerate_audio:
        _unlink_if_exists(str(video.get("audio_path", "")))
    _unlink_if_exists(str(video.get("video_path", "")))
    _unlink_if_exists(str(video.get("thumbnail_path", "")))

    updated = produce_short_video(
        script=script,
        story=story,
        db=database,
        existing_video_id=video_id,
        reuse_audio_data=None,  # Re-synthesizes fresh scene timings cleanly
    )
    database.add_log(
        message=f"Regenerated video #{video_id} (audio_regenerated={regenerate_audio})",
        level="INFO",
        stage="review",
        video_id=video_id,
    )
    return updated
