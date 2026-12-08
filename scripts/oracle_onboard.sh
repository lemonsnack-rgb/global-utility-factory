#!/usr/bin/env bash
set -euo pipefail

# One-command onboarding wizard for Oracle Cloud Free Tier Ubuntu VM (incl. 1GB AMD E2.1.Micro).
# Sets up 4GB Swap, Node 20+, Python venv, Playwright Chromium, GitHub SSH Deploy Key,
# local-only .env secrets/SITE_URL, IndexNow verification key, and 2x daily cron.

PROJECT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "${PROJECT_DIR}"

echo "============================================================"
echo "  ZeroCloud Global Utility Factory — Oracle VM Onboarder"
echo "============================================================"

# 1. Swap check (1GB RAM -> 4GB /swapfile)
TOTAL_RAM_MB=$(awk '/MemTotal/ {printf "%d", $2/1024}' /proc/meminfo)
TOTAL_SWAP_MB=$(awk '/SwapTotal/ {printf "%d", $2/1024}' /proc/meminfo)
echo "[1/7] Memory detected: ${TOTAL_RAM_MB} MB RAM, ${TOTAL_SWAP_MB} MB Swap"

if [ "${TOTAL_RAM_MB}" -le 2048 ] && [ "${TOTAL_SWAP_MB}" -lt 3072 ]; then
  echo "[1/7] Creating 4GB /swapfile for low-RAM Oracle Micro VM..."
  if [ ! -f /swapfile ]; then
    sudo fallocate -l 4G /swapfile || sudo dd if=/dev/zero of=/swapfile bs=1M count=4096 status=progress
    sudo chmod 600 /swapfile
    sudo mkswap /swapfile
  fi
  sudo swapon /swapfile || true
  if ! grep -q '^/swapfile ' /etc/fstab; then
    echo '/swapfile none swap sw 0 0' | sudo tee -a /etc/fstab >/dev/null
  fi
fi

# 2. System packages + Node.js 20 LTS
echo "[2/7] Installing system packages and verifying Node.js 20+..."
sudo apt-get update
sudo apt-get install -y curl git python3 python3-venv python3-pip cron openssh-client ca-certificates gnupg

if ! command -v node >/dev/null 2>&1 || [ "$(node -v | sed 's/v//' | cut -d. -f1)" -lt 20 ]; then
  curl -fsSL https://deb.nodesource.com/setup_20.x | sudo -E bash -
  sudo apt-get install -y nodejs
fi

# 3. Node dependencies + Python venv + Playwright Chromium
echo "[3/7] Installing npm packages, Python venv, and Playwright Chromium..."
npm install
if [ ! -d "${PROJECT_DIR}/agents/.venv" ]; then
  python3 -m venv "${PROJECT_DIR}/agents/.venv"
fi
"${PROJECT_DIR}/agents/.venv/bin/pip" install --upgrade pip
"${PROJECT_DIR}/agents/.venv/bin/pip" install -r "${PROJECT_DIR}/agents/requirements.txt"

if [ -z "${PLAYWRIGHT_BROWSERS_PATH:-}" ]; then
  "${PROJECT_DIR}/agents/.venv/bin/playwright" install chromium
  sudo "${PROJECT_DIR}/agents/.venv/bin/playwright" install-deps chromium || true
fi

# 4. Passwordless GitHub SSH Deploy Key setup
echo "[4/7] Configuring GitHub SSH Deploy Key for unattended git push..."
mkdir -p "${HOME}/.ssh"
chmod 700 "${HOME}/.ssh"
KEY_PATH="${HOME}/.ssh/zerocloud_factory_ed25519"
if [ ! -f "${KEY_PATH}" ]; then
  ssh-keygen -t ed25519 -N "" -C "zerocloud-oracle-factory" -f "${KEY_PATH}" >/dev/null
fi

SSH_CONFIG="${HOME}/.ssh/config"
if [ ! -f "${SSH_CONFIG}" ] || ! grep -q '^Host github-zerocloud$' "${SSH_CONFIG}"; then
  cat >> "${SSH_CONFIG}" <<EOF

Host github-zerocloud
  HostName github.com
  User git
  IdentityFile ${KEY_PATH}
  IdentitiesOnly yes
  StrictHostKeyChecking accept-new
EOF
  chmod 600 "${SSH_CONFIG}"
fi

CURRENT_ORIGIN="$(git remote get-url origin 2>/dev/null || echo 'https://github.com/lemonsnack-rgb/global-utility-factory.git')"
REPO_SLUG="$(echo "${CURRENT_ORIGIN}" | sed -E 's#^(https://github\.com/|git@github\.com:|git@github-zerocloud:)##; s#\.git$##')"
if [ -z "${REPO_SLUG}" ]; then
  REPO_SLUG="lemonsnack-rgb/global-utility-factory"
fi
git remote set-url origin "git@github-zerocloud:${REPO_SLUG}.git" || git remote add origin "git@github-zerocloud:${REPO_SLUG}.git"

# 5. Interactive local-only .env setup (never leaves this server)
echo "[5/7] Configuring local .env (stored strictly on this VM with chmod 600)..."
get_env_val() {
  local key="$1"
  if [ -f .env ]; then
    grep -E "^${key}=" .env | head -n 1 | cut -d= -f2- | sed -E 's/^["'"'"']|["'"'"']$//g' || true
  fi
}

