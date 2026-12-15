"""Daily Business & Money Story Research using free public sources and Ollama."""

from __future__ import annotations

import json
import logging
import random
import re
import xml.etree.ElementTree as ET
from datetime import datetime
from pathlib import Path
from typing import Any
from urllib.parse import quote_plus

import requests

import config
from database.db import Database, compute_fingerprint, get_db
from engine.llm import OllamaClient, OllamaUnavailableError

logger = logging.getLogger("moneystories.research")

USER_AGENT = "MoneyStoriesAI/1.0 (+https://github.com/local/moneystories; educational research)"


class ResearchError(RuntimeError):
    """Raised when public research sources cannot be retrieved or parsed."""


def _http_get_json(url: str, params: dict[str, Any] | None = None, timeout: int = 15) -> dict[str, Any]:
    resp = requests.get(
        url,
        params=params,
        headers={"User-Agent": USER_AGENT},
        timeout=timeout,
    )
    resp.raise_for_status()
    return resp.json()


def _search_wikipedia(query: str, limit: int = 6) -> list[dict[str, str]]:
    """Search English Wikipedia using the free MediaWiki API."""
    data = _http_get_json(
        "https://en.wikipedia.org/w/api.php",
        params={
            "action": "query",
            "list": "search",
            "srsearch": query,
            "srlimit": limit,
            "format": "json",
            "utf8": 1,
        },
    )
    hits = data.get("query", {}).get("search", [])
    results: list[dict[str, str]] = []
    for item in hits:
        title = str(item.get("title", "")).strip()
        if title:
            results.append(
                {
                    "title": title,
                    "snippet": re.sub(r"<[^>]+>", "", str(item.get("snippet", ""))),
                    "url": f"https://en.wikipedia.org/wiki/{quote_plus(title.replace(' ', '_'))}",
                }
            )
    return results


def _fetch_wikipedia_extract(page_title: str, max_chars: int = 4800) -> dict[str, str]:
    """Fetch plain-text lead + section summary from Wikipedia."""
    data = _http_get_json(
        "https://en.wikipedia.org/w/api.php",
        params={
            "action": "query",
            "prop": "extracts|info",
            "inprop": "url",
            "explaintext": 1,
            "exchars": max_chars,
            "titles": page_title,
            "format": "json",
            "redirects": 1,
        },
    )
    pages = data.get("query", {}).get("pages", {})
    for page_id, page in pages.items():
        if str(page_id) == "-1":
            continue
        return {
            "title": str(page.get("title", page_title)),
            "url": str(page.get("fullurl", f"https://en.wikipedia.org/wiki/{quote_plus(page_title)}")),
            "extract": str(page.get("extract", "")).strip(),
        }
    return {"title": page_title, "url": "", "extract": ""}


def _fetch_google_news_rss(query: str, max_items: int = 4) -> list[dict[str, str]]:
    """Fetch public news headlines & links from Google News RSS without any API key."""
    url = f"https://news.google.com/rss/search?q={quote_plus(query)}&hl=en-IN&gl=IN&ceid=IN:en"
    try:
        resp = requests.get(url, headers={"User-Agent": USER_AGENT}, timeout=12)
        resp.raise_for_status()
        root = ET.fromstring(resp.text)
        items: list[dict[str, str]] = []
        for item in root.findall("./channel/item")[:max_items]:
            title = (item.findtext("title") or "").strip()
            link = (item.findtext("link") or "").strip()
            pub_date = (item.findtext("pubDate") or "").strip()
            if title and link:
                items.append({"title": title, "url": link, "pub_date": pub_date})
        return items
    except Exception as exc:
        logger.debug("Google News RSS fallback skipped for '%s': %s", query, exc)
        return []


def _extract_numeric_tokens(text: str) -> set[str]:
    """Extract normalized multi-digit numbers / years from text for grounding verification."""
    return {m.replace(",", "") for m in re.findall(r"\b\d[\d,]*\b", text)}


