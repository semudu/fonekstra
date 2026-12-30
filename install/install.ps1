# Fonekstra Power-User 1-Line Installer for Windows (optional alternative to Fonekstra-Setup-x64.exe)
# Usage: irm https://raw.githubusercontent.com/semudu/fonekstra/main/install/install.ps1 | iex
$ErrorActionPreference = "Stop"

Write-Host "==> Fonekstra kuruluyor..." -ForegroundColor Cyan

if (-not (Get-Command uv -ErrorAction SilentlyContinue)) {
    Write-Host "==> uv paket yöneticisi kuruluyor..." -ForegroundColor DarkCyan
    irm https://astral.sh/uv/install.ps1 | iex
    $env:Path = "$env:USERPROFILE\.local\bin;$env:USERPROFILE\.cargo\bin;$env:Path"
}

Write-Host "==> Fonekstra (izole Python 3.12 ortamında) yükleniyor..." -ForegroundColor DarkCyan
uv tool install --python 3.12 --force fonekstra

Write-Host "==> Otomatik başlatma ve masaüstü kısayolları oluşturuluyor..." -ForegroundColor DarkCyan
fonekstra service install

Write-Host "==> Kurulu YZ araçlarına (Claude, Codex, Antigravity, Cursor, VS Code) MCP kaydediliyor..." -ForegroundColor DarkCyan
fonekstra mcp register

Write-Host "==> Fonekstra arka planda başlatılıyor ve açılıyor..." -ForegroundColor Green
Start-Process fonekstra-app -WindowStyle Hidden
Write-Host "Tamamlandı! Fonekstra saat yanında sessizce çalışacak (Web: http://127.0.0.1:8780 | MCP: http://127.0.0.1:8780/mcp)." -ForegroundColor Green
