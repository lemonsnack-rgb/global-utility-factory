#!/usr/bin/env bash
set -euo pipefail

# Portable bootstrap script for Oracle Cloud Free Tier (Ubuntu, incl. AMD E2.1.Micro 1GB RAM)
# Usage: bash scripts/setup_oracle_vm.sh

PROJECT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
echo "[setup] Project directory: ${PROJECT_DIR}"

# 1. Check RAM and configure 4GB /swapfile if total RAM <= 2048 MB and no swap >= 3GB exists
TOTAL_RAM_MB=$(awk '/MemTotal/ {printf "%d", $2/1024}' /proc/meminfo)
TOTAL_SWAP_MB=$(awk '/SwapTotal/ {printf "%d", $2/1024}' /proc/meminfo)
echo "[setup] Detected RAM: ${TOTAL_RAM_MB} MB, Swap: ${TOTAL_SWAP_MB} MB"

if [ "${TOTAL_RAM_MB}" -le 2048 ] && [ "${TOTAL_SWAP_MB}" -lt 3072 ]; then
  echo "[setup] Low-RAM instance detected (${TOTAL_RAM_MB} MB <= 2048 MB). Creating 4GB /swapfile..."
  if [ ! -f /swapfile ]; then
    sudo fallocate -l 4G /swapfile || sudo dd if=/dev/zero of=/swapfile bs=1M count=4096 status=progress
    sudo chmod 600 /swapfile
    sudo mkswap /swapfile
  fi
  sudo swapon /swapfile || true
  if ! grep -q '^/swapfile ' /etc/fstab; then
    echo '/swapfile none swap sw 0 0' | sudo tee -a /etc/fstab >/dev/null
  fi
  echo "[setup] 4GB swap active."
else
  echo "[setup] Sufficient RAM/Swap detected; skipping /swapfile creation."
fi

# 2. System dependencies: Node.js 20+, Python 3 venv, Git, cron
sudo apt-get update
sudo apt-get install -y curl git python3 python3-venv python3-pip cron ca-certificates gnupg

if ! command -v node >/dev/null 2>&1 || [ "$(node -v | sed 's/v//' | cut -d. -f1)" -lt 20 ]; then
  echo "[setup] Installing Node.js 20 LTS..."
  curl -fsSL https://deb.nodesource.com/setup_20.x | sudo -E bash -
  sudo apt-get install -y nodejs
fi

# 3. Install Node & Python factory dependencies
cd "${PROJECT_DIR}"
npm install

if [ ! -d "${PROJECT_DIR}/agents/.venv" ]; then
  python3 -m venv "${PROJECT_DIR}/agents/.venv"
fi
"${PROJECT_DIR}/agents/.venv/bin/pip" install --upgrade pip
"${PROJECT_DIR}/agents/.venv/bin/pip" install -r "${PROJECT_DIR}/agents/requirements.txt"

# Ensure Playwright Chromium and OS libs are available
if [ -z "${PLAYWRIGHT_BROWSERS_PATH:-}" ]; then
  "${PROJECT_DIR}/agents/.venv/bin/playwright" install chromium
  sudo "${PROJECT_DIR}/agents/.venv/bin/playwright" install-deps chromium || true
fi

# 4. Register 2x daily cron schedule (03:00 and 15:00)
chmod +x "${PROJECT_DIR}/run_factory.sh"
CRON_LINE="0 3,15 * * * ${PROJECT_DIR}/run_factory.sh >> ${PROJECT_DIR}/factory.log 2>&1"
(crontab -l 2>/dev/null | grep -Fv "${PROJECT_DIR}/run_factory.sh" || true; echo "${CRON_LINE}") | crontab -

echo "[setup] Bootstrap complete. Active crontab:"
crontab -l
