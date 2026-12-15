"""Daily 3-Short automation pipeline & Windows Task Scheduler integration."""

from __future__ import annotations

import argparse
import logging
import subprocess
import sys
from datetime import date
from pathlib import Path
from typing import Any, Callable

import config
from database.db import Database, get_db
from engine.llm import OllamaClient
from engine.research import discover_story
from engine.scriptwriter import generate_hindi_script
from engine.video_editor import produce_short_video

logger = logging.getLogger("moneystories.scheduler")

TASK_NAME = "MoneyStoriesAI_DailyBatch"


def run_daily_pipeline(
    target_count: int | None = None,
    db: Database | None = None,
    progress_cb: Callable[[str], None] | None = None,
) -> dict[str, Any]:
    """
    Execute the automated daily pipeline (default: 3 Shorts):
    1. Research distinct business/money stories across rotating categories
    2. Generate 3 original Hindi scripts via Ollama, then unload LLM from RAM
    3. Synthesize Hindi voiceover, generate synced captions, render 1080x1920 MP4s
    4. Save videos into output/pending/ for manual review (NEVER auto-publishes)
    """
    database = db or get_db()
    settings = database.get_all_settings()
    count = int(target_count or settings.get("daily_target", "3") or "3")
    count = max(1, min(10, count))
    today_str = date.today().isoformat()

    database.upsert_schedule(
        schedule_date=today_str,
        target_count=count,
        status="running",
        notes="Daily pipeline started",
    )
    database.add_log(
        message=f"Starting daily automation batch (target={count} Shorts)",
        level="INFO",
        stage="scheduler",
    )

    llm = OllamaClient(
        base_url=settings.get("ollama_base_url"),
        model=settings.get("ollama_model"),
    )

    # Phase A: Research + Scriptwriting (keeps Ollama warm for batch, then unloads for FFmpeg)
    prepared_pairs: list[tuple[dict[str, Any], dict[str, Any]]] = []
    errors: list[str] = []

    for idx in range(count):
        step_label = f"Short {idx + 1}/{count}"
        try:
            if progress_cb:
                progress_cb(f"[{step_label}] Discovering verified business/money story...")
            category = database.get_next_category()
            story = discover_story(
                category=category,
                db=database,
                ollama_client=llm,
                unload_after=False,
            )

            if progress_cb:
                progress_cb(f"[{step_label}] Writing Hindi script for '{story['title']}'...")
            script = generate_hindi_script(
                story=story,
                db=database,
                ollama_client=llm,
                unload_after=(idx == count - 1),
            )
            prepared_pairs.append((story, script))
        except Exception as exc:
            err_msg = f"[{step_label}] Research/Script failed: {exc}"
            logger.error(err_msg)
            errors.append(err_msg)
            database.add_log(message=err_msg, level="ERROR", stage="scheduler")

    # Explicitly release Ollama memory before Piper + FFmpeg rendering (8 GB RAM optimization)
    llm.unload_model()

    # Phase B: Voice + Visuals + Subtitles + FFmpeg Render
    produced_videos: list[dict[str, Any]] = []
    for idx, (story, script) in enumerate(prepared_pairs):
        step_label = f"Video {idx + 1}/{len(prepared_pairs)}"
        try:
            if progress_cb:
                progress_cb(f"[{step_label}] Producing vertical video '{script['video_title']}'...")
            vid = produce_short_video(
                script=script,
                story=story,
                db=database,
                progress_cb=progress_cb,
            )
            produced_videos.append(vid)
        except Exception as exc:
            err_msg = f"[{step_label}] Production failed: {exc}"
            logger.error(err_msg)
            errors.append(err_msg)
            database.add_log(
                message=err_msg,
                level="ERROR",
                stage="scheduler",
                story_id=story.get("id"),
            )

    completed = len(produced_videos)
    if completed == count:
        final_status = "completed"
    elif completed > 0:
        final_status = "partial"
    else:
        final_status = "failed"

    database.upsert_schedule(
        schedule_date=today_str,
        target_count=count,
        completed_count=completed,
        status=final_status,
        notification_seen=0 if completed > 0 else 1,
        notes="; ".join(errors[:3]) if errors else f"{completed} Shorts ready for review",
    )
    database.add_log(
        message=f"Daily batch finished ({final_status}): {completed}/{count} Shorts saved to pending review.",
        level="INFO" if completed > 0 else "ERROR",
        stage="scheduler",
    )

    return {
        "date": today_str,
        "target": count,
        "completed": completed,
        "status": final_status,
        "videos": produced_videos,
        "errors": errors,
    }


def get_daily_runner_script_path() -> Path:
    return config.BASE_DIR / "run_daily.bat"


def write_daily_runner_bat() -> Path:
    """Create run_daily.bat for Windows Task Scheduler invocation."""
    bat_path = get_daily_runner_script_path()
    venv_python = config.BASE_DIR / ".venv" / "Scripts" / "python.exe"
    content = (
        "@echo off\r\n"
        f'cd /d "{config.BASE_DIR}"\r\n'
        f'"{venv_python}" -m engine.scheduler --run-daily\r\n'
    )
    bat_path.write_text(content, encoding="utf-8")
    return bat_path


def register_windows_task(time_hhmm: str = "08:00") -> tuple[bool, str]:
    """Register a daily Windows Task Scheduler job using schtasks.exe."""
    bat_path = write_daily_runner_bat()
    cmd = [
        "schtasks",
        "/Create",
        "/TN",
        TASK_NAME,
        "/TR",
        f'"{bat_path}"',
        "/SC",
        "DAILY",
        "/ST",
        time_hhmm,
        "/F",
    ]
    creation_flags = getattr(subprocess, "CREATE_NO_WINDOW", 0)
    proc = subprocess.run(cmd, capture_output=True, text=True, creationflags=creation_flags)
    if proc.returncode == 0:
        return True, f"Windows Task '{TASK_NAME}' scheduled daily at {time_hhmm}."
    return False, (proc.stderr or proc.stdout or "schtasks failed").strip()


def check_windows_task_status() -> tuple[bool, str]:
    """Check whether the MoneyStoriesAI_DailyBatch scheduled task exists."""
    creation_flags = getattr(subprocess, "CREATE_NO_WINDOW", 0)
    proc = subprocess.run(
        ["schtasks", "/Query", "/TN", TASK_NAME, "/FO", "LIST"],
        capture_output=True,
        text=True,
        creationflags=creation_flags,
    )
    if proc.returncode == 0:
        return True, proc.stdout.strip()
    return False, "Not scheduled yet."


def main() -> int:
    config.setup_logging()
    parser = argparse.ArgumentParser(description="MoneyStories AI Daily Scheduler")
    parser.add_argument("--run-daily", action="store_true", help="Run daily batch generation")
    parser.add_argument("--count", type=int, default=None, help="Override daily Short count")
    args = parser.parse_args()

    if args.run_daily:
        res = run_daily_pipeline(target_count=args.count, progress_cb=print)
        print(f"Batch status: {res['status']} | {res['completed']}/{res['target']} created.")
        return 0 if res["completed"] > 0 else 1

    parser.print_help()
    return 0


if __name__ == "__main__":
    sys.exit(main())
