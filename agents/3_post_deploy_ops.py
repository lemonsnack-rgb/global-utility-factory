#!/usr/bin/env python3
"""
3_post_deploy_ops.py
Post-deploy autonomous operations agent:
1. IndexNow instant search indexing ping (when siteUrlConfirmed + public/<key>.txt exist).
2. Gate #4 safe launch draft generation (docs/launch-drafts/auto-<slug>.md) + optional
   Dev.to private draft upload (published=False strictly hardcoded; never auto-publishes).
3. Generates docs/launch-drafts/LATEST_DIGEST.md and optionally notifies Discord / Telegram
   with live URLs, draft file paths, and current month Gemini API spend.
"""

import argparse
import os
import sys
from pathlib import Path
from typing import Any, Dict, List
from urllib.parse import urlparse

import requests

from common import (
    METRICS_PATH,
    QUEUE_PATH,
    REPO_ROOT,
    check_budget_cap,
    load_env_safe,
    load_json_atomic,
    save_json_atomic,
    utc_now_iso,
)

SITE_CONFIG_PATH = REPO_ROOT / "site.config.json"
OPS_STATE_PATH = REPO_ROOT / "data" / "ops_state.json"
DRAFTS_DIR = REPO_ROOT / "docs" / "launch-drafts"
PUBLIC_DIR = REPO_ROOT / "public"
DEFAULT_PLACEHOLDER = "https://global-utility-factory.pages.dev"


def resolve_site_settings() -> Dict[str, Any]:
    cfg = load_json_atomic(
        SITE_CONFIG_PATH,
        {"siteUrl": DEFAULT_PLACEHOLDER, "siteUrlConfirmed": False, "indexNowKey": ""},
    )
    env_url = os.environ.get("SITE_URL", "").strip().rstrip("/")
    cfg_url = str(cfg.get("siteUrl", DEFAULT_PLACEHOLDER)).strip().rstrip("/")
    confirmed = bool(cfg.get("siteUrlConfirmed", False))
    if confirmed and cfg_url and (not env_url or env_url == DEFAULT_PLACEHOLDER):
        active_url = cfg_url
    else:
        active_url = env_url if env_url else (cfg_url or DEFAULT_PLACEHOLDER)
    if env_url and env_url != DEFAULT_PLACEHOLDER:
        confirmed = True
    return {
        "siteUrl": active_url,
        "siteUrlConfirmed": confirmed,
        "indexNowKey": str(cfg.get("indexNowKey", "")).strip(),
    }


def pick_subreddit(affiliate_cat: str) -> str:
    return {
        "hr": "r/recruiting",
        "edtech": "r/Professors",
        "procurement": "r/procurement",
        "dev": "r/SideProject",
    }.get(affiliate_cat, "r/SideProject")


def render_tool_draft_markdown(item: Dict[str, Any], site_url: str) -> str:
    slug = item["slug"]
    title = item.get("title", slug)
    short_desc = item.get("shortDescription", "")
    description = item.get("description", short_desc)
    modes = item.get("modes", ["Submitter Mode", "Evaluator Mode"])
    aff_cat = item.get("affiliateCategory", "dev")
    subreddit = pick_subreddit(aff_cat)
    tool_url = f"{site_url}/tools/{slug}/"

    modes_bullets = "\n".join(f"- **{m}**" for m in modes)
    return f"""---
title: "{title} — Free 100% Client-Side Browser Utility"
published: false
description: "{short_desc}"
tags: webdev, privacy, productivity, javascript
canonical_url: {tool_url}
---

> **HUMAN-IN-THE-LOOP GATE #4:** Generated automatically for review. Never auto-published. Confirm live URL `{tool_url}` before publishing.

## Dev.to Article Draft (`published: false`)

Many teams avoid pasting sensitive resumes, academic drafts, or internal proposals into external SaaS apps because of GDPR, FERPA, and NDA exposure. We built **{title}** so the entire workflow executes strictly inside local browser RAM with zero server uploads.

### Live Tool
- **Direct Utility:** {tool_url}
- **Zero-Upload Guarantee:** All regex inspection, scoring, and CSV/TXT Blob exports run locally in your browser.

### Supported Bidirectional / Batch Modes
{modes_bullets}

### What It Solves
{description}

Feedback on additional local heuristics or export formats is welcome in the comments!

---

## Reddit Draft (`{subreddit}`)

**Title:**
Free zero-upload browser tool: {title}

**Body:**
Sharing a privacy-first client-side web utility we built for teams that need structured local analysis without uploading sensitive documents to external servers:

**{title}**
{tool_url}

- Runs 100% in local browser RAM (no login, no file uploads)
- Workflow modes: {", ".join(modes)}
- Built-in `.txt` and `.csv` local export

{short_desc}

Would appreciate practical feedback on edge cases or additional scoring/redaction formats!
"""


