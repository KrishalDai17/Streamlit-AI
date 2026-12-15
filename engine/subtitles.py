"""Synchronized Hindi ASS & SRT subtitle generator with keyword highlighting."""

from __future__ import annotations

import re
from pathlib import Path
from typing import Any

import config

DEFAULT_HIGHLIGHT_WORDS = {
    "करोड़",
    "लाख",
    "अरब",
    "बिलियन",
    "मिलियन",
    "रुपये",
    "डॉलर",
    "सीक्रेट",
    "फेल",
    "सक्सेस",
    "इतिहास",
    "नुकसान",
    "प्रॉफिट",
    "गलती",
    "बिजनेस",
    "मार्केट",
    "पैसा",
    "अमीर",
    "कंपनी",
    "सबक",
}


def hex_to_ass_color(hex_color: str, alpha_hex: str = "00") -> str:
    """Convert #RRGGBB to ASS &HAABBGGRR format."""
    cleaned = hex_color.strip().lstrip("#")
    if len(cleaned) != 6:
        cleaned = "FFFFFF"
    rr = cleaned[0:2]
    gg = cleaned[2:4]
    bb = cleaned[4:6]
    return f"&H{alpha_hex.upper()}{bb.upper()}{gg.upper()}{rr.upper()}"


def _format_ass_time(ms: int) -> str:
    ms = max(0, int(ms))
    cs_total = ms // 10
    cs = cs_total % 100
    sec_total = cs_total // 100
    sec = sec_total % 60
    min_total = sec_total // 60
    mins = min_total % 60
    hrs = min_total // 60
    return f"{hrs}:{mins:02d}:{sec:02d}.{cs:02d}"


def _format_srt_time(ms: int) -> str:
    ms = max(0, int(ms))
    rem_ms = ms % 1000
    sec_total = ms // 1000
    sec = sec_total % 60
    min_total = sec_total // 60
    mins = min_total % 60
    hrs = min_total // 60
    return f"{hrs:02d}:{mins:02d}:{sec:02d},{rem_ms:03d}"


def _escape_ass_text(text: str) -> str:
    return text.replace("\\", "\\\\").replace("{", "(").replace("}", ")")


def _format_scene_card_text(text: str, max_chars: int = 34) -> str:
    """Clamp and wrap SceneCard text cleanly so it never overflows 1080px width."""
    words = [w for w in re.split(r"\s+", text.strip()) if w]
    if not words:
        return ""
    clipped = _escape_ass_text(" ".join(words[:5]))
    if len(clipped) > max_chars:
        clipped = clipped[: max_chars - 1].rstrip() + "…"
    # Wrap cleanly onto 2 lines using ASS newline \N after escaping
    if len(clipped) > 18 and " " in clipped:
        mid = len(clipped) // 2
        best_space = min(
            (i for i, ch in enumerate(clipped) if ch == " "),
            key=lambda i: abs(i - mid),
        )
        clipped = clipped[:best_space] + r"\N" + clipped[best_space + 1 :]
    return clipped


def _split_into_caption_chunks(text: str, words_per_chunk: int = 3) -> list[str]:
    words = [w for w in re.split(r"\s+", text.strip()) if w]
    if not words:
        return []
    chunks: list[str] = []
    step = max(2, min(5, words_per_chunk))
    i = 0
    while i < len(words):
        chunk_words = words[i : i + step]
        # Avoid leaving a tiny 1-word orphan chunk at the end
        if len(words) - (i + step) == 1 and len(chunk_words) >= 2:
            chunk_words = words[i : i + step + 1]
            i += step + 1
        else:
            i += step
        chunks.append(" ".join(chunk_words))
    return chunks


def _style_chunk_with_highlights(
    chunk_text: str,
    highlight_words: list[str],
    primary_ass: str,
    highlight_ass: str,
) -> str:
    """Apply bold color highlighting to important terms and numbers in a caption chunk."""
    hl_tokens = {w.strip(".,!?:;\"'()।").lower() for w in highlight_words if w.strip()}
    hl_tokens |= DEFAULT_HIGHLIGHT_WORDS

    styled_tokens: list[str] = []
    for raw_tok in chunk_text.split(" "):
        clean_tok = raw_tok.strip(".,!?:;\"'()।").lower()
        escaped = _escape_ass_text(raw_tok)
        has_digits = bool(re.search(r"\d", clean_tok))
        is_highlighted = has_digits or clean_tok in hl_tokens or any(
            len(h) >= 3 and h in clean_tok for h in hl_tokens
        )
        if is_highlighted:
            styled_tokens.append(f"{{\\c{highlight_ass}\\fscx108\\fscy108}}{escaped}{{\\c{primary_ass}\\fscx100\\fscy100}}")
        else:
            styled_tokens.append(escaped)
    return " ".join(styled_tokens)


