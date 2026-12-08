#!/usr/bin/env python3
"""
2_builder_qa.py
Autonomous Utility Builder + Mobile Playwright QA + 3-Attempt Self-Healing Loop.

1. Enforces the $70.00/month API hard cap via data/metrics.json.
2. Pops the next `pending` utility from data/queue.json (or `--slug <slug>`).
3. Generates a self-contained Astro page (`src/pages/tools/<slug>.astro`) with:
   - Bidirectional mode toggles ([data-qa-mode-toggle])
   - Pre-loaded English sample dataset + Reset/Clear + Copy + TXT/CSV export
   - Pure client-side ES2022 JS execution (zero backend calls)
   - 750+ word native English documentation + 4 FAQs ([data-qa-guide], [data-qa-faq])
4. Runs `npm run build`, boots `npx astro preview`, and runs Playwright mobile (375x812) QA:
   - Zero console errors / page errors
   - No horizontal overflow (scrollWidth <= innerWidth + 1)
   - Guide word count >= 700 and FAQ count >= 4
   - Primary run + every mode toggle produces valid output without NaN/Infinity/undefined
   - Homepage `/` renders cleanly and links to `/tools/<slug>`
5. On failure, feeds exact error log + current source back to Gemini for up to 3 repair attempts.
"""

import argparse
import json
import os
import re
import signal
import socket
import subprocess
import sys
import time
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

import requests
from google.genai import types
from playwright.sync_api import sync_playwright

from common import (
    METRICS_PATH,
    QUEUE_PATH,
    REPO_ROOT,
    TOOLS_DIR,
    check_budget_cap,
    extract_token_counts,
    get_gemini_client,
    get_model_name,
    increment_tool_outcome,
    load_env_safe,
    load_json_atomic,
    record_usage,
    save_json_atomic,
    utc_now_iso,
)

MAX_REPAIR_ATTEMPTS = 3
BANNED_OUTPUT_RE = re.compile(r"\b(?:NaN|Infinity|undefined)\b|\[object Object\]")


def clean_astro_code(raw_text: str) -> str:
    text = raw_text.strip()
    if text.startswith("```"):
        lines = text.splitlines()
        if lines and lines[0].startswith("```"):
            lines = lines[1:]
        if lines and lines[-1].strip() == "```":
            lines = lines[:-1]
        text = "\n".join(lines).strip()
    idx = text.find("---")
    if idx > 0 and idx < 200:
        text = text[idx:]
    if not text.endswith("\n"):
        text += "\n"
    return text


def static_contract_check(code: str, slug: str) -> List[str]:
    errors: List[str] = []
    if not code.lstrip().startswith("---"):
        errors.append("File must start with Astro frontmatter '---'.")
    if "ToolLayout" not in code or "../../layouts/ToolLayout.astro" not in code:
        errors.append("Missing import of ToolLayout from '../../layouts/ToolLayout.astro'.")
    if "export const toolMeta" not in code:
        errors.append("Missing 'export const toolMeta = { ... }' metadata export for index auto-discovery.")
    if slug not in code:
        errors.append(f"Expected slug '{slug}' inside toolMeta.")
    for marker in ("data-qa-run", "data-qa-results", "data-qa-guide", "data-qa-mode-toggle"):
        if marker not in code:
            errors.append(f"Missing required QA hook attribute '{marker}'.")
    faq_hits = len(re.findall(r"data-qa-faq", code))
    if faq_hits < 4:
        errors.append(f"Found only {faq_hits} 'data-qa-faq' attributes; at least 4 are required.")

    # Validate <script is:inline> contains plain JS without TypeScript syntax or remote fetch
    script_blocks = re.findall(r"<script\b[^>]*is:inline[^>]*>([\s\S]*?)</script>", code, flags=re.IGNORECASE)
    if not script_blocks:
        errors.append("Missing <script is:inline> client-side execution block.")
    for i, script in enumerate(script_blocks):
        if re.search(r"\bas\s+HTML[A-Za-z]*Element\b|\bas\s+unknown\b", script):
            errors.append(f"<script is:inline> #{i+1} contains TypeScript 'as HTML...Element' cast syntax.")
        if re.search(r"^\s*(?:interface|type)\s+[A-Z][A-Za-z0-9_]*\s*[={]", script, flags=re.MULTILINE):
            errors.append(f"<script is:inline> #{i+1} contains TypeScript interface/type declaration.")
        if re.search(r":\s*(?:string|number|boolean)\s*(?:=|;|\)|,)", script):
            errors.append(f"<script is:inline> #{i+1} appears to contain TypeScript parameter/variable type annotations.")
        if re.search(r"\b(?:fetch|XMLHttpRequest)\s*\(", script):
            errors.append(f"<script is:inline> #{i+1} must execute 100% locally without fetch() or XMLHttpRequest.")

    return errors


