"""SQLite persistence layer for MoneyStories AI."""

from __future__ import annotations

import hashlib
import json
import re
import sqlite3
from contextlib import contextmanager
from datetime import date, datetime
from pathlib import Path
from typing import Any, Iterator

import config


def utc_now_iso() -> str:
    """Return local ISO timestamp truncated to seconds."""
    return datetime.now().strftime("%Y-%m-%d %H:%M:%S")


def compute_fingerprint(title: str, topic: str = "") -> str:
    """Compute a deterministic hash to prevent duplicate story generation."""
    norm = re.sub(r"[^a-z0-9\u0900-\u097f]+", " ", f"{title} {topic}".lower()).strip()
    return hashlib.sha256(norm.encode("utf-8")).hexdigest()[:24]


def _json_loads(raw: str | None, default: Any) -> Any:
    if not raw:
        return default
    try:
        return json.loads(raw)
    except json.JSONDecodeError:
        return default


class Database:
    """Thread-safe SQLite repository with WAL mode and structured helpers."""

    def __init__(self, db_path: Path | str | None = None) -> None:
        self.db_path = Path(db_path or config.DB_PATH)
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        self.initialize()

    @contextmanager
    def connect(self) -> Iterator[sqlite3.Connection]:
        conn = sqlite3.connect(str(self.db_path), timeout=30.0)
        conn.row_factory = sqlite3.Row
        try:
            conn.execute("PRAGMA journal_mode=WAL;")
            conn.execute("PRAGMA foreign_keys=ON;")
            conn.execute("PRAGMA busy_timeout=5000;")
            yield conn
            conn.commit()
        except Exception:
            conn.rollback()
            raise
        finally:
            conn.close()

    def initialize(self) -> None:
        """Create tables, indexes, and seed default settings."""
        with self.connect() as conn:
            conn.executescript(
                """
                CREATE TABLE IF NOT EXISTS stories (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    title TEXT NOT NULL,
                    topic TEXT NOT NULL,
                    summary TEXT DEFAULT '',
                    main_facts TEXT DEFAULT '[]',
                    source_urls TEXT DEFAULT '[]',
                    relevant_dates TEXT DEFAULT '[]',
                    important_figures TEXT DEFAULT '[]',
                    supporting_info TEXT DEFAULT '',
                    unverified_claims TEXT DEFAULT '[]',
                    fingerprint TEXT NOT NULL UNIQUE,
                    research_json_path TEXT DEFAULT '',
                    status TEXT DEFAULT 'researched',
                    created_at TEXT NOT NULL
                );

                CREATE TABLE IF NOT EXISTS scripts (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    story_id INTEGER NOT NULL,
                    video_title TEXT NOT NULL,
                    description TEXT DEFAULT '',
                    hashtags TEXT DEFAULT '[]',
                    opening_hook TEXT DEFAULT '',
                    main_narration TEXT NOT NULL,
                    scenes_json TEXT DEFAULT '[]',
                    visual_suggestions TEXT DEFAULT '[]',
                    on_screen_text TEXT DEFAULT '[]',
                    final_takeaway TEXT DEFAULT '',
                    source_references TEXT DEFAULT '[]',
                    estimated_duration_sec REAL DEFAULT 45.0,
                    language TEXT DEFAULT 'hi',
                    model_used TEXT DEFAULT '',
                    script_json_path TEXT DEFAULT '',
                    created_at TEXT NOT NULL,
                    updated_at TEXT NOT NULL,
                    FOREIGN KEY(story_id) REFERENCES stories(id) ON DELETE CASCADE
                );

                CREATE TABLE IF NOT EXISTS videos (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    story_id INTEGER NOT NULL,
                    script_id INTEGER NOT NULL,
                    title TEXT NOT NULL,
                    description TEXT DEFAULT '',
                    hashtags TEXT DEFAULT '[]',
                    status TEXT NOT NULL DEFAULT 'pending',
                    audio_path TEXT DEFAULT '',
                    video_path TEXT DEFAULT '',
                    subtitle_path TEXT DEFAULT '',
                    thumbnail_path TEXT DEFAULT '',
                    duration_sec REAL DEFAULT 0.0,
                    width INTEGER DEFAULT 1080,
                    height INTEGER DEFAULT 1920,
                    fps INTEGER DEFAULT 30,
                    voice_model TEXT DEFAULT '',
                    voice_speed REAL DEFAULT 1.0,
                    bgm_track TEXT DEFAULT '',
                    asset_attributions TEXT DEFAULT '[]',
                    review_notes TEXT DEFAULT '',
                    scheduled_for TEXT DEFAULT '',
                    youtube_video_id TEXT DEFAULT '',
                    youtube_url TEXT DEFAULT '',
                    youtube_privacy TEXT DEFAULT 'private',
                    upload_status TEXT DEFAULT 'not_uploaded',
                    created_at TEXT NOT NULL,
                    updated_at TEXT NOT NULL,
                    approved_at TEXT DEFAULT '',
                    published_at TEXT DEFAULT '',
                    FOREIGN KEY(story_id) REFERENCES stories(id) ON DELETE CASCADE,
                    FOREIGN KEY(script_id) REFERENCES scripts(id) ON DELETE CASCADE
                );

                CREATE TABLE IF NOT EXISTS production_logs (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    level TEXT NOT NULL DEFAULT 'INFO',
                    stage TEXT NOT NULL DEFAULT 'system',
                    video_id INTEGER,
                    story_id INTEGER,
                    message TEXT NOT NULL,
                    details TEXT DEFAULT '',
                    created_at TEXT NOT NULL
                );

                CREATE TABLE IF NOT EXISTS schedules (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    schedule_date TEXT NOT NULL UNIQUE,
                    target_count INTEGER NOT NULL DEFAULT 3,
                    completed_count INTEGER NOT NULL DEFAULT 0,
                    status TEXT NOT NULL DEFAULT 'pending',
                    notification_seen INTEGER NOT NULL DEFAULT 0,
                    notes TEXT DEFAULT '',
                    created_at TEXT NOT NULL,
                    updated_at TEXT NOT NULL
                );

                CREATE TABLE IF NOT EXISTS settings (
                    key TEXT PRIMARY KEY,
                    value TEXT NOT NULL,
                    updated_at TEXT NOT NULL
                );

                CREATE INDEX IF NOT EXISTS idx_stories_topic ON stories(topic);
                CREATE INDEX IF NOT EXISTS idx_videos_status ON videos(status);
                CREATE INDEX IF NOT EXISTS idx_logs_created ON production_logs(created_at DESC);
                """
            )
            now = utc_now_iso()
            for key, value in config.DEFAULT_SETTINGS.items():
                conn.execute(
                    "INSERT OR IGNORE INTO settings (key, value, updated_at) VALUES (?, ?, ?)",
                    (key, str(value), now),
                )

    # ------------------------------------------------------------------
    # Settings
    # ------------------------------------------------------------------
    def get_setting(self, key: str, default: str = "") -> str:
        with self.connect() as conn:
            row = conn.execute("SELECT value FROM settings WHERE key = ?", (key,)).fetchone()
            if row is not None:
                return str(row["value"])
        return str(config.DEFAULT_SETTINGS.get(key, default))

    def get_all_settings(self) -> dict[str, str]:
        result = dict(config.DEFAULT_SETTINGS)
        with self.connect() as conn:
            rows = conn.execute("SELECT key, value FROM settings").fetchall()
            for row in rows:
                result[str(row["key"])] = str(row["value"])
        return result

    def set_setting(self, key: str, value: Any) -> None:
        now = utc_now_iso()
        with self.connect() as conn:
            conn.execute(
                """
                INSERT INTO settings (key, value, updated_at)
                VALUES (?, ?, ?)
                ON CONFLICT(key) DO UPDATE SET value=excluded.value, updated_at=excluded.updated_at
                """,
                (key, str(value), now),
            )

    def set_many_settings(self, updates: dict[str, Any]) -> None:
        now = utc_now_iso()
        with self.connect() as conn:
            for key, value in updates.items():
                conn.execute(
                    """
                    INSERT INTO settings (key, value, updated_at)
                    VALUES (?, ?, ?)
                    ON CONFLICT(key) DO UPDATE SET value=excluded.value, updated_at=excluded.updated_at
                    """,
                    (key, str(value), now),
                )

    # ------------------------------------------------------------------
    # Stories (Research)
    # ------------------------------------------------------------------
    def story_exists(self, title: str, topic: str = "") -> bool:
        fp = compute_fingerprint(title, topic)
        with self.connect() as conn:
            row = conn.execute("SELECT id FROM stories WHERE fingerprint = ?", (fp,)).fetchone()
            if row:
                return True
            # Also check exact normalized title match across categories
            clean = title.strip().lower()
            rows = conn.execute("SELECT title FROM stories").fetchall()
            return any(str(r["title"]).strip().lower() == clean for r in rows)

    def create_story(self, data: dict[str, Any]) -> int:
        now = utc_now_iso()
        title = str(data.get("title", "")).strip()
        topic = str(data.get("topic", "")).strip()
        fp = data.get("fingerprint") or compute_fingerprint(title, topic)
        with self.connect() as conn:
            existing = conn.execute(
                "SELECT id FROM stories WHERE fingerprint = ?", (fp,)
            ).fetchone()
            if existing:
                return int(existing["id"])
            cur = conn.execute(
                """
                INSERT INTO stories (
                    title, topic, summary, main_facts, source_urls, relevant_dates,
                    important_figures, supporting_info, unverified_claims, fingerprint,
                    research_json_path, status, created_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    title,
                    topic,
                    str(data.get("summary", "")),
                    json.dumps(data.get("main_facts", []), ensure_ascii=False),
                    json.dumps(data.get("source_urls", []), ensure_ascii=False),
                    json.dumps(data.get("relevant_dates", []), ensure_ascii=False),
                    json.dumps(data.get("important_figures", []), ensure_ascii=False),
                    str(data.get("supporting_info", "")),
                    json.dumps(data.get("unverified_claims", []), ensure_ascii=False),
                    fp,
                    str(data.get("research_json_path", "")),
                    str(data.get("status", "researched")),
                    now,
                ),
            )
            return int(cur.lastrowid)

    def _hydrate_story(self, row: sqlite3.Row | None) -> dict[str, Any] | None:
        if row is None:
            return None
        d = dict(row)
        d["main_facts"] = _json_loads(d.get("main_facts"), [])
        d["source_urls"] = _json_loads(d.get("source_urls"), [])
        d["relevant_dates"] = _json_loads(d.get("relevant_dates"), [])
        d["important_figures"] = _json_loads(d.get("important_figures"), [])
        d["unverified_claims"] = _json_loads(d.get("unverified_claims"), [])
        return d

    def get_story(self, story_id: int) -> dict[str, Any] | None:
        with self.connect() as conn:
            row = conn.execute("SELECT * FROM stories WHERE id = ?", (story_id,)).fetchone()
            return self._hydrate_story(row)

    def list_stories(
        self, topic: str | None = None, status: str | None = None, limit: int = 100
    ) -> list[dict[str, Any]]:
        query = "SELECT * FROM stories WHERE 1=1"
        params: list[Any] = []
        if topic and topic != "All":
            query += " AND topic = ?"
            params.append(topic)
        if status and status != "All":
            query += " AND status = ?"
            params.append(status)
        query += " ORDER BY id DESC LIMIT ?"
        params.append(limit)
        with self.connect() as conn:
            rows = conn.execute(query, params).fetchall()
            return [self._hydrate_story(r) for r in rows if r is not None]  # type: ignore[misc]

    def update_story_status(self, story_id: int, status: str) -> None:
        with self.connect() as conn:
            conn.execute("UPDATE stories SET status = ? WHERE id = ?", (status, story_id))

    def list_recent_story_titles(self, limit: int = 50) -> list[str]:
        with self.connect() as conn:
            rows = conn.execute(
                "SELECT title FROM stories ORDER BY id DESC LIMIT ?", (limit,)
            ).fetchall()
            return [str(r["title"]) for r in rows]

    def get_next_category(self) -> str:
        """Rotate across the 8 business & money story categories evenly."""
        with self.connect() as conn:
            rows = conn.execute(
                "SELECT topic FROM stories ORDER BY id DESC LIMIT 16"
            ).fetchall()
            recent_topics = [str(r["topic"]) for r in rows]
        if not recent_topics:
            return config.STORY_CATEGORIES[0]
        counts = {cat: recent_topics.count(cat) for cat in config.STORY_CATEGORIES}
        last_topic = recent_topics[0]
        candidates = sorted(
            config.STORY_CATEGORIES,
            key=lambda c: (counts[c], 1 if c == last_topic else 0, config.STORY_CATEGORIES.index(c)),
        )
        return candidates[0]

    # ------------------------------------------------------------------
    # Scripts
    # ------------------------------------------------------------------
    def create_script(self, data: dict[str, Any]) -> int:
        now = utc_now_iso()
        with self.connect() as conn:
            cur = conn.execute(
                """
                INSERT INTO scripts (
                    story_id, video_title, description, hashtags, opening_hook,
                    main_narration, scenes_json, visual_suggestions, on_screen_text,
                    final_takeaway, source_references, estimated_duration_sec,
                    language, model_used, script_json_path, created_at, updated_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    int(data["story_id"]),
                    str(data.get("video_title", "")),
                    str(data.get("description", "")),
                    json.dumps(data.get("hashtags", []), ensure_ascii=False),
                    str(data.get("opening_hook", "")),
                    str(data.get("main_narration", "")),
                    json.dumps(data.get("scenes", []), ensure_ascii=False),
                    json.dumps(data.get("visual_suggestions", []), ensure_ascii=False),
                    json.dumps(data.get("on_screen_text", []), ensure_ascii=False),
                    str(data.get("final_takeaway", "")),
                    json.dumps(data.get("source_references", []), ensure_ascii=False),
                    float(data.get("estimated_duration_sec", 45.0)),
                    str(data.get("language", "hi")),
                    str(data.get("model_used", "")),
                    str(data.get("script_json_path", "")),
                    now,
                    now,
                ),
            )
            conn.execute(
                "UPDATE stories SET status = 'scripted' WHERE id = ? AND status = 'researched'",
                (int(data["story_id"]),),
            )
            return int(cur.lastrowid)

    def _hydrate_script(self, row: sqlite3.Row | None) -> dict[str, Any] | None:
        if row is None:
            return None
        d = dict(row)
        d["hashtags"] = _json_loads(d.get("hashtags"), [])
        d["scenes"] = _json_loads(d.get("scenes_json"), [])
        d["visual_suggestions"] = _json_loads(d.get("visual_suggestions"), [])
        d["on_screen_text"] = _json_loads(d.get("on_screen_text"), [])
        d["source_references"] = _json_loads(d.get("source_references"), [])
        return d

    def get_script(self, script_id: int) -> dict[str, Any] | None:
        with self.connect() as conn:
            row = conn.execute("SELECT * FROM scripts WHERE id = ?", (script_id,)).fetchone()
            return self._hydrate_script(row)

    def list_scripts(self, limit: int = 100) -> list[dict[str, Any]]:
        with self.connect() as conn:
            rows = conn.execute(
                """
                SELECT sc.*, st.topic AS story_topic, st.title AS story_title
                FROM scripts sc
                JOIN stories st ON sc.story_id = st.id
                ORDER BY sc.id DESC LIMIT ?
                """,
                (limit,),
            ).fetchall()
            return [self._hydrate_script(r) for r in rows if r is not None]  # type: ignore[misc]

    def list_recent_hooks_and_endings(self, limit: int = 10) -> tuple[list[str], list[str]]:
        with self.connect() as conn:
            rows = conn.execute(
                "SELECT opening_hook, final_takeaway FROM scripts ORDER BY id DESC LIMIT ?",
                (limit,),
            ).fetchall()
            hooks = [str(r["opening_hook"]) for r in rows if r["opening_hook"]]
            endings = [str(r["final_takeaway"]) for r in rows if r["final_takeaway"]]
            return hooks, endings

    def update_script(self, script_id: int, updates: dict[str, Any]) -> None:
        allowed = {
            "video_title",
            "description",
            "hashtags",
            "opening_hook",
            "main_narration",
            "scenes_json",
            "visual_suggestions",
            "on_screen_text",
            "final_takeaway",
            "estimated_duration_sec",
        }
        fields: list[str] = []
        values: list[Any] = []
        for k, v in updates.items():
            target_key = "scenes_json" if k == "scenes" else k
            if target_key not in allowed:
                continue
            fields.append(f"{target_key} = ?")
            if target_key in {"hashtags", "scenes_json", "visual_suggestions", "on_screen_text"}:
                values.append(json.dumps(v, ensure_ascii=False))
            else:
                values.append(v)
        if not fields:
            return
        fields.append("updated_at = ?")
        values.append(utc_now_iso())
        values.append(script_id)
        with self.connect() as conn:
            conn.execute(f"UPDATE scripts SET {', '.join(fields)} WHERE id = ?", values)

    # ------------------------------------------------------------------
    # Videos
    # ------------------------------------------------------------------
    def create_video(self, data: dict[str, Any]) -> int:
        now = utc_now_iso()
        with self.connect() as conn:
            cur = conn.execute(
                """
                INSERT INTO videos (
                    story_id, script_id, title, description, hashtags, status,
                    audio_path, video_path, subtitle_path, thumbnail_path,
                    duration_sec, width, height, fps, voice_model, voice_speed,
                    bgm_track, asset_attributions, review_notes, scheduled_for,
                    youtube_privacy, upload_status, created_at, updated_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    int(data["story_id"]),
                    int(data["script_id"]),
                    str(data.get("title", "")),
                    str(data.get("description", "")),
                    json.dumps(data.get("hashtags", []), ensure_ascii=False),
                    str(data.get("status", "pending")),
                    str(data.get("audio_path", "")),
                    str(data.get("video_path", "")),
                    str(data.get("subtitle_path", "")),
                    str(data.get("thumbnail_path", "")),
                    float(data.get("duration_sec", 0.0)),
                    int(data.get("width", config.VIDEO_WIDTH)),
                    int(data.get("height", config.VIDEO_HEIGHT)),
                    int(data.get("fps", config.VIDEO_FPS)),
                    str(data.get("voice_model", "")),
                    float(data.get("voice_speed", 1.0)),
                    str(data.get("bgm_track", "")),
                    json.dumps(data.get("asset_attributions", []), ensure_ascii=False),
                    str(data.get("review_notes", "")),
                    str(data.get("scheduled_for", "")),
                    str(data.get("youtube_privacy", "private")),
                    str(data.get("upload_status", "not_uploaded")),
                    now,
                    now,
                ),
            )
            conn.execute(
                "UPDATE stories SET status = 'produced' WHERE id = ?",
                (int(data["story_id"]),),
            )
            return int(cur.lastrowid)

    def _hydrate_video(self, row: sqlite3.Row | None) -> dict[str, Any] | None:
        if row is None:
            return None
        d = dict(row)
        d["hashtags"] = _json_loads(d.get("hashtags"), [])
        d["asset_attributions"] = _json_loads(d.get("asset_attributions"), [])
        return d

    def get_video(self, video_id: int) -> dict[str, Any] | None:
        with self.connect() as conn:
            row = conn.execute(
                """
                SELECT v.*, st.topic AS story_topic, st.source_urls AS story_source_urls,
                       st.unverified_claims AS story_unverified_claims,
                       sc.main_narration AS script_narration, sc.opening_hook AS script_hook,
                       sc.final_takeaway AS script_takeaway, sc.scenes_json AS script_scenes_json
                FROM videos v
                LEFT JOIN stories st ON v.story_id = st.id
                LEFT JOIN scripts sc ON v.script_id = sc.id
                WHERE v.id = ?
                """,
                (video_id,),
            ).fetchone()
            if row is None:
                return None
            d = self._hydrate_video(row)
            if d:
                d["story_source_urls"] = _json_loads(d.get("story_source_urls"), [])
                d["story_unverified_claims"] = _json_loads(d.get("story_unverified_claims"), [])
                d["script_scenes"] = _json_loads(d.get("script_scenes_json"), [])
            return d

    def list_videos(
        self, status: str | None = None, include_deleted: bool = False, limit: int = 100
    ) -> list[dict[str, Any]]:
        query = """
            SELECT v.*, st.topic AS story_topic, st.source_urls AS story_source_urls,
                   st.unverified_claims AS story_unverified_claims,
                   sc.main_narration AS script_narration, sc.opening_hook AS script_hook,
                   sc.final_takeaway AS script_takeaway, sc.scenes_json AS script_scenes_json
            FROM videos v
            LEFT JOIN stories st ON v.story_id = st.id
            LEFT JOIN scripts sc ON v.script_id = sc.id
            WHERE 1=1
        """
        params: list[Any] = []
        if status and status != "All":
            query += " AND v.status = ?"
            params.append(status)
        elif not include_deleted:
            query += " AND v.status != 'deleted'"
        query += " ORDER BY v.id DESC LIMIT ?"
        params.append(limit)
        with self.connect() as conn:
            rows = conn.execute(query, params).fetchall()
        results: list[dict[str, Any]] = []
        for row in rows:
            d = self._hydrate_video(row)
            if d:
                d["story_source_urls"] = _json_loads(d.get("story_source_urls"), [])
                d["story_unverified_claims"] = _json_loads(d.get("story_unverified_claims"), [])
                d["script_scenes"] = _json_loads(d.get("script_scenes_json"), [])
                results.append(d)
        return results

    def update_video(self, video_id: int, updates: dict[str, Any]) -> None:
        allowed = {
            "title",
            "description",
            "hashtags",
            "status",
            "audio_path",
            "video_path",
            "subtitle_path",
            "thumbnail_path",
            "duration_sec",
            "voice_model",
            "voice_speed",
            "bgm_track",
            "asset_attributions",
            "review_notes",
            "scheduled_for",
            "youtube_video_id",
            "youtube_url",
            "youtube_privacy",
            "upload_status",
            "approved_at",
            "published_at",
        }
        fields: list[str] = []
        values: list[Any] = []
        for k, v in updates.items():
            if k not in allowed:
                continue
            fields.append(f"{k} = ?")
            if k in {"hashtags", "asset_attributions"}:
                values.append(json.dumps(v, ensure_ascii=False))
            else:
                values.append(v)
        if not fields:
            return
        fields.append("updated_at = ?")
        values.append(utc_now_iso())
        values.append(video_id)
        with self.connect() as conn:
            conn.execute(f"UPDATE videos SET {', '.join(fields)} WHERE id = ?", values)

    def delete_video_record(self, video_id: int) -> None:
        with self.connect() as conn:
            conn.execute("DELETE FROM videos WHERE id = ?", (video_id,))

    # ------------------------------------------------------------------
    # Logs & Schedules & Metrics
    # ------------------------------------------------------------------
    def add_log(
        self,
        message: str,
        level: str = "INFO",
        stage: str = "system",
        video_id: int | None = None,
        story_id: int | None = None,
        details: str = "",
    ) -> int:
        now = utc_now_iso()
        with self.connect() as conn:
            cur = conn.execute(
                """
                INSERT INTO production_logs (level, stage, video_id, story_id, message, details, created_at)
                VALUES (?, ?, ?, ?, ?, ?, ?)
                """,
                (level.upper(), stage, video_id, story_id, message, details, now),
            )
            return int(cur.lastrowid)

    def list_logs(
        self, level: str | None = None, stage: str | None = None, limit: int = 200
    ) -> list[dict[str, Any]]:
        query = "SELECT * FROM production_logs WHERE 1=1"
        params: list[Any] = []
        if level and level != "All":
            query += " AND level = ?"
            params.append(level.upper())
        if stage and stage != "All":
            query += " AND stage = ?"
            params.append(stage)
        query += " ORDER BY id DESC LIMIT ?"
        params.append(limit)
        with self.connect() as conn:
            rows = conn.execute(query, params).fetchall()
            return [dict(r) for r in rows]

    def clear_logs(self) -> None:
        with self.connect() as conn:
            conn.execute("DELETE FROM production_logs")

    def upsert_schedule(
        self,
        schedule_date: str | None = None,
        target_count: int = 3,
        completed_count: int | None = None,
        status: str | None = None,
        notification_seen: int | None = None,
        notes: str | None = None,
    ) -> dict[str, Any]:
        day = schedule_date or date.today().isoformat()
        now = utc_now_iso()
        with self.connect() as conn:
            existing = conn.execute(
                "SELECT * FROM schedules WHERE schedule_date = ?", (day,)
            ).fetchone()
            if existing is None:
                conn.execute(
                    """
                    INSERT INTO schedules (
                        schedule_date, target_count, completed_count, status,
                        notification_seen, notes, created_at, updated_at
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                    """,
                    (
                        day,
                        target_count,
                        completed_count if completed_count is not None else 0,
                        status or "pending",
                        notification_seen if notification_seen is not None else 0,
                        notes or "",
                        now,
                        now,
                    ),
                )
            else:
                conn.execute(
                    """
                    UPDATE schedules
                    SET target_count = ?,
                        completed_count = COALESCE(?, completed_count),
                        status = COALESCE(?, status),
                        notification_seen = COALESCE(?, notification_seen),
                        notes = COALESCE(?, notes),
                        updated_at = ?
                    WHERE schedule_date = ?
                    """,
                    (
                        target_count,
                        completed_count,
                        status,
                        notification_seen,
                        notes,
                        now,
                        day,
                    ),
                )
            row = conn.execute(
                "SELECT * FROM schedules WHERE schedule_date = ?", (day,)
            ).fetchone()
            return dict(row)  # type: ignore[arg-type]

    def list_schedules(self, limit: int = 30) -> list[dict[str, Any]]:
        with self.connect() as conn:
            rows = conn.execute(
                "SELECT * FROM schedules ORDER BY schedule_date DESC LIMIT ?", (limit,)
            ).fetchall()
            return [dict(r) for r in rows]

    def mark_schedule_notifications_seen(self) -> None:
        with self.connect() as conn:
            conn.execute("UPDATE schedules SET notification_seen = 1")

    def get_dashboard_metrics(self) -> dict[str, Any]:
        today_prefix = date.today().isoformat()
        daily_target = int(self.get_setting("daily_target", "3") or "3")
        with self.connect() as conn:
            counts_rows = conn.execute(
                "SELECT status, COUNT(*) AS cnt FROM videos WHERE status != 'deleted' GROUP BY status"
            ).fetchall()
            counts = {str(r["status"]): int(r["cnt"]) for r in counts_rows}
            today_row = conn.execute(
                "SELECT COUNT(*) AS cnt FROM videos WHERE status != 'deleted' AND created_at LIKE ?",
                (f"{today_prefix}%",),
            ).fetchone()
            today_videos = int(today_row["cnt"]) if today_row else 0

            stories_row = conn.execute("SELECT COUNT(*) AS cnt FROM stories").fetchone()
            scripts_row = conn.execute("SELECT COUNT(*) AS cnt FROM scripts").fetchone()
            unseen_sched = conn.execute(
                "SELECT COUNT(*) AS cnt FROM schedules WHERE notification_seen = 0 AND completed_count > 0"
            ).fetchone()
            recent_logs = conn.execute(
                "SELECT * FROM production_logs ORDER BY id DESC LIMIT 12"
            ).fetchall()

        total_videos = sum(counts.values())
        return {
            "total_stories": int(stories_row["cnt"]) if stories_row else 0,
            "total_scripts": int(scripts_row["cnt"]) if scripts_row else 0,
            "total_videos": total_videos,
            "awaiting_review": counts.get("pending", 0),
            "approved": counts.get("approved", 0),
            "rejected": counts.get("rejected", 0),
            "published": counts.get("published", 0),
            "failed": counts.get("failed", 0),
            "today_videos": today_videos,
            "daily_target": daily_target,
            "unseen_ready_batches": int(unseen_sched["cnt"]) if unseen_sched else 0,
            "recent_activity": [dict(r) for r in recent_logs],
        }


_DB_SINGLETON: Database | None = None


def get_db() -> Database:
    """Return shared Database singleton."""
    global _DB_SINGLETON
    if _DB_SINGLETON is None:
        _DB_SINGLETON = Database()
    return _DB_SINGLETON