def generate_subtitles(
    sentence_timings: list[dict[str, Any]],
    scene_timings: list[dict[str, Any]],
    ass_path: Path | str,
    srt_path: Path | str | None = None,
    style_settings: dict[str, str] | None = None,
    brand_watermark: str = "MoneyStories AI",
    topic_label: str = "",
) -> dict[str, Any]:
    """
    Create a YouTube Shorts 1080x1920 ASS file (with HarfBuzz-ready Hindi font,
    safe-zone captions, keyword highlights, animated scene headline cards, and
    top branding badge) plus a clean SRT companion file.
    """
    cfg = style_settings or {}
    font_family = config.get_hindi_font_family()
    font_size = int(float(cfg.get("subtitle_font_size", "72") or "72"))
    primary_hex = cfg.get("subtitle_primary_color", "#FFFFFF")
    highlight_hex = cfg.get("subtitle_highlight_color", "#FFD166")
    outline_hex = cfg.get("subtitle_outline_color", "#0A0E17")
    margin_v = int(float(cfg.get("subtitle_margin_v", "430") or "430"))
    words_per_chunk = int(float(cfg.get("subtitle_words_per_chunk", "3") or "3"))

    primary_ass = hex_to_ass_color(primary_hex, "00")
    highlight_ass = hex_to_ass_color(highlight_hex, "00")
    outline_ass = hex_to_ass_color(outline_hex, "00")

    ass_header = f"""[Script Info]
Title: MoneyStories AI Hindi Short
ScriptType: v4.00+
PlayResX: {config.VIDEO_WIDTH}
PlayResY: {config.VIDEO_HEIGHT}
WrapStyle: 2
ScaledBorderAndShadow: yes

[V4+ Styles]
Format: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, BackColour, Bold, Italic, Underline, StrikeOut, ScaleX, ScaleY, Spacing, Angle, BorderStyle, Outline, Shadow, Alignment, MarginL, MarginR, MarginV, Encoding
Style: Caption,{font_family},{font_size},{primary_ass},{highlight_ass},{outline_ass},&H70000000,-1,0,0,0,100,100,0,0,1,5,2,2,90,90,{margin_v},1
Style: SceneCard,{font_family},54,{highlight_ass},{primary_ass},&H00101828,&HC0101828,-1,0,0,0,100,100,0,0,3,16,0,8,80,80,220,1
Style: BrandBadge,{font_family},34,&H00FFFFFF,&H00FFFFFF,&H000F172A,&HA80F172A,-1,0,0,0,100,100,1,0,3,12,0,8,60,60,92,1

[Events]
Format: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text
"""

    dialogue_lines: list[str] = []
    srt_entries: list[str] = []
    srt_index = 1

    # Top persistent brand + topic pill
    total_end_ms = max((int(sc.get("end_ms", 0)) for sc in scene_timings), default=0)
    if total_end_ms > 0:
        badge_text = brand_watermark
        if topic_label:
            badge_text = f"{brand_watermark}  •  {topic_label.upper()}"
        dialogue_lines.append(
            f"Dialogue: 2,0:00:00.00,{_format_ass_time(total_end_ms)},BrandBadge,,0,0,0,,{_escape_ass_text(badge_text)}"
        )

    # Animated kinetic scene title card in upper safe zone
    for sc in scene_timings:
        ost = str(sc.get("on_screen_text", "")).strip()
        if not ost:
            continue
        start_ms = int(sc.get("start_ms", 0))
        end_ms = int(sc.get("end_ms", 0))
        if end_ms <= start_ms:
            continue
        dialogue_lines.append(
            f"Dialogue: 1,{_format_ass_time(start_ms)},{_format_ass_time(end_ms)},SceneCard,,0,0,0,,"
            f"{{\\fad(200,200)}}{_format_scene_card_text(ost)}"
        )

    # Synchronized 2-4 word Hindi captions with keyword highlight
    for seg in sentence_timings:
        text = str(seg.get("text", "")).strip()
        start_ms = int(seg.get("start_ms", 0))
        end_ms = int(seg.get("end_ms", 0))
        if not text or end_ms <= start_ms:
            continue
        chunks = _split_into_caption_chunks(text, words_per_chunk=words_per_chunk)
        if not chunks:
            continue

        total_chars = sum(max(1, len(c)) for c in chunks)
        total_dur = end_ms - start_ms
        cursor = start_ms
        hl_words = list(seg.get("highlight_words") or [])

        for c_idx, chunk in enumerate(chunks):
            if c_idx == len(chunks) - 1:
                c_end = end_ms
            else:
                share = max(1, len(chunk)) / total_chars
                c_end = min(end_ms, cursor + max(250, int(round(total_dur * share))))
            if c_end <= cursor:
                c_end = min(end_ms, cursor + 220)

            styled = _style_chunk_with_highlights(chunk, hl_words, primary_ass, highlight_ass)
            dialogue_lines.append(
                f"Dialogue: 3,{_format_ass_time(cursor)},{_format_ass_time(c_end)},Caption,,0,0,0,,"
                f"{{\\fad(60,40)}}{styled}"
            )

            srt_entries.append(
                f"{srt_index}\n{_format_srt_time(cursor)} --> {_format_srt_time(c_end)}\n{chunk}\n"
            )
            srt_index += 1
            cursor = c_end

    ass_out = Path(ass_path)
    ass_out.parent.mkdir(parents=True, exist_ok=True)
    ass_out.write_text(ass_header + "\n".join(dialogue_lines) + "\n", encoding="utf-8-sig")

    srt_out_str = ""
    if srt_path is not None:
        srt_out = Path(srt_path)
        srt_out.parent.mkdir(parents=True, exist_ok=True)
        srt_out.write_text("\n".join(srt_entries), encoding="utf-8")
        srt_out_str = str(srt_out)

    return {
        "ass_path": str(ass_out),
        "srt_path": srt_out_str,
        "caption_count": len(srt_entries),
    }