def find_free_port() -> int:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        s.bind(("127.0.0.1", 0))
        return int(s.getsockname()[1])


def run_build_and_playwright_qa(slug: str) -> Tuple[bool, str, Dict[str, Any]]:
    stats: Dict[str, Any] = {"word_count": 0, "faq_count": 0}
    target_file = TOOLS_DIR / f"{slug}.astro"
    if not target_file.exists():
        return False, f"Tool file does not exist: {target_file}", stats

    code = target_file.read_text(encoding="utf-8")
    static_errs = static_contract_check(code, slug)
    if static_errs:
        return False, "Static contract check failed:\n- " + "\n- ".join(static_errs), stats

    print(f"[build] Running npm run build for {slug}...")
    build_proc = subprocess.run(
        ["npm", "run", "build"],
        cwd=str(REPO_ROOT),
        capture_output=True,
        text=True,
        timeout=120,
    )
    if build_proc.returncode != 0:
        err_tail = (build_proc.stdout + "\n" + build_proc.stderr)[-3500:]
        return False, f"npm run build failed (exit {build_proc.returncode}):\n{err_tail}", stats

    port = find_free_port()
    preview_cmd = ["npx", "astro", "preview", "--host", "127.0.0.1", "--port", str(port)]
    preview_proc = subprocess.Popen(
        preview_cmd,
        cwd=str(REPO_ROOT),
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
        text=True,
        start_new_session=True,
    )

    base_url = f"http://127.0.0.1:{port}"
    tool_url = f"{base_url}/tools/{slug}/"

    try:
        ready = False
        deadline = time.time() + 25.0
        while time.time() < deadline:
            if preview_proc.poll() is not None:
                out = preview_proc.stdout.read() if preview_proc.stdout else ""
                return False, f"astro preview exited prematurely:\n{out[-2000:]}", stats
            try:
                r = requests.get(tool_url, timeout=2)
                if r.status_code == 200:
                    ready = True
                    break
            except Exception:
                pass
            time.sleep(0.4)

        if not ready:
            return False, f"astro preview did not become ready at {tool_url} within 25s.", stats

        print(f"[qa] Running Playwright 375x812 mobile QA against {tool_url}...")
        qa_errors: List[str] = []

        with sync_playwright() as p:
            browser = p.chromium.launch(headless=True)
            context = browser.new_context(viewport={"width": 375, "height": 812})
            page = context.new_page()

            console_errors: List[str] = []
            page_errors: List[str] = []

            def _on_console(msg: Any) -> None:
                if msg.type == "error":
                    txt = msg.text
                    # Ignore remote font fetch glitches if any external CDN flakiness occurs
                    if "fonts.googleapis.com" in txt or "fonts.gstatic.com" in txt:
                        return
                    console_errors.append(txt)

            page.on("console", _on_console)
            page.on("pageerror", lambda err: page_errors.append(str(err)))

            resp = page.goto(tool_url, wait_until="domcontentloaded", timeout=20000)
            page.wait_for_timeout(400)
            if not resp or resp.status != 200:
                qa_errors.append(f"HTTP status {resp.status if resp else 'None'} on {tool_url}")

            # Check horizontal overflow
            dims = page.evaluate(
                "() => ({ scrollWidth: document.documentElement.scrollWidth, innerWidth: window.innerWidth })"
            )
            if dims["scrollWidth"] > dims["innerWidth"] + 1:
                qa_errors.append(
                    f"Initial horizontal overflow on 375px viewport: scrollWidth={dims['scrollWidth']} > innerWidth={dims['innerWidth']}"
                )

            # Check 700+ word educational guide
            guide_loc = page.locator("[data-qa-guide]")
            if guide_loc.count() < 1:
                qa_errors.append("Missing [data-qa-guide] element in rendered DOM.")
            else:
                guide_text = guide_loc.first.inner_text()
                words = [w for w in re.split(r"\s+", guide_text.strip()) if w]
                stats["word_count"] = len(words)
                if len(words) < 700:
                    qa_errors.append(
                        f"Educational guide under [data-qa-guide] has only {len(words)} words (minimum 700 required for AdSense compliance)."
                    )

            # Check 4 FAQs
            faq_count = page.locator("[data-qa-faq]").count()
            stats["faq_count"] = faq_count
            if faq_count < 4:
                qa_errors.append(f"Found {faq_count} [data-qa-faq] items; minimum 4 required.")

            # Check #affiliate-partner exists
            if page.locator("#affiliate-partner").count() < 1:
                qa_errors.append("Missing #affiliate-partner section from ToolLayout.")

            # Technical SEO & Structured Data checks
            canonical_loc = page.locator('link[rel="canonical"]').first
            canonical_href = canonical_loc.get_attribute("href") if canonical_loc.count() > 0 else ""
            if not canonical_href or not canonical_href.endswith(f"/tools/{slug}/"):
                qa_errors.append(
                    f"Canonical link mismatch: expected trailing-slash '/tools/{slug}/', got '{canonical_href}'."
                )

            desc_loc = page.locator('meta[name="description"]').first
            desc_content = (desc_loc.get_attribute("content") if desc_loc.count() > 0 else "") or ""
            if len(desc_content.strip()) < 50:
                qa_errors.append(
                    f"Meta description too short ({len(desc_content.strip())} chars; minimum 50 required)."
                )

            og_img_loc = page.locator('meta[property="og:image"]').first
            og_img_content = (og_img_loc.get_attribute("content") if og_img_loc.count() > 0 else "") or ""
            if not og_img_content.strip():
                qa_errors.append("Missing non-empty meta[property='og:image'] tag.")

            ld_count = page.locator('script[type="application/ld+json"]').count()
            if ld_count < 2:
                qa_errors.append(f"Expected >= 2 JSON-LD structured data scripts, found {ld_count}.")

            # Run primary execution button
            run_btn = page.locator("[data-qa-run]").first
            results_loc = page.locator("[data-qa-results]").first
            if run_btn.count() < 1 or results_loc.count() < 1:
                qa_errors.append("Missing [data-qa-run] button or [data-qa-results] output container.")
            else:
                run_btn.click()
                page.wait_for_timeout(350)
                res_text = results_loc.inner_text().strip()
                if len(res_text) < 40:
                    qa_errors.append(
                        f"After clicking [data-qa-run], [data-qa-results] output is too short ({len(res_text)} chars)."
                    )
                body_text = page.locator("body").inner_text()
                bad_match = BANNED_OUTPUT_RE.search(body_text)
                if bad_match:
                    qa_errors.append(
                        f"Detected banned output artifact '{bad_match.group(0)}' in rendered page text after run."
                    )

                # Test each mode toggle button
                toggles = page.locator("[data-qa-mode-toggle]")
                toggle_count = toggles.count()
                if toggle_count < 1:
                    qa_errors.append("No [data-qa-mode-toggle] buttons found.")
                for idx in range(toggle_count):
                    toggles.nth(idx).click()
                    page.wait_for_timeout(200)
                    run_btn.click()
                    page.wait_for_timeout(300)
                    mode_res = results_loc.inner_text().strip()
                    if len(mode_res) < 40:
                        qa_errors.append(
                            f"Mode toggle #{idx+1} produced too short output ({len(mode_res)} chars)."
                        )
                    mode_body = page.locator("body").inner_text()
                    bad_mode = BANNED_OUTPUT_RE.search(mode_body)
                    if bad_mode:
                        qa_errors.append(
                            f"Mode toggle #{idx+1} rendered banned artifact '{bad_mode.group(0)}'."
                        )
                    mode_dims = page.evaluate(
                        "() => ({ scrollWidth: document.documentElement.scrollWidth, innerWidth: window.innerWidth })"
                    )
                    if mode_dims["scrollWidth"] > mode_dims["innerWidth"] + 1:
                        qa_errors.append(
                            f"Mode toggle #{idx+1} caused horizontal overflow on 375px: scrollWidth={mode_dims['scrollWidth']} > innerWidth={mode_dims['innerWidth']}"
                        )

            # Verify homepage auto-discovery link and mobile layout
            home_resp = page.goto(base_url + "/", wait_until="domcontentloaded", timeout=20000)
            page.wait_for_timeout(300)
            if not home_resp or home_resp.status != 200:
                qa_errors.append(f"Homepage HTTP status {home_resp.status if home_resp else 'None'}")
            else:
                home_dims = page.evaluate(
                    "() => ({ scrollWidth: document.documentElement.scrollWidth, innerWidth: window.innerWidth })"
                )
                if home_dims["scrollWidth"] > home_dims["innerWidth"] + 1:
                    qa_errors.append(
                        f"Homepage horizontal overflow on 375px: scrollWidth={home_dims['scrollWidth']} > innerWidth={home_dims['innerWidth']}"
                    )
                if page.locator(f'a[href*="/tools/{slug}"]').count() < 1:
                    qa_errors.append(f"Homepage index does not contain link to /tools/{slug}.")

            if console_errors:
                qa_errors.append("Console errors detected:\n  - " + "\n  - ".join(console_errors[:10]))
            if page_errors:
                qa_errors.append("Uncaught page errors detected:\n  - " + "\n  - ".join(page_errors[:10]))

            browser.close()

        if qa_errors:
            return False, "Playwright QA failed:\n- " + "\n- ".join(qa_errors), stats
        return True, "All build and Playwright mobile QA checks passed.", stats

    finally:
        try:
            os.killpg(os.getpgid(preview_proc.pid), signal.SIGTERM)
            preview_proc.wait(timeout=5)
        except Exception:
            try:
                os.killpg(os.getpgid(preview_proc.pid), signal.SIGKILL)
            except Exception:
                pass


