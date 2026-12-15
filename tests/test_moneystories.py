"""Comprehensive integration and unit tests for MoneyStories AI."""

from __future__ import annotations

import shutil
import sys
from pathlib import Path

import pytest

BASE_DIR = Path(__file__).resolve().parent.parent
if str(BASE_DIR) not in sys.path:
    sys.path.insert(0, str(BASE_DIR))

import config  # noqa: E402
from database.db import Database  # noqa: E402
from engine.assets_manager import ensure_default_audio_assets, generate_editorial_card  # noqa: E402
from engine.research import verify_grounded_facts  # noqa: E402
from engine.scriptwriter import estimate_hindi_duration_sec  # noqa: E402
from engine.subtitles import generate_subtitles  # noqa: E402
from engine.video_editor import probe_video_metadata, produce_short_video  # noqa: E402
from engine.voice import is_voice_downloaded  # noqa: E402
from engine.workflow import approve_video, delete_video, reject_video, save_script_edits_from_review  # noqa: E402
from engine.youtube import YouTubeUploadError, upload_approved_video  # noqa: E402


@pytest.fixture()
def temp_db(tmp_path: Path) -> Database:
    return Database(db_path=tmp_path / "test_ms.db")


def test_database_dedup_and_category_rotation(temp_db: Database) -> None:
    first_cat = temp_db.get_next_category()
    assert first_cat == config.STORY_CATEGORIES[0]

    sid1 = temp_db.create_story(
        {
            "title": "Zerodha Bootstrap Story",
            "topic": first_cat,
            "summary": "How Zerodha grew without VC funding.",
            "main_facts": ["Zerodha was founded in 2010."],
            "source_urls": ["https://en.wikipedia.org/wiki/Zerodha"],
        }
    )
    assert temp_db.story_exists("Zerodha Bootstrap Story", first_cat)
    # Duplicate creation returns existing ID cleanly
    sid1_dup = temp_db.create_story(
        {
            "title": "Zerodha Bootstrap Story",
            "topic": first_cat,
            "summary": "Duplicate check",
        }
    )
    assert sid1 == sid1_dup

    second_cat = temp_db.get_next_category()
    assert second_cat != first_cat


def test_research_fact_grounding_flags_unverified_numbers() -> None:
    source_text = "Nokia was founded in 1865 in Finland and led mobile phones in 2007."
    verified_facts, verified_figs, flagged = verify_grounded_facts(
        source_text=source_text,
        main_facts=[
            "Nokia was founded in 1865 in Finland.",
            "Nokia lost 999 billion dollars in 2019 overnight.",
        ],
        important_figures=["Founded in 1865", "999 billion unverified"],
        unverified_claims=["CEO secretly regretted not buying Android"],
    )
    assert any("1865" in f for f in verified_facts)
    assert not any("999" in f for f in verified_facts)
    assert any("999" in c for c in flagged)
    assert any("Android" in c for c in flagged)


def test_subtitles_and_editorial_assets(tmp_path: Path) -> None:
    audio_assets = ensure_default_audio_assets()
    assert audio_assets["corporate_bgm"].is_file()
    assert audio_assets["whoosh_sfx"].is_file()

    card_path = tmp_path / "card.png"
    res_card = generate_editorial_card(card_path, scene_no=1, total_scenes=5, mood="curiosity")
    assert Path(res_card["path"]).is_file()

    ass_out = tmp_path / "test.ass"
    srt_out = tmp_path / "test.srt"
    sub = generate_subtitles(
        sentence_timings=[
            {
                "scene_no": 1,
                "text": "क्या आप जानते हैं कि नोकिया की गलती क्या थी?",
                "start_ms": 200,
                "end_ms": 3400,
                "highlight_words": ["गलती", "नोकिया"],
            }
        ],
        scene_timings=[
            {
                "scene_no": 1,
                "start_ms": 0,
                "end_ms": 3600,
                "on_screen_text": "नोकिया की सबसे बड़ी गलती",
            }
        ],
        ass_path=ass_out,
        srt_path=srt_out,
    )
    assert Path(sub["ass_path"]).is_file()
    assert Path(sub["srt_path"]).is_file()
    ass_txt = ass_out.read_text(encoding="utf-8-sig")
    assert "PlayResX: 1080" in ass_txt
    assert "PlayResY: 1920" in ass_txt
    assert "नोकिया" in ass_txt