def ping_indexnow(site_url: str, key: str, slug: str) -> tuple[bool, str]:
    parsed = urlparse(site_url)
    host = parsed.netloc
    key_location = f"{site_url}/{key}.txt"
    payload = {
        "host": host,
        "key": key,
        "keyLocation": key_location,
        "urlList": [
            f"{site_url}/tools/{slug}/",
            f"{site_url}/",
            f"{site_url}/sitemap-index.xml",
        ],
    }
    try:
        resp = requests.post("https://api.indexnow.org/indexnow", json=payload, timeout=12)
        if resp.status_code in (200, 202):
            return True, f"HTTP {resp.status_code}"
        return False, f"HTTP {resp.status_code}: {resp.text[:160]}"
    except Exception as exc:
        return False, str(exc)


def create_devto_private_draft(item: Dict[str, Any], site_url: str, api_key: str) -> tuple[bool, str]:
    slug = item["slug"]
    title = f"{item.get('title', slug)} — Free Zero-Upload Browser Tool"
    tool_url = f"{site_url}/tools/{slug}/"
    modes = item.get("modes", [])
    body_md = (
        f"{item.get('description', item.get('shortDescription', ''))}\n\n"
        f"### Interactive Local Modes\n"
        + "\n".join(f"- **{m}**" for m in modes)
        + f"\n\n### Try Locally (Zero Uploads)\n{tool_url}\n"
    )
    payload = {
        "article": {
            "title": title,
            "published": False,  # Strictly private draft — Gate #4 human approval required
            "body_markdown": body_md,
            "tags": ["webdev", "privacy", "productivity", "javascript"],
            "canonical_url": tool_url,
        }
    }
    try:
        resp = requests.post(
            "https://dev.to/api/articles",
            headers={"api-key": api_key, "Content-Type": "application/json"},
            json=payload,
            timeout=15,
        )
        if resp.status_code in (200, 201):
            data = resp.json()
            return True, str(data.get("id", "created"))
        return False, f"HTTP {resp.status_code}: {resp.text[:160]}"
    except Exception as exc:
        return False, str(exc)


def send_notifications(message: str) -> List[str]:
    sent_channels: List[str] = []
    discord_url = os.environ.get("DISCORD_WEBHOOK_URL", "").strip()
    if discord_url:
        try:
            r = requests.post(discord_url, json={"content": message[:1900]}, timeout=10)
            if r.status_code < 300:
                sent_channels.append("discord")
            else:
                print(f"[warn] Discord webhook HTTP {r.status_code}")
        except Exception as exc:
            print(f"[warn] Discord webhook error: {exc}")

    tg_token = os.environ.get("TELEGRAM_BOT_TOKEN", "").strip()
    tg_chat = os.environ.get("TELEGRAM_CHAT_ID", "").strip()
    if tg_token and tg_chat:
        try:
            r = requests.post(
                f"https://api.telegram.org/bot{tg_token}/sendMessage",
                json={"chat_id": tg_chat, "text": message[:3900], "disable_web_page_preview": True},
                timeout=10,
            )
            if r.status_code < 300:
                sent_channels.append("telegram")
            else:
                print(f"[warn] Telegram API HTTP {r.status_code}")
        except Exception as exc:
            print(f"[warn] Telegram notify error: {exc}")

    return sent_channels