def build_generation_prompt(item: Dict[str, Any]) -> str:
    slug = item["slug"]
    title = item["title"]
    short_desc = item.get("shortDescription", "")
    description = item.get("description", "")
    category = item.get("category", "Browser Utility")
    aff_cat = item.get("affiliateCategory", "hr")
    badge = item.get("badge", "Bidirectional + Local")
    modes = item.get("modes", ["Mode A", "Mode B"])
    workflow_type = item.get("workflowType", "Bidirectional Local Workflow")
    spec_notes = item.get("specNotes", "")

    return f"""
Generate a complete, production-grade, single-file Astro component for:
Target file path: src/pages/tools/{slug}.astro

TOOL SPECIFICATION:
- slug: "{slug}"
- title: "{title}"
- shortDescription: "{short_desc}"
- description: "{description}"
- category: "{category}"
- affiliateCategory: "{aff_cat}" (MUST be passed to ToolLayout as affiliateCategory="{aff_cat}")
- badge: "{badge}"
- modes: {json.dumps(modes)}
- workflowType: "{workflow_type}"
- specNotes: "{spec_notes}"

STRICT ARCHITECTURAL & QA REQUIREMENTS (MUST ALL BE SATISFIED):
1. Return ONLY raw `.astro` source code starting directly with `---` (NO markdown code fences, NO commentary).
2. Frontmatter must import `ToolLayout` from `../../layouts/ToolLayout.astro`, define `faqItems` (4 rich Q&As as an array of `{{ question, answer }}`), and export `toolMeta` EXACTLY like:
```
export const toolMeta = {{
  slug: '{slug}',
  title: '{title}',
  shortDescription: '{short_desc}',
  category: '{category}',
  badge: '{badge}',
  modes: {json.dumps(modes)},
  workflowType: '{workflow_type}',
  affiliateCategory: '{aff_cat}',
  inputSummary: '<concise 1-line summary of what users paste or upload>',
  outputSummary: '<concise 1-line summary of scores, tables, and exports returned>',
}};
```
Pass `<ToolLayout title={{toolMeta.title}} description={{toolMeta.shortDescription}} category={{toolMeta.category}} slug={{toolMeta.slug}} affiliateCategory="{aff_cat}" faqItems={{faqItems}} isToolPage={{true}} inputGuide="<1 clear sentence describing what to provide>" outputGuide="<1 clear sentence describing exact outputs & exports>" sampleTip="<1 clear sentence explaining the pre-loaded sample & how to replace it>">`.

3. VISUAL & DESIGN SYSTEM:
   - Dark slate aesthetic matching ToolLayout (`#0b0f14` canvas, `#111820` cards, `#17212c` inputs, `#263242` borders, `#e6edf3` primary text, `#94a3b8` secondary text, `#10b981` emerald privacy/pass, `#38bdf8` sky actions, `#f59e0b` amber warnings, `#ef4444` red errors).
   - FORBIDDEN design clichés: NO purple/violet accents, NO glowing neon borders, NO pulsing pills, NO gradient headline text, NO grid background overlays.
   - Beginner-friendly plain English UX:
     - Write clear, non-technical labels and helper text for HR, educators, procurement teams, or applicants. Avoid developer jargon like "air-gapped RAM sandbox" or "deterministic engine" in UI labels.
     - Never force first-time users to manually type cryptic delimiter syntax (`:::`, `===`) if file uploads or "+ Add" buttons can handle multiple documents automatically.
     - For multi-field forms, label each input block clearly with `Required` or `Optional` badges so first-time users know what can be skipped.
   - Mobile-first responsive layout verified at **375px width**: wrap any wide `<pre>` or `<table>` inside `<div class="table-scroll-wrap">` (`overflow-x: auto; max-width: 100%`) and ensure every grid/flex child has `min-w-0` so `scrollWidth <= 375`.

4. INTERACTIVE CLIENT-SIDE ENGINE (`<script is:inline>`):
   - Write **100% plain ES2022 JavaScript** inside `<script is:inline>` wrapped in `(function() {{ ... }})();`.
   - NEVER use TypeScript syntax inside `<script is:inline>` (no `: string`, `: number`, `as HTMLElement`, `interface`, or `type`).
   - NEVER call `fetch()` or `XMLHttpRequest` — 100% of parsing, regex detection, scoring, redaction, highlighting, and CSV/TXT export MUST run strictly in local browser RAM.
   - Pre-load realistic, comprehensive English sample data into the inputs on initial page load AND execute the initial analysis automatically on `DOMContentLoaded` (or immediately in the IIFE) so the workspace looks alive immediately, AND re-run cleanly whenever `[data-qa-run]` is clicked.
   - Include:
     - Mode toggle buttons with attribute `data-qa-mode-toggle` (at least 2 buttons matching the modes in `toolMeta.modes`, updating active UI state, explanatory helper text, and analysis mode).
     - Primary action button with attribute `data-qa-run` (e.g., "Run Local Analysis").
     - `Load Sample` and `Clear` buttons, plus a dashed Drag-and-Drop upload zone (`id="upload-dropzone"`) paired with `<input type="file" accept=".pdf,.docx,.txt,.md,.csv" ... class="sr-only" />`, clearly displaying `Drop PDF, DOCX, or TXT files here, or click to browse` and `Max 2 MB/file · 100% Local`, an adjacent `<div id="upload-status" class="hidden"></div>`, and wired asynchronously via `window.ZeroCloudDocExtractor.bindDropzone(dropzoneEl, fileInputEl, handler)` + `window.ZeroCloudDocExtractor.extractFiles(files, {{ maxFiles: ... }})` + `window.ZeroCloudDocExtractor.renderStatus(statusEl, result)` instead of raw `FileReader` (so PDF, DOCX, drag-and-drop, and 2 MB cost-defense caps work automatically without any server).
     - Results container with attribute `data-qa-results` containing clear summary metrics, highlighted/redacted output or comparison matrix table, Copy Results button (with visual "Copied!" confirmation), Download `.txt` button, and Download `.csv` button using `Blob` + `URL.createObjectURL`.
   - Defensive math & rendering: ALWAYS guard against division by zero (`denom > 0 ? ... : 0`), null/empty inputs, and use an `escapeHtml()` helper before injecting user text into `innerHTML`. Never allow `NaN`, `Infinity`, `undefined`, or `[object Object]` to appear anywhere in the DOM (and do NOT even write those programming token strings in the prose text!).

5. ADSENSE HIGH-VALUE EDITORIAL GUIDE (`<article data-qa-guide class="prose-guide ...">`):
   - Place below the interactive tool inside `<article data-qa-guide class="prose-guide mt-10 rounded-xl border border-[#263242] bg-[#111820] p-6 sm:p-8">`.
   - Write **900 to 1,150 words** (strictly > 750 words!) of authoritative, native-level English technical documentation organized with clear `<h2>` and `<h3>` headings:
     1) **How This Client-Side Engine Works** (concrete explanation of tokenization, regex/heuristic passes, weighting formulas, and browser RAM isolation)
     2) **Step-by-Step Real-World Workflows** (walk through both Mode 1 Submitter/Candidate and Mode 2 Evaluator/Batch workflows with realistic scenarios)
     3) **Scoring Methodology & Compliance Edge Cases** (include a crisp comparison table wrapped in `.table-scroll-wrap` and practical limitations/human-review guidance)
     4) **Frequently Asked Questions** containing **4 separate `<details data-qa-faq ...>` elements** (put `data-qa-faq` on EACH of the 4 `<details>` blocks, NOT on a single parent wrapper), matching the exact 4 `faqItems` passed to `ToolLayout` for JSON-LD schema!

Remember: Output ONLY the complete, valid `.astro` file starting with `---`.
"""