def test_youtube_approval_safety_guards(temp_db: Database) -> None:
    sid = temp_db.create_story({"title": "Safety Test Story", "topic": "Money lessons"})
    scid = temp_db.create_script(
        {
            "story_id": sid,
            "video_title": "Safety Test",
            "main_narration": "यह एक टेस्ट स्क्रिप्ट है।",
        }
    )
    vid = temp_db.create_video(
        {
            "story_id": sid,
            "script_id": scid,
            "title": "Safety Test",
            "status": "pending",
        }
    )

    with pytest.raises(YouTubeUploadError, match="confirmation"):
        upload_approved_video(vid, confirmed_by_user=False, db=temp_db)

    with pytest.raises(YouTubeUploadError, match="approved"):
        upload_approved_video(vid, confirmed_by_user=True, db=temp_db)


def test_end_to_end_video_production_and_review_workflow(tmp_path: Path) -> None:
    if not config.find_ffmpeg() or not is_voice_downloaded("hi_IN-rohan-medium"):
        pytest.skip("FFmpeg or Piper hi_IN-rohan-medium voice not present in test environment.")

    db = Database(db_path=tmp_path / "e2e.db")
    db.set_setting("preferred_visual_mode", "graphics_only")
    db.set_setting("video_preset", "ultrafast")

    sid = db.create_story(
        {
            "title": "Compound Interest Rule of 72",
            "topic": "Money lessons",
            "summary": "Rule of 72 estimates how many years it takes to double an investment.",
            "main_facts": ["Dividing 72 by annual return gives approximate doubling time."],
            "source_urls": ["https://en.wikipedia.org/wiki/Rule_of_72"],
        }
    )
    scenes = [
        {
            "scene_no": 1,
            "narration": "क्या आप जानते हैं कि आपका पैसा कितने साल में डबल होगा?",
            "visual_suggestion": "gold coins finance growth",
            "on_screen_text": "पैसा डबल कब होगा?",
            "highlight_words": ["पैसा", "डबल"],
            "mood": "curiosity",
        },
        {
            "scene_no": 2,
            "narration": "रूल ऑफ 72 से आप कुछ सेकंड में इसका हिसाब लगा सकते हैं।",
            "visual_suggestion": "calculator financial chart",
            "on_screen_text": "Rule of 72 फॉर्मूला",
            "highlight_words": ["72", "सेकंड"],
            "mood": "insight",
        },
        {
            "scene_no": 3,
            "narration": "बस 72 को अपने सालाना रिटर्न से भाग दीजिए, और सही समय जानिए।",
            "visual_suggestion": "compound interest graph",
            "on_screen_text": "72 ÷ रिटर्न = साल",
            "highlight_words": ["72", "रिटर्न"],
            "mood": "success",
        },
    ]
    narration = " ".join(s["narration"] for s in scenes)
    scid = db.create_script(
        {
            "story_id": sid,
            "video_title": "Rule of 72: पैसा डबल करने का आसान फॉर्मूला",
            "description": "Rule of 72 Hindi explainer",
            "hashtags": ["#Shorts", "#MoneyLessons"],
            "opening_hook": scenes[0]["narration"],
            "main_narration": narration,
            "scenes": scenes,
            "final_takeaway": "कंपाउंडिंग समय के साथ कमाल करती है।",
            "source_references": ["https://en.wikipedia.org/wiki/Rule_of_72"],
            "estimated_duration_sec": estimate_hindi_duration_sec(narration),
        }
    )
    script = db.get_script(scid)
    assert script is not None

    produced = produce_short_video(script=script, db=db)
    vid_id = int(produced["id"])
    mp4 = Path(produced["video_path"])
    assert mp4.is_file()
    assert mp4.parent.resolve() == config.PENDING_DIR.resolve()

    probe = probe_video_metadata(mp4)
    assert probe["width"] == 1080
    assert probe["height"] == 1920
    assert probe["has_video"] and probe["has_audio"]
    assert probe["duration_sec"] >= 8.0

    # Test edit + approval moves MP4 to approved/
    save_script_edits_from_review(
        video_id=vid_id,
        new_title="Rule of 72 Hindi Short (Edited)",
        new_description="Updated description",
        new_narration=narration,
        db=db,
    )
    approved = approve_video(vid_id, review_notes="Looks great", db=db)
    assert approved["status"] == "approved"
    assert Path(approved["video_path"]).parent.resolve() == config.APPROVED_DIR.resolve()

    # Test reject + cleanup
    rejected = reject_video(vid_id, delete_files=False, db=db)
    assert rejected["status"] == "rejected"
    assert Path(rejected["video_path"]).parent.resolve() == config.REJECTED_DIR.resolve()

    delete_video(vid_id, db=db)
    assert db.get_video(vid_id) is None
    assert not Path(rejected["video_path"]).exists()