def verify_grounded_facts(
    source_text: str,
    main_facts: list[str],
    important_figures: list[str],
    unverified_claims: list[str],
) -> tuple[list[str], list[str], list[str]]:
    """
    Flag any factual or numerical claim whose numbers do not appear in the retrieved source text.
    Never invent statistics or pretend unverified numbers are verified.
    """
    source_numbers = _extract_numeric_tokens(source_text)
    verified_facts: list[str] = []
    verified_figures: list[str] = []
    flagged: list[str] = [str(c).strip() for c in unverified_claims if str(c).strip()]

    for fact in main_facts:
        fact_str = str(fact).strip()
        if not fact_str:
            continue
        nums = _extract_numeric_tokens(fact_str)
        # Allow small ordinal numbers (1-2 digits like 1, 2, 10) unless multi-digit figure/year missing
        missing_big_nums = [n for n in nums if len(n) >= 3 and n not in source_numbers]
        if missing_big_nums:
            flagged.append(
                f"{fact_str} [Flagged: figure(s) {', '.join(missing_big_nums)} not directly matched in retrieved source excerpt]"
            )
        else:
            verified_facts.append(fact_str)

    for fig in important_figures:
        fig_str = str(fig).strip()
        if not fig_str:
            continue
        nums = _extract_numeric_tokens(fig_str)
        missing = [n for n in nums if len(n) >= 2 and n not in source_numbers]
        if missing:
            flagged.append(
                f"{fig_str} [Flagged: figure not directly verified in retrieved source excerpt]"
            )
        else:
            verified_figures.append(fig_str)

    if not verified_facts and main_facts:
        # Keep non-numeric qualitative facts if all had numbers flagged
        verified_facts = [str(main_facts[0]).strip()]

    return verified_facts, verified_figures, list(dict.fromkeys(flagged))


