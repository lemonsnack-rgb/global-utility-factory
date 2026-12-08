#!/usr/bin/env python3
"""
sync_site_url.py
Synchronizes the confirmed production SITE_URL across:
- site.config.json (used by astro.config.mjs -> sitemap + canonical URLs + robots.txt)
- public/<indexNowKey>.txt (IndexNow host ownership verification file)
- docs/launch-drafts/*.md (replaces placeholder URL with confirmed domain)
"""

import argparse
import os
import re
import secrets
import sys
from pathlib import Path
from urllib.parse import urlparse

from common import REPO_ROOT, load_env_safe, load_json_atomic, save_json_atomic

SITE_CONFIG_PATH = REPO_ROOT / "site.config.json"
DRAFTS_DIR = REPO_ROOT / "docs" / "launch-drafts"
PUBLIC_DIR = REPO_ROOT / "public"
DEFAULT_PLACEHOLDER = "https://global-utility-factory.pages.dev"


def validate_url(raw_url: str) -> str:
    url = raw_url.strip().rstrip("/")
    parsed = urlparse(url)
    if parsed.scheme not in {"http", "https"} or not parsed.netloc:
        raise ValueError(f"Invalid SITE_URL '{raw_url}'. Expected format like https://example.pages.dev")
    return url


def main() -> int:
    parser = argparse.ArgumentParser(description="Synchronize confirmed production URL and IndexNow key.")
    parser.add_argument("--url", help="Confirmed production URL (e.g. https://my-site.pages.dev)", default=None)
    parser.add_argument(
        "--generate-indexnow-key",
        action="store_true",
        help="Generate a 32-char hex IndexNow key and write public/<key>.txt if missing",
    )
    args = parser.parse_args()

    load_env_safe()
    cfg = load_json_atomic(
        SITE_CONFIG_PATH,
        {
            "siteUrl": DEFAULT_PLACEHOLDER,
            "siteUrlConfirmed": False,
            "indexNowKey": "",
        },
    )

    raw_url = args.url or os.environ.get("SITE_URL", "")
    if not raw_url.strip():
        print("[error] No --url provided and SITE_URL env is empty.")
        return 1

    clean_url = validate_url(raw_url)
    old_url = str(cfg.get("siteUrl", DEFAULT_PLACEHOLDER)).rstrip("/")

    cfg["siteUrl"] = clean_url
    cfg["siteUrlConfirmed"] = True

    key = str(cfg.get("indexNowKey", "")).strip()
    if args.generate_indexnow_key or key:
        if not key or not re.fullmatch(r"[a-f0-9]{16,64}", key):
            key = secrets.token_hex(16)
        cfg["indexNowKey"] = key
        PUBLIC_DIR.mkdir(parents=True, exist_ok=True)
        key_file = PUBLIC_DIR / f"{key}.txt"
        key_file.write_text(f"{key}\n", encoding="utf-8")
        print(f"[indexnow] Key file ready: {key_file}")

    save_json_atomic(SITE_CONFIG_PATH, cfg)
    print(f"[sync] Updated {SITE_CONFIG_PATH}: siteUrl={clean_url} (confirmed=True)")

    # Sync URL references across launch draft markdown files
    if DRAFTS_DIR.exists():
        updated_files = 0
        for md_path in sorted(DRAFTS_DIR.glob("*.md")):
            text = md_path.read_text(encoding="utf-8")
            new_text = text.replace(DEFAULT_PLACEHOLDER, clean_url)
            if old_url and old_url != clean_url:
                new_text = new_text.replace(old_url, clean_url)
            if new_text != text:
                md_path.write_text(new_text, encoding="utf-8")
                updated_files += 1
        print(f"[sync] Updated URLs in {updated_files} draft markdown file(s).")

    return 0


if __name__ == "__main__":
    sys.exit(main())
