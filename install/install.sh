#!/usr/bin/env sh
# Fonekstra Power-User 1-Line Installer for macOS & Linux (optional alternative to .dmg / .deb)
# Usage: curl -fsSL https://raw.githubusercontent.com/semudu/fonekstra/main/install/install.sh | sh
set -eu

printf "\n==> Fonekstra kuruluyor...\n"

if ! command -v uv >/dev/null 2>&1; then
    printf "==> uv paket yöneticisi kuruluyor...\n"
    curl -LsSf https://astral.sh/uv/install.sh | sh
    export PATH="$HOME/.local/bin:$HOME/.cargo/bin:$PATH"
fi

printf "==> Fonekstra (izole Python 3.12 ortamında) yükleniyor...\n"
uv tool install --python 3.12 --force fonekstra

printf "==> Otomatik başlatma ve uygulama kısayolları oluşturuluyor...\n"
fonekstra service install

printf "==> Kurulu YZ araçlarına (Claude, Codex, Antigravity, Cursor, VS Code) MCP kaydediliyor...\n"
fonekstra mcp register

printf "==> Fonekstra arka planda başlatılıyor ve açılıyor...\n"
nohup fonekstra-app >/dev/null 2>&1 &
printf "Tamamlandı! Web UI: http://127.0.0.1:8780 | MCP: http://127.0.0.1:8780/mcp\n"
