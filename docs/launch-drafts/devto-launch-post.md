---
title: "We Built Free Zero-Upload Browser Tools for Blind Resume Redaction and 1:N Rubric Scoring"
published: false
description: "Why uploading candidate resumes or student essays to third-party AI clouds creates GDPR and FERPA risk—and how deterministic client-side tooling solves multi-document evaluation in browser RAM."
tags: webdev, privacy, astro, javascript
canonical_url: https://global-utility-factory.lemonsnack.workers.dev/
---

Every hiring manager, graduate admissions reviewer, and engineering candidate runs into the same privacy vs. efficiency paradox:

1. **You want faster structured screening**, blind PII redaction, and side-by-side comparison across applicants or student essays.
2. **You cannot legally or ethically paste unredacted resumes, addresses, graduation years, or FERPA-protected student papers into external AI chat windows.**

Even when teams commit to blind hiring, manually redacting names, emails, phone numbers, universities, and graduation years in Word or PDF editors takes 5–15 minutes per resume, is error-prone, and creates no consistent audit trail. Meanwhile, pasting candidates one-by-one into a linear chat window causes scoring drift and forces confidential PII onto remote servers.

To fix this without charging subscription fees or storing a single byte of user data, we launched **ZeroCloud Tools**—a static Astro utility suite where every regex span-merger, weighted scoring matrix, and `.txt`/`.csv` Blob export runs **100% inside local browser RAM**.

---

## Tool #1: Blind Document Compliance Checker & Batch PII Redactor

**URL:** `https://global-utility-factory.lemonsnack.workers.dev/tools/blind-document-compliance-checker-redactor`

Most redaction scripts fail because they serve only one side of the table. We engineered this utility as a **bidirectional workspace**:

- **Submitter Pre-Check Mode:** Candidates and fellowship applicants paste their draft before submitting to double-blind programs. The client-side engine detects header names, emails, phone numbers, street addresses/ZIP codes, university names, graduation years (an age proxy under ADEA/AGG rules), social profile URLs, and gender/demographic proxy terms—calculating a **0–100 Blind Compliance Score** with inline color-coded highlights.
- **Evaluator Batch Redaction Mode:** Recruiters and review coordinators paste multiple resumes separated by `---` (or load multiple `.txt`/`.md` files via `FileReader`), assign opaque blind tracking IDs (`CAND-001`, `CAND-002`, ...), substitute PII with `[REDACTED]` or typed tags (`[REDACTED_SCHOOL]`), inspect a local-only coordinator key map, and download a sanitized batch `.txt` packet plus `.csv` audit log.

Instead of sequential string replacements that corrupt overlapping matches, the engine collects character spans `[start, end, category]`, sorts and merges intervals cleanly, and rewrites the output in a single deterministic pass.

---

## Tool #3: 1:N Batch Candidate & Essay Rubric Comparison Matrix

**URL:** `https://global-utility-factory.lemonsnack.workers.dev/tools/batch-candidate-rubric-matrix`

Single-input chat prompts break down the moment you need to compare 6–10 candidates or student essays against one shared rubric.

The **1:N Batch Candidate & Essay Rubric Comparison Matrix** accepts:

- **1 Anchor Job Description or Assignment Rubric** with configurable weighted skill/concept clusters, mandatory **Knockout Terms**, and a minimum word threshold.
- **Up to 10 Submissions Simultaneously** (via interactive slot cards, `---` bulk paste, or multi-file `.txt`/`.md` upload).
- **Simultaneous Blind PII Compliance Auditing** across every submission.

With one click, it computes normalized 0–100 weighted scores, flags knockout failures explicitly (`PASS` / `FAIL`), marks any unmasked PII leaks (`CLEAN` / `N FLAGS`), sorts the shortlist table dynamically, and exports clean Markdown tables or `.csv` scorecards directly from `Blob`.

---

## Architecture Notes: Zero Backend, Zero Runtime API Spend

- **Framework:** Static Astro + Tailwind CSS (`output: 'static'`), hosted on Cloudflare Pages edge CDN.
- **Runtime Processing:** Pure ES2022 client-side JavaScript (`FileReader`, `RegExp`, `Blob`, `URL.createObjectURL`)—zero `fetch()` calls during analysis or export.
- **Mobile QA:** Every tool is verified headlessly in Playwright at a `375x812` mobile viewport (`scrollWidth <= 375`, zero console errors, interactive mode switching, and numeric edge-case validation).

> **Try it locally in your browser (no signup required):**
> - Blind Compliance & Batch Redactor: https://global-utility-factory.lemonsnack.workers.dev/tools/blind-document-compliance-checker-redactor
> - 1:N Candidate & Rubric Comparison Matrix: https://global-utility-factory.lemonsnack.workers.dev/tools/batch-candidate-rubric-matrix

*(Note: Review all automated redactions before external distribution. Feedback on additional PII patterns or rubric export formats is welcome in the comments!)*
