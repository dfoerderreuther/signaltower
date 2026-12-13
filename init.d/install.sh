#!/usr/bin/env bash
# Install the init.d script and start the console. Run as the user who should own it,
# without sudo: that user's PATH is recorded for boot time. It asks for sudo itself.
set -euo pipefail
if [[ $EUID -eq 0 ]]; then echo "Run without sudo." >&2; exit 1; fi
dir=$(cd "$(dirname "$0")/.." && pwd -P)

for cmd in node npm uv lsof curl; do
  command -v "$cmd" >/dev/null || { echo "Not on PATH: $cmd" >&2; exit 1; }
done

tmp=$(mktemp); trap 'rm -f "$tmp"' EXIT
{
  printf 'APP_DIR=%q\n' "$dir"
  printf 'RUN_AS=%q\n' "$(id -un)"
  printf 'RUN_HOME=%q\n' "$HOME"
  printf 'RUN_SHELL=%q\n' "${SHELL:-/bin/bash}"
  printf "RUN_PATH='%s'\n" "${PATH//\'/}"
} > "$tmp"

sudo install -m 644 "$tmp" /etc/default/signaltower
sudo install -m 755 "$dir/init.d/signaltower" /etc/init.d/signaltower
sudo update-rc.d signaltower defaults
sudo systemctl daemon-reload
sudo service signaltower start
service signaltower status
