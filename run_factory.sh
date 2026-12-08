#!/usr/bin/env bash
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
cd "${SCRIPT_DIR}"

# Ensure Node.js and GitHub CLI paths are available under non-interactive cron
for extra_bin in /opt/nvm/current/bin /opt/antigravity/bin /usr/local/bin; do
  if [ -d "${extra_bin}" ] && [[ ":${PATH}:" != *":${extra_bin}:"* ]]; then
    export PATH="${extra_bin}:${PATH}"
  fi
done

if [ -d /opt/ms-playwright ] && [ -z "${PLAYWRIGHT_BROWSERS_PATH:-}" ]; then
  export PLAYWRIGHT_BROWSERS_PATH="/opt/ms-playwright"
fi

echo "=================================================="
echo "[factory] Run started at $(date -u '+%Y-%m-%dT%H:%M:%SZ')"

# Activate Python venv
source "${SCRIPT_DIR}/agents/.venv/bin/activate"

# Sync with remote if origin exists
if git remote get-url origin >/dev/null 2>&1; then
  echo "[factory] Pulling latest changes from origin/main..."
  git pull --rebase origin main || echo "[warn] git pull --rebase failed; continuing with local state."
fi

# Check pending queue count; trigger Trend Hunter if < 3 pending items
PENDING_COUNT=$(python - <<'PY'
import json
from pathlib import Path
q_path = Path("data/queue.json")
if not q_path.exists():
    print(0)
else:
    data = json.loads(q_path.read_text(encoding="utf-8"))
    print(sum(1 for item in data.get("items", []) if item.get("status") == "pending"))
PY
)
echo "[factory] Pending queue items: ${PENDING_COUNT}"

if [ "${PENDING_COUNT}" -lt 3 ]; then
  echo "[factory] Pending < 3; running agents/1_trend_hunter.py..."
  python agents/1_trend_hunter.py
fi

echo "[factory] Running agents/2_builder_qa.py..."
python agents/2_builder_qa.py

# Stage, commit, and push newly built tools & queue/metrics artifacts
PUSHED_TOOLS=0
if [ -n "$(git status --porcelain src/pages/tools data public site.config.json 2>/dev/null || true)" ]; then
  git add src/pages/tools data public site.config.json
  if ! git diff --cached --quiet; then
    git commit -m "feat(factory): publish QA-verified utility ($(date -u '+%Y-%m-%d %H:%M UTC'))"
    if git remote get-url origin >/dev/null 2>&1; then
      echo "[factory] Pushing updates to origin/main (triggers Cloudflare Workers deploy)..."
      git push origin main
      PUSHED_TOOLS=1
    else
      echo "[factory] No git remote 'origin' configured yet; committed locally."
    fi
  fi
else
  echo "[factory] No changes in src/pages/tools or data to commit."
fi

if [ "${PUSHED_TOOLS}" -eq 1 ]; then
  echo "[factory] Waiting 60s for Cloudflare Workers deploy before pinging IndexNow..."
  sleep 60
fi

# Run post-deploy operations: IndexNow ping, Gate #4 drafts, digest & Discord/Telegram alerts
echo "[factory] Running agents/3_post_deploy_ops.py..."
python agents/3_post_deploy_ops.py || echo "[warn] 3_post_deploy_ops encountered a non-fatal error."

# Commit updated ops_state & launch drafts if modified
if [ -n "$(git status --porcelain data/ops_state.json docs/launch-drafts 2>/dev/null || true)" ]; then
  git add data/ops_state.json docs/launch-drafts
  if ! git diff --cached --quiet; then
    git commit -m "chore(ops): sync IndexNow state and Gate #4 drafts [skip ci]"
    if git remote get-url origin >/dev/null 2>&1; then
      git push origin main || echo "[warn] Failed to push ops_state commit."
    fi
  fi
fi

echo "[factory] Run finished at $(date -u '+%Y-%m-%dT%H:%M:%SZ')"
