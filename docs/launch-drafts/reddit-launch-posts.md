# Reddit Launch Drafts (HUMAN-IN-THE-LOOP GATE #4 — DO NOT PUBLISH WITHOUT USER APPROVAL)

> Confirm the final live Cloudflare Pages domain before clicking **Post** on any subreddit, and review each subreddit's self-promotion rules at submission time.

---

## 1. r/recruiting

**Title:**
Free 100% browser-local tool to batch-redact candidate PII (names, schools, grad years) and score resumes 1:N without uploading PDFs/text to AI clouds

**Body:**
Sharing a free privacy-first utility we built for recruiting teams running blind screening or shortlisting across multiple resumes without pushing candidate PII into external LLM APIs or paid enterprise ATS add-ons.

Everything executes strictly inside browser RAM (zero server uploads, no account wall):

1. **Blind Document Compliance Checker & Batch PII Redactor**
   `https://global-utility-factory.lemonsnack.workers.dev/tools/blind-document-compliance-checker-redactor`
   - **Evaluator Batch Mode:** Paste multiple resumes separated by `---` (or drop multiple `.txt`/`.md` files). It assigns opaque IDs (`CAND-001`, `CAND-002`, ...), strips names, emails, phones, street addresses, LinkedIn/GitHub URLs, university names, graduation years (age proxies), and pronouns/DOB tags into `[REDACTED]`, keeps a local-only coordinator mapping table, and exports clean `.txt` packets + `.csv` audit logs.
   - **Submitter Pre-Check Mode:** Highlights leaks inline and gives a 0–100 Blind Compliance Score.

2. **1:N Batch Candidate & Rubric Comparison Matrix**
   `https://global-utility-factory.lemonsnack.workers.dev/tools/batch-candidate-rubric-matrix`
   - Paste 1 job description with weighted keyword clusters + mandatory knockout terms and compare **up to 10 candidate resumes side-by-side** in a sortable matrix table (showing Weighted Score, Knockout PASS/FAIL, and whether any PII leaks remain unredacted) with `.csv` export.

Because regex/lexical matching can miss unusual proper nouns or non-standard abbreviations, we always recommend a quick human scan of the preview before forwarding packets to hiring managers. Would love feedback from recruiters on additional PII or ATS export formats you'd find useful!

---

## 2. r/jobs

**Title:**
Built a free zero-upload browser checker to audit your resume for blind-hiring PII leaks AND flag unquantified bullet points with STAR interview follow-ups

**Body:**
If you're applying to organizations using blind screening—or preparing for interviews where panels grill every vague bullet point on your resume—we built two free client-side tools that run 100% inside your browser (nothing is uploaded or stored):

1. **Blind Compliance Pre-Check Mode:**
   `https://global-utility-factory.lemonsnack.workers.dev/tools/blind-document-compliance-checker-redactor`
   - Checks your resume or fellowship submission for items that violate blind-submission rules or trigger unconscious age/pedigree bias (names, emails, phones, addresses, universities, graduation years, pronouns, profile links) and lets you download a clean `[REDACTED]` `.txt` version.

2. **Dual-Mode Interview Defense Generator (Candidate Mode):**
   `https://global-utility-factory.lemonsnack.workers.dev/tools/dual-mode-interview-defense-generator`
   - Locally audits your resume bullets for missing baseline metrics, passive phrasing (`was responsible for`, `helped with`), vague buzzwords, and unsupported superlatives—then generates the tough follow-up questions interviewers are likely to ask alongside a structured STAR defense checklist for each bullet.

No login, no paywall, and zero external API calls. Hope it saves a few people from getting blindsided in screenings!

---

## 3. r/SideProject

**Title:**
I built ZeroCloud Tools: 100% client-side Astro utilities for blind resume redaction and 1:N rubric comparison (no backend, no LLM API runtime cost)

**Body:**
We noticed many professionals refuse to paste sensitive resumes, student essays, or NDA proposals into ChatGPT—and single-turn chat windows fall apart anyway when you need to score 8–10 documents against one weighted rubric consistently.

So we built **ZeroCloud Global Utility Factory** using static Astro + Tailwind CSS + pure client-side ES2022 JavaScript (`FileReader`, span-merging `RegExp`, `Blob` CSV/TXT exports):

- **Blind Document Compliance Checker & Batch PII Redactor**
  `https://global-utility-factory.lemonsnack.workers.dev/tools/blind-document-compliance-checker-redactor`
  *(Bidirectional: Candidate pre-audit score vs. HR batch `---` redaction with `CAND-001` IDs)*
- **1:N Batch Candidate & Essay Rubric Comparison Matrix**
  `https://global-utility-factory.lemonsnack.workers.dev/tools/batch-candidate-rubric-matrix`
  *(Weighted scoring + mandatory knockout terms + blind PII flags across up to 10 submissions simultaneously)*
- **Dual-Mode Interview Defense & Rubric Generator**
  `https://global-utility-factory.lemonsnack.workers.dev/tools/dual-mode-interview-defense-generator`

Every utility is tested in headless Playwright at `375x812` mobile width before build deployment. Curious what other multi-document or privacy-sensitive local browser workflows you'd like to see added next!