CUR_GEMINI="$(get_env_val GEMINI_API_KEY)"
CUR_SITE="$(get_env_val SITE_URL)"
CUR_DEVTO="$(get_env_val DEVTO_API_KEY)"
CUR_DISCORD="$(get_env_val DISCORD_WEBHOOK_URL)"
CUR_TG_TOKEN="$(get_env_val TELEGRAM_BOT_TOKEN)"
CUR_TG_CHAT="$(get_env_val TELEGRAM_CHAT_ID)"
CUR_ADSENSE="$(get_env_val PUBLIC_ADSENSE_CLIENT)"
CUR_BMC="$(get_env_val PUBLIC_BMC_URL)"

read -rsp "Enter GEMINI_API_KEY (leave blank to keep existing): " IN_GEMINI
echo ""
GEMINI_API_KEY="${IN_GEMINI:-$CUR_GEMINI}"

read -rp "Enter confirmed Cloudflare/Custom SITE_URL [${CUR_SITE:-https://global-utility-factory.pages.dev}]: " IN_SITE
SITE_URL="${IN_SITE:-${CUR_SITE:-https://global-utility-factory.pages.dev}}"

read -rsp "Optional DEVTO_API_KEY for private drafts (Enter to skip/keep): " IN_DEVTO
echo ""
DEVTO_API_KEY="${IN_DEVTO:-$CUR_DEVTO}"

read -rp "Optional DISCORD_WEBHOOK_URL for alerts [${CUR_DISCORD}]: " IN_DISCORD
DISCORD_WEBHOOK_URL="${IN_DISCORD:-$CUR_DISCORD}"

read -rsp "Optional TELEGRAM_BOT_TOKEN for alerts (Enter to skip/keep): " IN_TG_TOKEN
echo ""
TELEGRAM_BOT_TOKEN="${IN_TG_TOKEN:-$CUR_TG_TOKEN}"

read -rp "Optional TELEGRAM_CHAT_ID [${CUR_TG_CHAT}]: " IN_TG_CHAT
TELEGRAM_CHAT_ID="${IN_TG_CHAT:-$CUR_TG_CHAT}"

read -rp "Optional PUBLIC_ADSENSE_CLIENT (e.g. ca-pub-xxx) [${CUR_ADSENSE}]: " IN_ADSENSE
PUBLIC_ADSENSE_CLIENT="${IN_ADSENSE:-$CUR_ADSENSE}"

read -rp "Optional PUBLIC_BMC_URL [${CUR_BMC:-https://buymeacoffee.com/zerocloudutilities}]: " IN_BMC
PUBLIC_BMC_URL="${IN_BMC:-${CUR_BMC:-https://buymeacoffee.com/zerocloudutilities}}"

cat > .env <<EOF
GEMINI_API_KEY="${GEMINI_API_KEY}"
GEMINI_MODEL="gemini-2.5-flash"
MONTHLY_BUDGET_CAP_USD="70"
SITE_URL="${SITE_URL}"
DEVTO_API_KEY="${DEVTO_API_KEY}"
DISCORD_WEBHOOK_URL="${DISCORD_WEBHOOK_URL}"
TELEGRAM_BOT_TOKEN="${TELEGRAM_BOT_TOKEN}"
TELEGRAM_CHAT_ID="${TELEGRAM_CHAT_ID}"
PUBLIC_ADSENSE_CLIENT="${PUBLIC_ADSENSE_CLIENT}"
PUBLIC_BMC_URL="${PUBLIC_BMC_URL}"
EOF
chmod 600 .env

if [ -n "${SITE_URL}" ] && [ "${SITE_URL}" != "https://global-utility-factory.pages.dev" ]; then
  "${PROJECT_DIR}/agents/.venv/bin/python" "${PROJECT_DIR}/agents/sync_site_url.py" --url "${SITE_URL}" --generate-indexnow-key
fi

# 6. Cron registration (03:00 and 15:00)
echo "[6/7] Registering 03:00 / 15:00 unattended factory cron..."
chmod +x "${PROJECT_DIR}/run_factory.sh"
CRON_LINE="0 3,15 * * * ${PROJECT_DIR}/run_factory.sh >> ${PROJECT_DIR}/factory.log 2>&1"
(crontab -l 2>/dev/null | grep -Fv "${PROJECT_DIR}/run_factory.sh" || true; echo "${CRON_LINE}") | crontab -
sudo systemctl enable --now cron >/dev/null 2>&1 || true

# 7. Verification
echo "[7/7] Running local build and dry-run verification..."
"${PROJECT_DIR}/agents/.venv/bin/python" -m py_compile \
  agents/common.py agents/1_trend_hunter.py agents/2_builder_qa.py agents/3_post_deploy_ops.py agents/sync_site_url.py
npm run build
"${PROJECT_DIR}/agents/.venv/bin/python" agents/3_post_deploy_ops.py --dry-run

echo ""
echo "============================================================"
echo "  SETUP COMPLETE — 1 FINAL ACTION FOR UNATTENDED GIT PUSH"
echo "============================================================"
echo "1. Open: https://github.com/${REPO_SLUG}/settings/keys"
echo "2. Click 'Add deploy key', check 'Allow write access', and paste:"
echo ""
cat "${KEY_PATH}.pub"
echo ""
echo "3. Test push from this VM:"
echo "   git add site.config.json public docs/launch-drafts && git commit -m 'chore: confirm site url' || true"
echo "   git push -u origin main"
echo "4. Cron active:"
crontab -l