def build_repair_prompt(item: Dict[str, Any], current_code: str, error_log: str, attempt: int) -> str:
    return f"""
You are fixing a failed build or Playwright mobile QA check (Self-Healing Attempt {attempt} of {MAX_REPAIR_ATTEMPTS}) for `src/pages/tools/{item['slug']}.astro`.

ERROR LOG FROM BUILD / PLAYWRIGHT QA:
```
{error_log}
```

TOOL REQUIREMENTS SUMMARY:
- slug: {item['slug']}
- title: {item['title']}
- affiliateCategory: {item.get('affiliateCategory', 'hr')}
- Must start with `---`, import `ToolLayout` from `../../layouts/ToolLayout.astro`, export `toolMeta`, have `[data-qa-mode-toggle]`, `[data-qa-run]`, `[data-qa-results]`, `[data-qa-guide]` (>= 750 English words), and >= 4 `[data-qa-faq]` items.
- `<script is:inline>` must be pure ES2022 JavaScript (ZERO TypeScript annotations or casts, ZERO `fetch()`).
- Zero horizontal overflow at 375px width (`scrollWidth <= 375`; wrap wide tables/pre in `<div class="table-scroll-wrap">`, use `min-w-0` and `break-words`).
- Never render `NaN`, `Infinity`, `undefined`, or `[object Object]` anywhere in the DOM or guide text.

CURRENT `.astro` FILE CONTENT:
```astro
{current_code}
```

Fix EVERY issue listed in the error log while keeping all required features, bidirectional modes, sample data, exports, and 750+ word guide intact.
Output ONLY the full corrected `.astro` file starting directly with `---` (no markdown fences).
"""


