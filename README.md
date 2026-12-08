# ZeroCloud Global Utility Factory

Autonomous privacy-first web utility pipeline built on **Astro 7 + Tailwind CSS v4**, **Python 3 + Gemini (`gemini-2.5-flash`)**, **Playwright Mobile QA (`375x812`)**, and **Cloudflare Workers Static Assets** within a strict `\$70/month` API hard cap.

- **Live Production Site:** https://global-utility-factory.lemonsnack.workers.dev
- **Tool #1 (Blind Compliance & Batch Redactor):** https://global-utility-factory.lemonsnack.workers.dev/tools/blind-document-compliance-checker-redactor
- **Tool #2 (Dual-Mode Interview Defense & Rubric):** https://global-utility-factory.lemonsnack.workers.dev/tools/dual-mode-interview-defense-generator
- **Tool #3 (1:N Batch Candidate & Essay Matrix):** https://global-utility-factory.lemonsnack.workers.dev/tools/batch-candidate-rubric-matrix

Every published utility satisfies at least two core engineering principles:
- **100% Client-Side Privacy-First Execution:** Zero document uploads; all PII redaction, claim auditing, and 1:N rubric scoring run locally in browser RAM.
- **Bidirectional Workflows:** Submitter/Candidate pre-checks paired with Evaluator/Panel batch redaction and scoring rubrics.
- **1:N Multi-Document Comparison:** Side-by-side scoring matrices across up to 10 submissions with `.txt`/`.csv` Blob exports and 700+ word English educational guides + 4 FAQs.

---

## Primary Setup: Zero-Terminal GitHub Actions (Recommended, 1 Minute)

Cloudflare Workers automatically builds and deploys on every push to `main` via [`wrangler.jsonc`](wrangler.jsonc). To enable the 24/7 autonomous factory (`03:00` & `15:00` KST) with zero server maintenance:

1. Open **GitHub Repository -> Settings -> Secrets and variables -> Actions**.
2. Click **New repository secret**:
   - **Name:** `GEMINI_API_KEY`
   - **Secret:** Your Google AI Studio Gemini API key
3. *(Optional)* Add `DEVTO_API_KEY` (private drafts only), `DISCORD_WEBHOOK_URL`, or `TELEGRAM_BOT_TOKEN` + `TELEGRAM_CHAT_ID`.
4. Test immediately from **Actions -> ZeroCloud Autonomous Utility Factory -> Run workflow**.

---

## Alternative Setup: Oracle Cloud Free Tier VM

If you later want a dedicated always-on server (for example, to host an optional rate-limited API proxy alongside this static frontend):

```bash
git clone https://github.com/lemonsnack-rgb/global-utility-factory.git
cd global-utility-factory
bash scripts/oracle_onboard.sh
```

---

## Human-in-the-Loop Safety Gates
The autonomous factory automatically pauses or holds actions requiring human approval:
1. Payments, domain purchases, paid plan upgrades, or billing cap changes
2. Account login, 2FA, password prompts, or CAPTCHAs
3. Tax forms (`W-8BEN`) and payout banking setup
4. Final **Publish / Post** clicks on Dev.to, Reddit, or Hacker News (`3_post_deploy_ops.py` only generates private drafts / local markdown under `docs/launch-drafts/`)
