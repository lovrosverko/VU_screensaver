#!/usr/bin/env bash
set -euo pipefail

PROJECT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
AUTOSTART_DIR="${HOME}/.config/autostart"
DESKTOP_FILE="${AUTOSTART_DIR}/vu-screensaver.desktop"

mkdir -p "${AUTOSTART_DIR}"

cat > "${DESKTOP_FILE}" <<EOF
[Desktop Entry]
Type=Application
Name=VU Screensaver Watcher
Comment=Audio-reactive mathematical screensaver after 2 minutes idle
Exec=/usr/bin/python3 ${PROJECT_DIR}/idle_watcher.py --idle-seconds 120 --cycle-seconds 120
Hidden=false
NoDisplay=true
X-GNOME-Autostart-enabled=true
EOF

echo "Installed autostart entry: ${DESKTOP_FILE}"

# Also install an app-menu shortcut for the Settings GUI
APPS_DIR="${HOME}/.local/share/applications"
mkdir -p "${APPS_DIR}"
cat > "${APPS_DIR}/vu-screensaver-settings.desktop" <<EOF
[Desktop Entry]
Type=Application
Name=VU Screensaver Postavke
Comment=Postavke audio-reaktivnog screensavera
Exec=/usr/bin/python3 ${PROJECT_DIR}/settings_ui.py
Icon=preferences-desktop-screensaver
Terminal=false
Categories=Settings;AudioVideo;
EOF
echo "Installed settings menu shortcut: ${APPS_DIR}/vu-screensaver-settings.desktop"

# Stop any previous watcher instance and start a fresh one in background
pkill -f "${PROJECT_DIR}/idle_watcher.py" 2>/dev/null || true
nohup /usr/bin/python3 "${PROJECT_DIR}/idle_watcher.py" --idle-seconds 120 --cycle-seconds 120 >/tmp/vu-screensaver.log 2>&1 &

echo "VU Screensaver watcher started (PID $!)."
echo "Log: /tmp/vu-screensaver.log"