def select_target_item(queue: Dict[str, Any], requested_slug: Optional[str]) -> Optional[Dict[str, Any]]:
    items = queue.get("items", [])
    if requested_slug:
        for it in items:
            if it.get("slug") == requested_slug:
                return it
        return None
    pending = [it for it in items if it.get("status") == "pending"]
    pending.sort(key=lambda x: int(x.get("priority", 9999)))
    return pending[0] if pending else None


def main() -> int:
    parser = argparse.ArgumentParser(description="Build and QA-verify one queued utility.")
    parser.add_argument("--slug", help="Specific tool slug from data/queue.json to build", default=None)
    parser.add_argument(
        "--qa-only",
        action="store_true",
        help="Skip Gemini API generation and run build + Playwright QA on an existing .astro file",
    )
    args = parser.parse_args()

    load_env_safe()
    queue = load_json_atomic(QUEUE_PATH, {"version": 1, "items": []})
    item = select_target_item(queue, args.slug)

    if args.qa_only:
        if not item and not args.slug:
            print("[error] --qa-only requires --slug or a pending item in data/queue.json.")
            return 1
        slug = item["slug"] if item else args.slug
        print(f"[qa-only] Running build + Playwright QA directly on '{slug}'...")
        passed, log_msg, stats = run_build_and_playwright_qa(slug)
        if passed:
            print(
                f"[PASS] '{slug}' verified in QA-only mode! "
                f"(Guide words={stats.get('word_count')}, FAQs={stats.get('faq_count')})"
            )
            if item is not None:
                was_completed = item.get("status") == "completed"
                item["status"] = "completed"
                item["completed_at"] = utc_now_iso()
                item["attempts"] = 1
                item["word_count"] = stats.get("word_count", 0)
                item["faq_count"] = stats.get("faq_count", 0)
                item["build_mode"] = "direct_qa_verified"
                item.pop("last_error", None)
                save_json_atomic(QUEUE_PATH, queue)
                if not was_completed:
                    increment_tool_outcome(METRICS_PATH, built=True)
            return 0
        print(f"[FAIL] '{slug}' QA-only check failed:\n{log_msg}")
        return 1

    # Step 1: Hard Budget Cap check BEFORE touching Gemini API
    allowed, current_cost, cap_usd = check_budget_cap(METRICS_PATH)
    print(f"[budget] Monthly Gemini API spend: ${current_cost:.4f} / ${cap_usd:.2f} cap")
    if not allowed:
        print(f"[STOP] Monthly budget cap (${cap_usd:.2f}) reached or exceeded. Halting immediately.")
        return 2

    if not item:
        print("[done] No pending tools found in data/queue.json.")
        return 0

    slug = item["slug"]
    target_path = TOOLS_DIR / f"{slug}.astro"
    TOOLS_DIR.mkdir(parents=True, exist_ok=True)
    print(f"[target] Building '{slug}' ({item['title']}) -> {target_path}")

    client = get_gemini_client()
    model = get_model_name()

    # Initial generation
    gen_prompt = build_generation_prompt(item)
    print(f"[gemini] Generating initial Astro component via {model}...")
    resp = client.models.generate_content(
        model=model,
        contents=gen_prompt,
        config=types.GenerateContentConfig(temperature=0.4),
    )
    in_tok, out_tok = extract_token_counts(resp)
    cost = record_usage(
        METRICS_PATH,
        agent_name="2_builder_qa",
        slug=slug,
        model=model,
        input_tokens=in_tok,
        output_tokens=out_tok,
        status="initial_gen",
        note="Initial component generation",
    )
    print(f"[gemini] Initial gen tokens in={in_tok} out={out_tok}, est_cost=${cost:.5f}")

    code = clean_astro_code(resp.text or "")
    target_path.write_text(code, encoding="utf-8")

    # Build + QA + up to 3 self-healing repairs
    passed, log_msg, stats = run_build_and_playwright_qa(slug)
    total_attempts = 1

    for repair_idx in range(1, MAX_REPAIR_ATTEMPTS + 1):
        if passed:
            break
        print(f"[qa-fail] Initial/previous attempt failed:\n{log_msg}")

        allowed, current_cost, cap_usd = check_budget_cap(METRICS_PATH)
        if not allowed:
            print(f"[STOP] Monthly budget cap (${cap_usd:.2f}) reached during self-healing loop.")
            if target_path.exists():
                target_path.unlink()
            item["status"] = "failed"
            item["last_error"] = f"Budget cap reached during repair: {log_msg[:500]}"
            item["updated_at"] = utc_now_iso()
            save_json_atomic(QUEUE_PATH, queue)
            increment_tool_outcome(METRICS_PATH, failed=True)
            return 2

        print(f"[self-heal] Sending failure logs back to {model} (repair {repair_idx}/{MAX_REPAIR_ATTEMPTS})...")
        repair_prompt = build_repair_prompt(item, code, log_msg, repair_idx)
        rep_resp = client.models.generate_content(
            model=model,
            contents=repair_prompt,
            config=types.GenerateContentConfig(temperature=0.25),
        )
        r_in, r_out = extract_token_counts(rep_resp)
        r_cost = record_usage(
            METRICS_PATH,
            agent_name="2_builder_qa",
            slug=slug,
            model=model,
            input_tokens=r_in,
            output_tokens=r_out,
            status=f"repair_{repair_idx}",
            note=log_msg[:180],
        )
        print(f"[gemini] Repair #{repair_idx} tokens in={r_in} out={r_out}, est_cost=${r_cost:.5f}")

        code = clean_astro_code(rep_resp.text or "")
        target_path.write_text(code, encoding="utf-8")
        total_attempts += 1
        passed, log_msg, stats = run_build_and_playwright_qa(slug)

    if passed:
        print(
            f"[PASS] '{slug}' verified in {total_attempts} pass(es)! "
            f"(Guide words={stats.get('word_count')}, FAQs={stats.get('faq_count')})"
        )
        item["status"] = "completed"
        item["completed_at"] = utc_now_iso()
        item["attempts"] = total_attempts
        item["word_count"] = stats.get("word_count", 0)
        item["faq_count"] = stats.get("faq_count", 0)
        item.pop("last_error", None)
        save_json_atomic(QUEUE_PATH, queue)
        increment_tool_outcome(METRICS_PATH, built=True)
        return 0

    print(f"[FAIL] '{slug}' failed after {MAX_REPAIR_ATTEMPTS} self-healing attempts. Removing broken file.")
    if target_path.exists():
        target_path.unlink()
    item["status"] = "failed"
    item["failed_at"] = utc_now_iso()
    item["attempts"] = total_attempts
    item["last_error"] = log_msg[:1500]
    save_json_atomic(QUEUE_PATH, queue)
    increment_tool_outcome(METRICS_PATH, failed=True)
    return 1


if __name__ == "__main__":
    sys.exit(main())
