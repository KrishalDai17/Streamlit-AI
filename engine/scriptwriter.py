"""Hindi AI Scriptwriter using local Ollama (Qwen 2.5 3B) grounded in verified research."""

from __future__ import annotations

import json
import logging
import re
from datetime import datetime
from typing import Any

import config
from database.db import Database, get_db
from engine.llm import OllamaClient

logger = logging.getLogger("moneystories.scriptwriter")


def estimate_hindi_duration_sec(text: str, speaking_speed: float = 1.0) -> float:
    """Estimate Hindi narration duration (~1.85 spoken words/sec at 1.0x Piper speed)."""
    words = [w for w in re.split(r"\s+", text.strip()) if w]
    if not words:
        return 0.0
    base_wps = 1.85 * max(0.6, min(1.6, speaking_speed))
    return round(len(words) / base_wps + 1.5, 1)


def _devanagari_ratio(text: str) -> float:
    """Compute share of Devanagari characters among all alphabetic characters."""
    deva = len(re.findall(r"[\u0900-\u097f]", text))
    latin = len(re.findall(r"[A-Za-z]", text))
    total = deva + latin
    if total == 0:
        return 0.0
    return deva / total


def _clamp_on_screen_text(text: str, fallback: str) -> str:
    """Keep on-screen card headlines punchy (2-4 words, <= 30 chars)."""
    words = [w for w in re.split(r"\s+", text.strip()) if w]
    if not words:
        return fallback
    clipped = " ".join(words[:4])
    if len(clipped) > 30:
        clipped = clipped[:29].rstrip() + "…"
    return clipped


