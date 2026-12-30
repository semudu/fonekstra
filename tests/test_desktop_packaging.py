"""Tests for Fonekstra desktop icon generator, updater version comparison, autostart, and desktop API."""

from __future__ import annotations

from pathlib import Path

from starlette.testclient import TestClient

from fonekstra._service import FonekstraService
from fonekstra._settings import FonekstraSettings
from fonekstra.desktop.icon import build_tray_image, ensure_icon_files
from fonekstra.desktop.mcp_clients import (
    list_mcp_clients,
    register_all_detected_clients,
    unregister_mcp_client,
)
from fonekstra.desktop.updater import _is_newer, _parse_version
from fonekstra.web_api import create_fonekstra_app


def test_mcp_clients_auto_detection_json_and_toml(tmp_path: Path) -> None:
    fake_home = tmp_path / "home"
    fake_appdata = tmp_path / "appdata"
    # Simulate installed Antigravity, Codex (with existing config), Cursor, and VS Code
    (fake_home / ".gemini" / "antigravity").mkdir(parents=True)
    (fake_home / ".codex").mkdir(parents=True)
    (fake_home / ".codex" / "config.toml").write_text('model = "gpt-5"\n', encoding="utf-8")
    (fake_home / ".cursor").mkdir(parents=True)
    (fake_home / ".cursor" / "mcp.json").write_text(
        '{"mcpServers": {"other": {"url": "http://localhost:9999"}}}\n',
        encoding="utf-8",
    )
    (fake_appdata / "Code" / "User").mkdir(parents=True)

    # Before registration: only installed ones detected, none registered
    before = {c["id"]: c for c in list_mcp_clients(home=fake_home, appdata=fake_appdata)}
    assert before["antigravity"]["installed"] is True
    assert before["codex"]["installed"] is True
    assert before["cursor"]["installed"] is True
    assert before["vscode"]["installed"] is True
    assert before["windsurf"]["installed"] is False
    assert before["claude_desktop"]["installed"] is False

    # Auto-register all detected clients
    res = register_all_detected_clients(
        mcp_url="http://127.0.0.1:8780/mcp",
        home=fake_home,
        appdata=fake_appdata,
    )
    assert res["registered_count"] == 4
    assert "windsurf" in res["skipped_not_installed"]
    assert not (fake_home / ".codeium").exists()  # never creates folders for uninstalled tools

    # Existing Cursor MCP server preserved + backup created
    cursor_cfg = (fake_home / ".cursor" / "mcp.json").read_text(encoding="utf-8")
    assert '"other"' in cursor_cfg
    assert '"fonekstra"' in cursor_cfg
    assert (fake_home / ".cursor" / "mcp.json.fonekstra.bak").is_file()

    # Antigravity uses serverUrl
    ag_cfg = (fake_home / ".gemini" / "antigravity" / "mcp_config.json").read_text(encoding="utf-8")
    assert '"serverUrl": "http://127.0.0.1:8780/mcp"' in ag_cfg

    # VS Code uses top-level "servers"
    vs_cfg = (fake_appdata / "Code" / "User" / "mcp.json").read_text(encoding="utf-8")
    assert '"servers"' in vs_cfg and '"fonekstra"' in vs_cfg

    # Codex TOML preserves existing setting + adds [mcp_servers.fonekstra]
    codex_cfg = (fake_home / ".codex" / "config.toml").read_text(encoding="utf-8")
    assert 'model = "gpt-5"' in codex_cfg
    assert "[mcp_servers.fonekstra]" in codex_cfg

    # Clean unregister removes only fonekstra
    unregister_mcp_client("codex", home=fake_home, appdata=fake_appdata)
    codex_after = (fake_home / ".codex" / "config.toml").read_text(encoding="utf-8")
    assert 'model = "gpt-5"' in codex_after
    assert "[mcp_servers.fonekstra]" not in codex_after

    unregister_mcp_client("cursor", home=fake_home, appdata=fake_appdata)
    cursor_after = (fake_home / ".cursor" / "mcp.json").read_text(encoding="utf-8")
    assert '"other"' in cursor_after
    assert '"fonekstra"' not in cursor_after


def test_icon_generation_and_version_comparison(tmp_path: Path) -> None:
    img = build_tray_image(64)
    assert img.size == (64, 64)
    assert img.mode == "RGBA"

    files = ensure_icon_files(tmp_path / "icons")
    assert files["png"].is_file() and files["png"].stat().st_size > 200
    assert files["ico"].is_file() and files["ico"].stat().st_size > 500

    assert _parse_version("v0.2.1") == (0, 2, 1)
    assert _is_newer("0.2.0", "0.1.0") is True
    assert _is_newer("0.1.0", "0.1.0") is False
    assert _is_newer("0.1.0", "0.1.1") is False


def test_desktop_status_api_endpoint(tmp_path: Path) -> None:
    cfg = FonekstraSettings(
        portfolio_db=str(tmp_path / "portfolio.sqlite"),
        market_db=str(tmp_path / "market.duckdb"),
        attachments_dir=str(tmp_path / "attachments"),
        tefas_min_interval_seconds=0.0,
        kap_min_interval_seconds=0.0,
    )
    svc = FonekstraService(cfg)
    app = create_fonekstra_app(svc, start_sync=False, run_warmup=False)
    with TestClient(app) as client:
        r = client.get("/api/v1/system/desktop")
        assert r.status_code == 200
        data = r.json()
        assert data["version"]
        assert data["mcp_url"].endswith("/mcp")
        assert "autostart" in data
        assert data["autostart"]["platform"] in ("windows", "macos", "linux")
