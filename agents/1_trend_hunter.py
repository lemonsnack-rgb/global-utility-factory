#!/usr/bin/env python3
"""
1_trend_hunter.py
Collects real-world workflow pain points from Hacker News Top Stories & Dev.to,
then asks Gemini (JSON mode) to design 5 unique client-side web utilities that
cannot be replaced by a 5-second ChatGPT prompt and appends them to data/queue.json.
"""

import json
import re
import sys
from concurrent.futures import ThreadPoolExecutor, as_completed
from typing import Any, Dict, List, Set

import requests
from google.genai import types
from pydantic import BaseModel, Field

from common import (
    METRICS_PATH,
    QUEUE_PATH,
    TOOLS_DIR,
    check_budget_cap,
    extract_token_counts,
    get_gemini_client,
    get_model_name,
    load_env_safe,
    load_json_atomic,
    record_usage,
    save_json_atomic,
    utc_now_iso,
)

SLUG_RE = re.compile(r"^[a-z0-9]+(?:-[a-z0-9]+)*$")


class ToolIdea(BaseModel):
    slug: str = Field(description="URL-friendly lowercase kebab-case slug, 3 to 7 words")
    title: str = Field(description="Concise native English tool title (max 80 chars)")
    shortDescription: str = Field(description="One-sentence tool card description (max 160 chars)")
    description: str = Field(description="Detailed specification of inputs, modes, local engine, and exports")
    category: str = Field(
        description="Category name such as 'HR & Blind Recruiting', 'Career & Academic Evaluation', 'Batch Scoring & Decision Matrices', 'Procurement & Compliance', or 'Developer Local Pipelines'"
    )
    affiliateCategory: str = Field(description="Exactly one of: hr, edtech, procurement, dev")
    badge: str = Field(description="Short badge label like 'Bidirectional + Batch' or '1:N Matrix'")
    modes: List[str] = Field(description="2 interactive workflow mode labels, e.g. Submitter vs Evaluator")
    workflowType: str = Field(description="One of: Bidirectional Workflow, 1:N Multi-Data Batch Analysis, Local File & Text Redaction")
    specNotes: str = Field(
        description="Concrete client-side JavaScript rules, scoring weights, redaction regexes, sample data, and CSV/TXT export features"
    )


class TrendHunterPlan(BaseModel):
    tools: List[ToolIdea]


def fetch_hacker_news_signals(limit: int = 25) -> List[Dict[str, Any]]:
    signals: List[Dict[str, Any]] = []
    try:
        resp = requests.get("https://hacker-news.firebaseio.com/v0/topstories.json", timeout=10)
        resp.raise_for_status()
        ids = resp.json()[:limit]
    except Exception as exc:
        print(f"[warn] Failed to fetch HN topstories: {exc}")
        return signals

    def _get_item(item_id: int) -> Dict[str, Any]:
        r = requests.get(f"https://hacker-news.firebaseio.com/v0/item/{item_id}.json", timeout=8)
        r.raise_for_status()
        return r.json() or {}

    with ThreadPoolExecutor(max_workers=8) as pool:
        futures = {pool.submit(_get_item, iid): iid for iid in ids}
        for fut in as_completed(futures):
            try:
                item = fut.result()
                title = (item.get("title") or "").strip()
                if title:
                    signals.append(
                        {
                            "source": "hacker_news",
                            "title": title,
                            "score": item.get("score", 0),
                            "url": item.get("url", ""),
                        }
                    )
            except Exception:
                continue
    signals.sort(key=lambda x: x.get("score", 0), reverse=True)
    return signals