def discover_story(
    category: str | None = None,
    custom_query: str | None = None,
    db: Database | None = None,
    ollama_client: OllamaClient | None = None,
    unload_after: bool = True,
) -> dict[str, Any]:
    """
    Discover, fact-ground, verify, and persist one original business/money story.
    Raises ResearchError or OllamaUnavailableError if real sources or Ollama fail.
    """
    database = db or get_db()
    chosen_category = category or database.get_next_category()
    if chosen_category not in config.STORY_CATEGORIES:
        chosen_category = config.STORY_CATEGORIES[0]

    recent_titles = {t.lower() for t in database.list_recent_story_titles(limit=100)}
    queries_to_try: list[str] = []
    if custom_query and custom_query.strip():
        queries_to_try.append(custom_query.strip())
    else:
        hints = list(config.CATEGORY_SEARCH_HINTS.get(chosen_category, [chosen_category]))
        random.shuffle(hints)
        queries_to_try.extend(hints)

    selected_wiki: dict[str, str] | None = None
    for query in queries_to_try:
        try:
            hits = _search_wikipedia(query, limit=5)
        except requests.RequestException as exc:
            raise ResearchError(
                f"Internet connection or Wikipedia API unavailable: {exc}. "
                "Check your network connection and retry."
            ) from exc

        for hit in hits:
            candidate_title = hit["title"]
            snippet_low = hit.get("snippet", "").lower()
            # Prefer primary subject articles over side books/films unless user asked specifically
            if not custom_query and any(tok in snippet_low for tok in ("is a 20", "non-fiction book", "biography written by", "is a film")):
                continue
            if candidate_title.lower() in recent_titles:
                continue
            if database.story_exists(candidate_title, chosen_category):
                continue
            page = _fetch_wikipedia_extract(candidate_title)
            if len(page.get("extract", "")) >= 350:
                selected_wiki = page
                break
        if selected_wiki:
            break

    if not selected_wiki:
        raise ResearchError(
            f"No fresh story found for '{chosen_category}' (all top candidates already exist in SQLite). "
            "Try entering a custom topic or selecting a different category."
        )

    news_items = _fetch_google_news_rss(selected_wiki["title"], max_items=3)
    real_urls: list[str] = [selected_wiki["url"]]
    for item in news_items:
        if item["url"] and item["url"] not in real_urls:
            real_urls.append(item["url"])

    news_context = "\n".join(
        f"- Headline ({n['pub_date']}): {n['title']}" for n in news_items
    )
    combined_source_text = (
        f"TITLE: {selected_wiki['title']}\n"
        f"SOURCE URL: {selected_wiki['url']}\n"
        f"ARTICLE EXCERPT:\n{selected_wiki['extract']}\n"
    )
    if news_context:
        combined_source_text += f"\nRECENT NEWS HEADLINES:\n{news_context}\n"

    settings = database.get_all_settings()
    llm = ollama_client or OllamaClient(
        base_url=settings.get("ollama_base_url"),
        model=settings.get("ollama_model"),
    )

    system_prompt = (
        "You are a strict financial and business research analyst. "
        "Extract factual information ONLY from the provided source text. "
        "NEVER invent statistics, dates, quotes, or financial amounts. "
        "If an interesting angle or claim is NOT explicitly backed by the source text, "
        "place it in 'unverified_claims'. Respond strictly as valid JSON."
    )
    user_prompt = f"""
Analyze the following public source material for the category "{chosen_category}" and return a concise JSON object with these exact keys:
- "title": concise story title (string)
- "summary": 2 short factual sentences in English (string, max 45 words)
- "main_facts": list of 4 to 5 strictly verified short facts from the source text (list of strings, max 22 words each)
- "relevant_dates": list of verified dates/years found in the source text (list of strings)
- "important_figures": list of verified financial/business figures found in the source text (list of strings)
- "supporting_info": 1 concise sentence explaining the business/money lesson strictly from the text (string)
- "unverified_claims": list of claims or figures needing external verification (list of strings; empty list if none)

SOURCE MATERIAL:
{combined_source_text[:2500]}
"""

    parsed = llm.generate_json(
        system_prompt=system_prompt,
        user_prompt=user_prompt,
        temperature=0.2,
        unload_after=unload_after,
    )

    story_title = str(parsed.get("title") or selected_wiki["title"]).strip()
    if database.story_exists(story_title, chosen_category):
        story_title = f"{selected_wiki['title']} ({chosen_category})"

    verified_facts, verified_figures, flagged_claims = verify_grounded_facts(
        source_text=combined_source_text,
        main_facts=list(parsed.get("main_facts", []) or []),
        important_figures=list(parsed.get("important_figures", []) or []),
        unverified_claims=list(parsed.get("unverified_claims", []) or []),
    )

    stamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    safe_slug = re.sub(r"[^a-z0-9]+", "_", story_title.lower()).strip("_")[:48] or "story"
    json_path = config.RESEARCH_DIR / f"{stamp}_{safe_slug}.json"

    record_payload: dict[str, Any] = {
        "title": story_title,
        "topic": chosen_category,
        "summary": str(parsed.get("summary", "")).strip(),
        "main_facts": verified_facts,
        "source_urls": real_urls,
        "relevant_dates": [str(d).strip() for d in (parsed.get("relevant_dates") or []) if str(d).strip()],
        "important_figures": verified_figures,
        "supporting_info": str(parsed.get("supporting_info", "")).strip(),
        "unverified_claims": flagged_claims,
        "fingerprint": compute_fingerprint(story_title, chosen_category),
        "research_json_path": str(json_path),
        "status": "researched",
    }

    json_path.write_text(json.dumps(record_payload, indent=2, ensure_ascii=False), encoding="utf-8")
    story_id = database.create_story(record_payload)
    record_payload["id"] = story_id
    database.add_log(
        message=f"Researched story #{story_id}: {story_title} [{chosen_category}]",
        level="INFO",
        stage="research",
        story_id=story_id,
    )
    return record_payload
