# ZeroCloud Global Utility Factory

Autonomous privacy-first web utility pipeline built on **Astro 7 + Tailwind CSS v4**, **Python 3 + Gemini (`gemini-2.5-flash`)**, **Playwright Mobile QA (`375x812`)**, and **Cloudflare Pages** within a strict `\$70/month` API hard cap.

Every published utility satisfies at least two core principles:
- **100% Client-Side Privacy-First Execution:** Zero document uploads; all PII redaction, claim auditing, and 1:N rubric scoring run locally in browser RAM.
- **Bidirectional Workflows:** Submitter/Candidate pre-checks paired with Evaluator/Panel batch redaction and scoring rubrics.
- **1:N Multi-Document Comparison:** Side-by-side scoring matrices across up to 10 submissions with `.txt`/`.csv` Blob exports and 700+ word English educational guides + 4 FAQs.

---

## 10-Minute Unattended Launch Setup

### Step 1: Connect Cloudflare Pages (1-Time, 2 Minutes)
1. Sign in to [Cloudflare Dashboard](https://dash.cloudflare.com) -> **Workers & Pages -> Create -> Pages -> Connect to Git**.
2. Select `lemonsnack-rgb/global-utility-factory` (`main` branch).
3. Configure:
   - **Framework preset:** `Astro`
   - **Build command:** `npm run build`
   - **Build output directory:** `dist`
4. Deploy and copy your assigned `https://<project>.pages.dev` (or custom domain) URL.

### Step 2: Bootstrap Oracle Cloud Free Tier VM (1-Time, 8 Minutes)
SSH into your Oracle Cloud Ubuntu instance and run:

```bash
git clone https://github.com/lemonsnack-rgb/global-utility-factory.git
cd global-utility-factory
bash scripts/oracle_onboard.sh
```

The wizard automatically:
1. Creates a `4GB /swapfile` on 1GB RAM (`AMD E2.1.Micro`) instances.
2. Installs Node 20+, Python `venv`, and Playwright Chromium.
3. Generates a GitHub SSH Deploy Key (`~/.ssh/zerocloud_factory_ed25519`) for passwordless `git push`.
4. Securely records `GEMINI_API_KEY`, confirmed `SITE_URL`, and optional notification keys into `.env` (`chmod 600`).
5. Generates an IndexNow ownership key (`public/<key>.txt`) and synchronizes `site.config.json`, `robots.txt`, `sitemap-index.xml`, and Gate #4 drafts.
6. Registers `0 3,15 * * *` cron execution (`run_factory.sh >> factory.log`).

Paste the printed SSH public key into `Settings -> Deploy keys` (**Allow write access**) on GitHub, and run `git push -u origin main`.

---

## Human-in-the-Loop Safety Gates
The autonomous factory automatically pauses or holds actions requiring human approval:
1. Payments, domain purchases, paid plan upgrades, or billing cap changes
2. Account login, 2FA, password prompts, or CAPTCHAs
3. Tax forms (`W-8BEN`) and payout banking setup
4. Final **Publish / Post** clicks on Dev.to, Reddit, or Hacker News (`3_post_deploy_ops.py` only generates private drafts / local markdown under `docs/launch-drafts/`)