def fetch_devto_signals() -> List[Dict[str, Any]]:
    signals: List[Dict[str, Any]] = []
    for tag in ("career", "productivity", "webdev", "security"):
        try:
            r = requests.get(
                f"https://dev.to/api/articles?per_page=8&tag={tag}",
                headers={"User-Agent": "ZeroCloudUtilityFactory/1.0"},
                timeout=10,
            )
            r.raise_for_status()
            for art in r.json():
                title = (art.get("title") or "").strip()
                if title:
                    signals.append(
                        {
                            "source": f"devto:{tag}",
                            "title": title,
                            "tags": art.get("tag_list", []),
                            "reactions": art.get("positive_reactions_count", 0),
                        }
                    )
        except Exception as exc:
            print(f"[warn] Failed to fetch dev.to tag={tag}: {exc}")
    return signals


def collect_existing_inventory() -> tuple[Set[str], Set[str], List[Dict[str, str]]]:
    existing_slugs: Set[str] = set()
    existing_titles: Set[str] = set()
    summary_list: List[Dict[str, str]] = []

    queue = load_json_atomic(QUEUE_PATH, {"version": 1, "items": []})
    for item in queue.get("items", []):
        slug = str(item.get("slug", "")).strip().lower()
        title = str(item.get("title", "")).strip()
        if slug:
            existing_slugs.add(slug)
        if title:
            existing_titles.add(title.lower())
        summary_list.append({"slug": slug, "title": title, "status": str(item.get("status", ""))})

    if TOOLS_DIR.exists():
        for astro_file in TOOLS_DIR.glob("*.astro"):
            stem = astro_file.stem.strip().lower()
            if stem and stem not in existing_slugs:
                existing_slugs.add(stem)
                summary_list.append({"slug": stem, "title": stem, "status": "built_file"})

    return existing_slugs, existing_titles, summary_list


def normalize_slug(raw_slug: str) -> str:
    cleaned = re.sub(r"[^a-z0-9-]+", "-", raw_slug.strip().lower()).strip("-")
    cleaned = re.sub(r"-{2,}", "-", cleaned)
    return cleaned[:72].strip("-")


