"""Typed domain models and JSON serialization helpers for MoneyStories AI."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any


@dataclass
class StoryRecord:
    """Represents a researched business/money story stored in SQLite."""

    id: int | None = None
    title: str = ""
    topic: str = ""
    summary: str = ""
    main_facts: list[str] = field(default_factory=list)
    source_urls: list[str] = field(default_factory=list)
    relevant_dates: list[str] = field(default_factory=list)
    important_figures: list[str] = field(default_factory=list)
    supporting_info: str = ""
    unverified_claims: list[str] = field(default_factory=list)
    fingerprint: str = ""
    research_json_path: str = ""
    status: str = "researched"
    created_at: str = ""


@dataclass
class SceneItem:
    """Represents one visual/narration scene inside a YouTube Short script."""

    scene_no: int
    narration: str
    visual_suggestion: str
    on_screen_text: str
    highlight_words: list[str] = field(default_factory=list)
    duration_sec: float = 8.0
    mood: str = "curiosity"

    def to_dict(self) -> dict[str, Any]:
        return {
            "scene_no": self.scene_no,
            "narration": self.narration,
            "visual_suggestion": self.visual_suggestion,
            "on_screen_text": self.on_screen_text,
            "highlight_words": self.highlight_words,
            "duration_sec": self.duration_sec,
            "mood": self.mood,
        }


@dataclass
class ScriptRecord:
    """Represents a generated Hindi YouTube Short script."""

    id: int | None = None
    story_id: int = 0
    video_title: str = ""
    description: str = ""
    hashtags: list[str] = field(default_factory=list)
    opening_hook: str = ""
    main_narration: str = ""
    scenes: list[dict[str, Any]] = field(default_factory=list)
    visual_suggestions: list[str] = field(default_factory=list)
    on_screen_text: list[str] = field(default_factory=list)
    final_takeaway: str = ""
    source_references: list[str] = field(default_factory=list)
    estimated_duration_sec: float = 45.0
    language: str = "hi"
    model_used: str = ""
    script_json_path: str = ""
    created_at: str = ""
    updated_at: str = ""


@dataclass
class VideoRecord:
    """Represents a produced vertical Short and its review/publish lifecycle."""

    id: int | None = None
    story_id: int = 0
    script_id: int = 0
    title: str = ""
    description: str = ""
    hashtags: list[str] = field(default_factory=list)
    status: str = "pending"
    audio_path: str = ""
    video_path: str = ""
    subtitle_path: str = ""
    thumbnail_path: str = ""
    duration_sec: float = 0.0
    width: int = 1080
    height: int = 1920
    fps: int = 30
    voice_model: str = ""
    voice_speed: float = 1.0
    bgm_track: str = ""
    asset_attributions: list[dict[str, Any]] = field(default_factory=list)
    review_notes: str = ""
    scheduled_for: str = ""
    youtube_video_id: str = ""
    youtube_url: str = ""
    youtube_privacy: str = "private"
    upload_status: str = "not_uploaded"
    created_at: str = ""
    updated_at: str = ""
    approved_at: str = ""
    published_at: str = ""