def generate_hindi_script(
    story: dict[str, Any],
    db: Database | None = None,
    ollama_client: OllamaClient | None = None,
    unload_after: bool = True,
) -> dict[str, Any]:
    """
    Generate an original 35-60 second conversational Hindi YouTube Short script
    strictly grounded in the provided verified story dictionary.
    """
    database = db or get_db()
    settings = database.get_all_settings()
    model_name = settings.get("ollama_model", config.DEFAULT_SETTINGS["ollama_model"])
    speed = float(settings.get("speaking_speed", "1.0") or "1.0")

    llm = ollama_client or OllamaClient(
        base_url=settings.get("ollama_base_url"),
        model=model_name,
    )

    recent_hooks, recent_endings = database.list_recent_hooks_and_endings(limit=8)

    facts_block = "\n".join(f"- {f}" for f in story.get("main_facts", []))
    dates_block = ", ".join(story.get("relevant_dates", [])) or "Not specified"
    figures_block = ", ".join(story.get("important_figures", [])) or "Not specified"
    sources_block = "\n".join(story.get("source_urls", []))
    avoid_hooks = "\n".join(f"- {h}" for h in recent_hooks[:5]) or "None yet"
    avoid_endings = "\n".join(f"- {e}" for e in recent_endings[:5]) or "None yet"

    system_prompt = (
        "You are an elite Hindi YouTube Shorts scriptwriter for 'MoneyStories AI'. "
        "ALL narration, video_title, opening_hook, on_screen_text, and final_takeaway MUST be written strictly in pure HINDI Devanagari script (e.g. 'हर्षद मेहता', 'सेबी', 'बिजनेस', 'करोड़'). "
        "NEVER mix Latin/English letters or words inside Hindi narration (write 'सेबी' not 'SEBI', write 'हिला दिया' not 'shook', write 'हर्षद' not 'हरshad'). "
        "CRITICAL FACT RULES: Use ONLY facts, dates, and numbers from VERIFIED FACTS. "
        "NEVER invent statistics, fake quotes, or unverified numbers. "
        "Target duration: 35 to 55 seconds (70 to 92 Hindi words total across 4 distinct scenes). "
        "Each scene MUST advance the story — NEVER repeat the same sentence. "
        "Respond strictly as valid JSON."
    )

    example_json = """{
  "video_title": "<HINDI_SHORT_TITLE_ABOUT_THIS_STORY>",
  "opening_hook": "<2_SECOND_CURIOSITY_HOOK_IN_HINDI_DEVANAGARI>",
  "scenes": [
    {
      "scene_no": 1,
      "narration": "<16_TO_24_HINDI_DEVANAGARI_WORDS_INTRODUCING_THIS_STORY>",
      "visual_suggestion": "<3_TO_4_ENGLISH_STOCK_KEYWORDS>",
      "on_screen_text": "<2_TO_4_HINDI_WORDS>",
      "highlight_words": ["<WORD_1>", "<WORD_2>"],
      "mood": "curiosity"
    },
    {
      "scene_no": 2,
      "narration": "<16_TO_24_HINDI_DEVANAGARI_WORDS_ABOUT_TURNING_POINT>",
      "visual_suggestion": "<3_TO_4_ENGLISH_STOCK_KEYWORDS>",
      "on_screen_text": "<2_TO_4_HINDI_WORDS>",
      "highlight_words": ["<WORD_1>", "<WORD_2>"],
      "mood": "tension"
    },
    {
      "scene_no": 3,
      "narration": "<16_TO_24_HINDI_DEVANAGARI_WORDS_ABOUT_NUMBERS_OR_STRATEGY>",
      "visual_suggestion": "<3_TO_4_ENGLISH_STOCK_KEYWORDS>",
      "on_screen_text": "<2_TO_4_HINDI_WORDS>",
      "highlight_words": ["<WORD_1>", "<WORD_2>"],
      "mood": "insight"
    },
    {
      "scene_no": 4,
      "narration": "<16_TO_24_HINDI_DEVANAGARI_WORDS_CONCLUSION_AND_LESSON>",
      "visual_suggestion": "<3_TO_4_ENGLISH_STOCK_KEYWORDS>",
      "on_screen_text": "<2_TO_4_HINDI_WORDS>",
      "highlight_words": ["<WORD_1>", "<WORD_2>"],
      "mood": "success"
    }
  ],
  "final_takeaway": "<ONE_MEANINGFUL_HINDI_BUSINESS_LESSON>",
  "hashtags": ["#Shorts", "#HindiBusiness", "#MoneyStories"]
}"""

    user_prompt = f"""
Write an original 35-55 second HINDI (Devanagari script) YouTube Short script EXCLUSIVELY about "{story.get('title')}".
Translate and narrate in natural conversational Hindi Devanagari — DO NOT copy English sentences into narration, and DO NOT invent unrelated companies!

STORY TITLE: {story.get('title')}
CATEGORY: {story.get('topic')}
SUMMARY: {story.get('summary')}
VERIFIED FACTS:
{facts_block}
VERIFIED DATES: {dates_block}
VERIFIED FIGURES: {figures_block}
CONTEXT: {story.get('supporting_info')}

Avoid repeating these recent hooks/endings:
{avoid_hooks}
{avoid_endings}

Output JSON strictly matching this schema (replace every <...> placeholder with real Hindi Devanagari text for {story.get('title')}):
{example_json}

Requirements:
1. Create 4 distinct scenes (scene_no 1 to 4), 16-22 Hindi words each (total 70-92 Hindi words strictly so duration stays 38-55 seconds, NEVER over 58 seconds).
2. "on_screen_text" MUST be ONLY 2-4 Hindi words (under 28 characters).
3. "visual_suggestion" MUST be 3-4 English stock search keywords.
4. "narration", "opening_hook", "final_takeaway", and "video_title" MUST be in Hindi Devanagari script about {story.get('title')}.
"""

    parsed = llm.generate_json(
        system_prompt=system_prompt,
        user_prompt=user_prompt,
        temperature=0.4,
        unload_after=False,
    )

    raw_check_scenes = [s for s in (parsed.get("scenes") or []) if isinstance(s, dict) and str(s.get("narration", "")).strip()]
    test_narr = " ".join(str(s.get("narration", "")) for s in raw_check_scenes)
    if _devanagari_ratio(test_narr) < 0.45 or len(raw_check_scenes) < 3 or len(test_narr.split()) < 45:
        logger.warning(
            "Script validation triggered retry (deva=%.2f, scenes=%d, words=%d).",
            _devanagari_ratio(test_narr),
            len(raw_check_scenes),
            len(test_narr.split()),
        )
        retry_prompt = (
            f"Rewrite a complete 4-scene Hindi Devanagari YouTube Short script ONLY about '{story.get('title')}'. "
            "Your previous output was either too short or not in Hindi Devanagari. "
            "Every scene must have 16-22 Hindi words (70-92 words total) covering different verified facts, "
            "and 'on_screen_text' must be 2-4 Hindi words.\n\n"
            f"VERIFIED FACTS:\n{story.get('summary')}\n{facts_block}\n"
            f"DATES: {dates_block} | FIGURES: {figures_block}\n\n"
            f"Follow this JSON structure:\n{example_json}"
        )
        parsed = llm.generate_json(
            system_prompt=system_prompt,
            user_prompt=retry_prompt,
            temperature=0.35,
            unload_after=unload_after,
        )
    elif unload_after:
        llm.unload_model()

    raw_scenes = list(parsed.get("scenes", []) or [])
    normalized_scenes: list[dict[str, Any]] = []
    narration_parts: list[str] = []
    visual_suggestions: list[str] = []
    on_screen_texts: list[str] = []
    seen_narrations: set[str] = set()
    total_words = 0

    for idx, sc in enumerate(raw_scenes, start=1):
        if not isinstance(sc, dict):
            continue
        narr = str(sc.get("narration", "")).strip()
        if not narr:
            continue
        norm_key = re.sub(r"\s+", " ", narr.lower())
        if norm_key in seen_narrations:
            continue
        seen_narrations.add(norm_key)

        words_in_scene = len(narr.split())
        if total_words + words_in_scene > 96 and len(normalized_scenes) >= 3:
            break
        total_words += words_in_scene

        vis = str(sc.get("visual_suggestion", "business finance office")).strip()
        ost = _clamp_on_screen_text(
            str(sc.get("on_screen_text", "")),
            fallback=f"पॉइंट {len(normalized_scenes) + 1}",
        )
        hl = [str(w).strip() for w in (sc.get("highlight_words") or []) if str(w).strip()]
        mood = str(sc.get("mood", "insight")).strip().lower()
        est_sec = max(4.0, estimate_hindi_duration_sec(narr, speed))
        normalized_scenes.append(
            {
                "scene_no": len(normalized_scenes) + 1,
                "narration": narr,
                "visual_suggestion": vis,
                "on_screen_text": ost,
                "highlight_words": hl,
                "duration_sec": est_sec,
                "mood": mood,
            }
        )
        narration_parts.append(narr)
        visual_suggestions.append(vis)
        on_screen_texts.append(ost)

    opening_hook = str(parsed.get("opening_hook", "")).strip()
    final_takeaway = str(parsed.get("final_takeaway", "")).strip()
    if not normalized_scenes:
        fallback_narr = opening_hook or str(story.get("summary", ""))
        normalized_scenes = [
            {
                "scene_no": 1,
                "narration": fallback_narr,
                "visual_suggestion": "business finance growth",
                "on_screen_text": str(story.get("title", "MoneyStory"))[:32],
                "highlight_words": [],
                "duration_sec": max(8.0, estimate_hindi_duration_sec(fallback_narr, speed)),
                "mood": "curiosity",
            }
        ]
        narration_parts = [fallback_narr]

    if not opening_hook:
        opening_hook = normalized_scenes[0]["narration"][:120]
    if not final_takeaway:
        final_takeaway = normalized_scenes[-1]["narration"][:140]

    main_narration = " ".join(narration_parts).strip()
    est_total = estimate_hindi_duration_sec(main_narration, speed)

    hashtags = [str(h).strip() for h in (parsed.get("hashtags") or []) if str(h).strip()]
    if "#Shorts" not in hashtags:
        hashtags.insert(0, "#Shorts")
    if "#HindiBusiness" not in hashtags:
        hashtags.append("#HindiBusiness")
    hashtags = hashtags[:8]

    video_title = str(parsed.get("video_title") or story.get("title", "MoneyStories AI")).strip()[:95]
    source_refs = list(story.get("source_urls", []))
    description = (
        f"{video_title}\n\n"
        f"{story.get('summary', '')}\n\n"
        f"मुख्य सीख (Takeaway): {final_takeaway}\n\n"
        f"Sources & References:\n"
        + ("\n".join(f"- {u}" for u in source_refs) if source_refs else "- Public historical records")
        + "\n\nNote: Educational business story by MoneyStories AI. Not financial advice.\n"
        + " ".join(hashtags)
    )

    stamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    safe_slug = re.sub(r"[^a-z0-9]+", "_", str(story.get("title", "script")).lower()).strip("_")[:40] or "script"
    json_path = config.SCRIPTS_DIR / f"{stamp}_{safe_slug}.json"

    script_payload: dict[str, Any] = {
        "story_id": int(story["id"]),
        "video_title": video_title,
        "description": description,
        "hashtags": hashtags,
        "opening_hook": opening_hook,
        "main_narration": main_narration,
        "scenes": normalized_scenes,
        "visual_suggestions": visual_suggestions,
        "on_screen_text": on_screen_texts,
        "final_takeaway": final_takeaway,
        "source_references": source_refs,
        "estimated_duration_sec": est_total,
        "language": "hi",
        "model_used": llm.last_used_model,
        "script_json_path": str(json_path),
    }

    json_path.write_text(json.dumps(script_payload, indent=2, ensure_ascii=False), encoding="utf-8")
    script_id = database.create_script(script_payload)
    script_payload["id"] = script_id
    database.add_log(
        message=f"Generated Hindi script #{script_id}: {video_title} (~{est_total:.1f}s)",
        level="INFO",
        stage="scriptwriter",
        story_id=int(story["id"]),
    )
    return script_payload