def main() -> int:
    load_env_safe()
    allowed, current_cost, cap_usd = check_budget_cap(METRICS_PATH)
    print(f"[budget] Monthly Gemini API spend: ${current_cost:.4f} / ${cap_usd:.2f} cap")
    if not allowed:
        print(f"[STOP] Monthly budget hard cap (${cap_usd:.2f}) reached. Aborting 1_trend_hunter.")
        return 2

    print("[collect] Fetching Hacker News & Dev.to workflow signals...")
    hn_signals = fetch_hacker_news_signals(limit=25)
    devto_signals = fetch_devto_signals()
    existing_slugs, existing_titles, inventory = collect_existing_inventory()
    print(f"[collect] Collected {len(hn_signals)} HN + {len(devto_signals)} Dev.to signals; {len(existing_slugs)} existing slugs.")

    client = get_gemini_client()
    model = get_model_name()

    prompt = f"""
You are the Principal Product Architect for ZeroCloud Global Utility Factory, targeting English-speaking professionals (HR/recruiters, educators/professors, procurement/compliance leads, developers, and job applicants).

LIVE TREND & WORKFLOW SIGNALS (use as inspiration for high-intent pain points):
Hacker News Top Stories:
{json.dumps(hn_signals[:20], indent=2)}

Dev.to Career / Productivity / Security Topics:
{json.dumps(devto_signals[:20], indent=2)}

EXISTING UTILITIES (DO NOT duplicate or propose minor variations of any of these):
{json.dumps(inventory, indent=2)}

YOUR MISSION:
Propose EXACTLY 5 brand-new, high-utility browser-local web tools that CANNOT be replaced by a 5-second ChatGPT/Gemini prompt.
Every single proposed tool MUST satisfy AT LEAST TWO of these engineering principles:
1. [Bidirectional Workflow]: Has distinct Submitter/Candidate pre-audit mode AND Evaluator/Reviewer verification or redaction mode toggled in the UI.
2. [1:N Multi-Data Batch Analysis]: Accepts multiple inputs simultaneously (e.g., 1 policy/rubric/spec + N candidate documents, logs, clauses, or datasets) and outputs a sortable structured scoring matrix, highlight diff, or gap table.
3. [100% Client-Side Local Processing]: Handles sensitive PII, NDA documents, FERPA student work, client-side Blob/Canvas/WebAudio/File transforms, or structured JSON/SQL/CSV/Regex sanitization strictly in browser JavaScript with zero server egress ($0 runtime API cost).

STRICT RULES:
- Never propose simple single-input calculators, unit converters, or prose Q&A wrappers.
- All text, categories, and titles must be 100% natural, native-level English.
- Each tool must be implementable as a single self-contained Astro page with pure client-side ES2022 JavaScript (no external backend required).
- Provide rich `specNotes` detailing exact client-side algorithms, regex/scoring heuristics, sample preset data, mode toggles, and TXT/CSV export formats.
- `affiliateCategory` must be strictly one of: "hr", "edtech", "procurement", "dev".
"""

    response = client.models.generate_content(
        model=model,
        contents=prompt,
        config=types.GenerateContentConfig(
            temperature=0.7,
            response_mime_type="application/json",
            response_schema=TrendHunterPlan,
        ),
    )

    in_tok, out_tok = extract_token_counts(response)
    cost = record_usage(
        METRICS_PATH,
        agent_name="1_trend_hunter",
        slug="batch-ideation",
        model=model,
        input_tokens=in_tok,
        output_tokens=out_tok,
        status="success",
        note="Generated 5 utility blueprints",
    )
    print(f"[gemini] Tokens in={in_tok} out={out_tok}, est_cost=${cost:.5f}")

    raw_text = (response.text or "").strip()
    if not raw_text:
        print("[error] Empty JSON response from Gemini.")
        return 1

    parsed = json.loads(raw_text)
    proposed = parsed.get("tools", []) if isinstance(parsed, dict) else []

    queue = load_json_atomic(QUEUE_PATH, {"version": 1, "items": []})
    items = queue.setdefault("items", [])
    max_priority = max([int(it.get("priority", 0)) for it in items] + [0])

    added = 0
    for idea in proposed:
        slug = normalize_slug(str(idea.get("slug", "")))
        title = str(idea.get("title", "")).strip()
        if not slug or not SLUG_RE.match(slug) or not title:
            print(f"[skip] Invalid slug/title: {idea}")
            continue
        if slug in existing_slugs or title.lower() in existing_titles:
            print(f"[skip] Duplicate skipped: {slug}")
            continue

        aff_cat = str(idea.get("affiliateCategory", "dev")).strip().lower()
        if aff_cat not in {"hr", "edtech", "procurement", "dev"}:
            aff_cat = "dev"

        modes = idea.get("modes") or ["Submitter Mode", "Evaluator Mode"]
        if not isinstance(modes, list) or len(modes) < 2:
            modes = ["Submitter Mode", "Evaluator Mode"]

        max_priority += 1
        items.append(
            {
                "slug": slug,
                "title": title,
                "shortDescription": str(idea.get("shortDescription", "")).strip(),
                "description": str(idea.get("description", "")).strip(),
                "category": str(idea.get("category", "Workflow Utilities")).strip(),
                "affiliateCategory": aff_cat,
                "badge": str(idea.get("badge", "Bidirectional + Local")).strip(),
                "modes": [str(m).strip() for m in modes[:3]],
                "workflowType": str(idea.get("workflowType", "Bidirectional Workflow")).strip(),
                "status": "pending",
                "priority": max_priority,
                "source": "trend_hunter",
                "discovered_at": utc_now_iso(),
                "specNotes": str(idea.get("specNotes", "")).strip(),
            }
        )
        existing_slugs.add(slug)
        existing_titles.add(title.lower())
        added += 1
        print(f"[queued] + {slug} ({title})")

    save_json_atomic(QUEUE_PATH, queue)
    print(f"[done] Added {added} unique tools to {QUEUE_PATH}.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