def main() -> int:
    parser = argparse.ArgumentParser(description="Post-deploy IndexNow, Gate #4 drafts, and operator digest.")
    parser.add_argument("--dry-run", action="store_true", help="Do not send network pings or webhooks")
    parser.add_argument("--slug", default=None, help="Process only a specific completed tool slug")
    args = parser.parse_args()

    load_env_safe()
    site_cfg = resolve_site_settings()
    site_url = site_cfg["siteUrl"]
    site_confirmed = site_cfg["siteUrlConfirmed"]
    indexnow_key = site_cfg["indexNowKey"]

    queue = load_json_atomic(QUEUE_PATH, {"version": 1, "items": []})
    ops_state = load_json_atomic(OPS_STATE_PATH, {"tools": {}})
    tools_state = ops_state.setdefault("tools", {})

    completed_items = [
        it
        for it in queue.get("items", [])
        if it.get("status") == "completed" and (not args.slug or it.get("slug") == args.slug)
    ]

    DRAFTS_DIR.mkdir(parents=True, exist_ok=True)
    devto_api_key = os.environ.get("DEVTO_API_KEY", "").strip()
    newly_notifiable: List[str] = []

    for item in completed_items:
        slug = item["slug"]
        t_state = tools_state.setdefault(slug, {})

        # 1. Generate per-tool Gate #4 draft locally
        draft_path = DRAFTS_DIR / f"auto-{slug}.md"
        if not draft_path.exists():
            draft_path.write_text(render_tool_draft_markdown(item, site_url), encoding="utf-8")
            t_state["draft_generated_at"] = utc_now_iso()
            print(f"[draft] Created {draft_path.name}")

        # 2. IndexNow auto-ping (only when confirmed domain + key file exist + not dry-run)
        key_file = PUBLIC_DIR / f"{indexnow_key}.txt" if indexnow_key else None
        if (
            not args.dry_run
            and site_confirmed
            and indexnow_key
            and key_file is not None
            and key_file.exists()
            and not t_state.get("indexnow_pinged_at")
        ):
            ok, info = ping_indexnow(site_url, indexnow_key, slug)
            if ok:
                t_state["indexnow_pinged_at"] = utc_now_iso()
                t_state["indexnow_status"] = info
                print(f"[indexnow] Pinged {slug} ({info})")
            else:
                t_state["indexnow_last_error"] = info
                print(f"[warn] IndexNow ping failed for {slug}: {info}")

        # 3. Optional Dev.to private draft upload (strictly published=False)
        if not args.dry_run and devto_api_key and not t_state.get("devto_draft_id"):
            ok, info = create_devto_private_draft(item, site_url, devto_api_key)
            if ok:
                t_state["devto_draft_id"] = info
                print(f"[devto] Created private draft (published=false) id={info} for {slug}")
            else:
                t_state["devto_last_error"] = info
                print(f"[warn] Dev.to private draft failed for {slug}: {info}")

        if not t_state.get("notified_at"):
            newly_notifiable.append(slug)

    _, current_cost, cap_usd = check_budget_cap(METRICS_PATH)

    digest_lines = [
        "# ZeroCloud Factory — Operations & Approval Digest",
        "",
        f"- **Updated (UTC):** {utc_now_iso()}",
        f"- **Site URL:** `{site_url}` (`confirmed={site_confirmed}`)",
        f"- **Monthly Gemini Spend:** `${current_cost:.4f} / ${cap_usd:.2f}`",
        f"- **Completed Tools:** {len(completed_items)}",
        "",
        "| Slug | Guide Words | FAQs | IndexNow | Gate #4 Draft | Live/Expected URL |",
        "| --- | --- | --- | --- | --- | --- |",
    ]
    for item in completed_items:
        s = item["slug"]
        ts = tools_state.get(s, {})
        idx_stat = ts.get("indexnow_pinged_at", "pending-url-confirm" if not site_confirmed else "pending")
        draft_stat = f"`auto-{s}.md`"
        if ts.get("devto_draft_id"):
            draft_stat += f" (Dev.to draft #{ts['devto_draft_id']})"
        digest_lines.append(
            f"| `{s}` | {item.get('word_count', '-')} | {item.get('faq_count', '-')} | {idx_stat} | {draft_stat} | {site_url}/tools/{s}/ |"
        )

    digest_path = DRAFTS_DIR / "LATEST_DIGEST.md"
    digest_path.write_text("\n".join(digest_lines) + "\n", encoding="utf-8")
    print(f"[digest] Wrote {digest_path}")

    if not args.dry_run and newly_notifiable:
        alert_msg = (
            f"ZeroCloud Factory Update ({utc_now_iso()})\n"
            f"Site: {site_url}\n"
            f"Monthly API Spend: ${current_cost:.4f} / ${cap_usd:.2f}\n"
            f"New QA-verified tools ready for Gate #4 review:\n"
            + "\n".join(f"- {site_url}/tools/{s}/ (draft: docs/launch-drafts/auto-{s}.md)" for s in newly_notifiable)
        )
        channels = send_notifications(alert_msg)
        if channels:
            now_iso = utc_now_iso()
            for s in newly_notifiable:
                tools_state[s]["notified_at"] = now_iso
            print(f"[notify] Sent alerts via: {', '.join(channels)}")

    save_json_atomic(OPS_STATE_PATH, ops_state)
    return 0


if __name__ == "__main__":
    sys.exit(main())
