"""Safe, idempotent auto-detection & MCP registration for installed AI clients.

Supports Claude Desktop, Claude Code, Antigravity, OpenAI Codex CLI, Cursor, Windsurf,
and VS Code across Windows, macOS, and Linux. Only touches clients actually installed
on the user's machine, creates a one-time backup before first modification, and writes
atomically so existing user settings and other MCP servers are never disturbed.
"""

from __future__ import annotations

import json
import logging
import os
import re
import shutil
import sys
from dataclasses import dataclass
from pathlib import Path
from typing import Any

logger = logging.getLogger(__name__)

DEFAULT_MCP_URL = "http://127.0.0.1:8780/mcp"
_SERVER_NAME = "fonekstra"
_KNOWN_ALIASES = ("fonekstra", "fonekstra-mcp")


@dataclass(frozen=True)
class McpClientSpec:
    id: str
    name: str
    format: str  # "json" | "toml"
    config_path: Path
    detect_paths: tuple[Path, ...]
    root_key: str  # "mcpServers" | "servers" | "mcp_servers"
    url_key: str  # "url" | "serverUrl"
    include_http_type: bool = False
    prefer_stdio_when_cli: bool = False


def _appdata_dir(home: Path) -> Path:
    if sys.platform == "win32":
        env = os.environ.get("APPDATA")
        return Path(env) if env else (home / "AppData" / "Roaming")
    if sys.platform == "darwin":
        return home / "Library" / "Application Support"
    xdg = os.environ.get("XDG_CONFIG_HOME")
    return Path(xdg) if xdg else (home / ".config")


def _client_specs(*, home: Path | None = None, appdata: Path | None = None) -> list[McpClientSpec]:
    h = home or Path.home()
    ad = appdata or _appdata_dir(h)

    claude_dir = ad / "Claude"
    vscode_user = ad / "Code" / "User"
    ag_dir = h / ".gemini" / "antigravity"
    claude_code_dir = h / ".claude"
    codex_dir = h / ".codex"
    cursor_dir = h / ".cursor"
    windsurf_dir = h / ".codeium" / "windsurf"

    return [
        McpClientSpec(
            id="claude_desktop",
            name="Claude Desktop",
            format="json",
            config_path=claude_dir / "claude_desktop_config.json",
            detect_paths=(claude_dir,),
            root_key="mcpServers",
            url_key="url",
            prefer_stdio_when_cli=True,
        ),
        McpClientSpec(
            id="claude_code",
            name="Claude Code",
            format="json",
            config_path=h / ".claude.json",
            detect_paths=(claude_code_dir, h / ".claude.json"),
            root_key="mcpServers",
            url_key="url",
            include_http_type=True,
        ),
        McpClientSpec(
            id="antigravity",
            name="Antigravity",
            format="json",
            config_path=ag_dir / "mcp_config.json",
            detect_paths=(ag_dir,),
            root_key="mcpServers",
            url_key="serverUrl",
        ),
        McpClientSpec(
            id="codex",
            name="OpenAI Codex",
            format="toml",
            config_path=codex_dir / "config.toml",
            detect_paths=(codex_dir,),
            root_key="mcp_servers",
            url_key="url",
        ),
        McpClientSpec(
            id="cursor",
            name="Cursor",
            format="json",
            config_path=cursor_dir / "mcp.json",
            detect_paths=(cursor_dir,),
            root_key="mcpServers",
            url_key="url",
        ),
        McpClientSpec(
            id="windsurf",
            name="Windsurf",
            format="json",
            config_path=windsurf_dir / "mcp_config.json",
            detect_paths=(windsurf_dir,),
            root_key="mcpServers",
            url_key="serverUrl",
        ),
        McpClientSpec(
            id="vscode",
            name="VS Code",
            format="json",
            config_path=vscode_user / "mcp.json",
            detect_paths=(vscode_user,),
            root_key="servers",
            url_key="url",
            include_http_type=True,
        ),
    ]


def _is_installed(spec: McpClientSpec) -> bool:
    return any(p.exists() for p in spec.detect_paths)


def _atomic_write_text(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    if path.is_file():
        bak = Path(str(path) + ".fonekstra.bak")
        if not bak.exists():
            try:
                shutil.copy2(path, bak)
            except OSError:
                pass
    tmp = Path(str(path) + ".fonekstra.tmp")
    tmp.write_text(text, encoding="utf-8")
    os.replace(tmp, path)


def _build_json_entry(
    spec: McpClientSpec,
    mcp_url: str,
    *,
    bearer_token: str | None = None,
    existing_entry: dict[str, Any] | None = None,
) -> dict[str, Any]:
    # Claude Desktop historically favors stdio bridge when `fonekstra` CLI is on PATH
    if spec.prefer_stdio_when_cli:
        cli_bin = shutil.which("fonekstra")
        if cli_bin and not bearer_token:
            return {"command": cli_bin, "args": ["stdio"]}

    entry: dict[str, Any] = {}
    if spec.include_http_type:
        entry["type"] = "http"
    entry[spec.url_key] = mcp_url

    headers: dict[str, Any] = {}
    if isinstance(existing_entry, dict) and isinstance(existing_entry.get("headers"), dict):
        headers.update(existing_entry["headers"])
    if bearer_token:
        headers["Authorization"] = f"Bearer {bearer_token}"
    if headers:
        entry["headers"] = headers
    return entry


def _read_json_safe(path: Path) -> dict[str, Any]:
    if not path.is_file():
        return {}
    raw = path.read_text(encoding="utf-8").strip()
    if not raw:
        return {}
    data = json.loads(raw)
    if not isinstance(data, dict):
        raise ValueError(f"Beklenmeyen JSON biçimi: {path}")
    return data


def _toml_section_re(section: str) -> re.Pattern[str]:
    return re.compile(
        rf"(?ms)^\[{re.escape(section)}\][^\n]*\n(?:(?!^\[)[^\n]*\n?)*"
    )


def _is_registered(spec: McpClientSpec) -> tuple[bool, str | None]:
    if not spec.config_path.is_file():
        return False, None
    try:
        if spec.format == "json":
            data = _read_json_safe(spec.config_path)
            bucket = data.get(spec.root_key)
            if not isinstance(bucket, dict):
                return False, None
            for alias in _KNOWN_ALIASES:
                if alias in bucket and isinstance(bucket[alias], dict):
                    return True, alias
            return False, None

        text = spec.config_path.read_text(encoding="utf-8")
        for alias in _KNOWN_ALIASES:
            if _toml_section_re(f"{spec.root_key}.{alias}").search(text):
                return True, alias
        return False, None
    except Exception as exc:
        logger.debug("MCP config inspect failed for %s: %s", spec.id, exc)
        return False, None


def list_mcp_clients(
    *,
    mcp_url: str = DEFAULT_MCP_URL,
    home: Path | None = None,
    appdata: Path | None = None,
) -> list[dict[str, Any]]:
    """Return detection & registration status for all supported desktop/CLI AI clients."""
    out: list[dict[str, Any]] = []
    for spec in _client_specs(home=home, appdata=appdata):
        installed = _is_installed(spec)
        registered, key_used = _is_registered(spec)
        out.append(
            {
                "id": spec.id,
                "name": spec.name,
                "installed": installed,
                "registered": registered,
                "server_key": key_used or _SERVER_NAME,
                "config_path": str(spec.config_path),
                "format": spec.format,
                "mcp_url": mcp_url,
            }
        )
    return out


def register_mcp_client(
    client_id: str,
    *,
    mcp_url: str = DEFAULT_MCP_URL,
    bearer_token: str | None = None,
    home: Path | None = None,
    appdata: Path | None = None,
) -> dict[str, Any]:
    """Safely register Fonekstra MCP inside the given AI client's config file."""
    specs = {s.id: s for s in _client_specs(home=home, appdata=appdata)}
    spec = specs.get(client_id)
    if spec is None:
        raise ValueError(f"Bilinmeyen MCP istemcisi: {client_id}")

    if spec.format == "json":
        data = _read_json_safe(spec.config_path)
        bucket = data.get(spec.root_key)
        if not isinstance(bucket, dict):
            bucket = {}
            data[spec.root_key] = bucket

        # Keep existing alias key if user already registered under fonekstra-mcp
        target_key = _SERVER_NAME
        for alias in _KNOWN_ALIASES:
            if alias in bucket:
                target_key = alias
                break
        existing_entry = bucket.get(target_key) if isinstance(bucket.get(target_key), dict) else None
        bucket[target_key] = _build_json_entry(
            spec,
            mcp_url,
            bearer_token=bearer_token,
            existing_entry=existing_entry,
        )
        _atomic_write_text(
            spec.config_path,
            json.dumps(data, ensure_ascii=False, indent=2) + "\n",
        )
        return {
            "id": spec.id,
            "name": spec.name,
            "registered": True,
            "server_key": target_key,
            "config_path": str(spec.config_path),
        }

    # TOML client (Codex ~/.codex/config.toml)
    existing_text = spec.config_path.read_text(encoding="utf-8") if spec.config_path.is_file() else ""
    target_key = _SERVER_NAME
    for alias in _KNOWN_ALIASES:
        if _toml_section_re(f"{spec.root_key}.{alias}").search(existing_text):
            target_key = alias
            break

    section_hdr = f"{spec.root_key}.{target_key}"
    lines = [f"[{section_hdr}]", f'url = "{mcp_url}"']
    if bearer_token:
        lines.append(f'http_headers = {{ Authorization = "Bearer {bearer_token}" }}')
    new_block = "\n".join(lines) + "\n"

    pat = _toml_section_re(section_hdr)
    if pat.search(existing_text):
        updated = pat.sub(new_block, existing_text, count=1)
    else:
        sep = "\n" if existing_text and not existing_text.endswith("\n\n") else ""
        if existing_text and not existing_text.endswith("\n"):
            sep = "\n\n"
        updated = existing_text + sep + new_block

    _atomic_write_text(spec.config_path, updated)
    return {
        "id": spec.id,
        "name": spec.name,
        "registered": True,
        "server_key": target_key,
        "config_path": str(spec.config_path),
    }


def unregister_mcp_client(
    client_id: str,
    *,
    home: Path | None = None,
    appdata: Path | None = None,
) -> dict[str, Any]:
    """Remove only Fonekstra's MCP entry from the given client's config file."""
    specs = {s.id: s for s in _client_specs(home=home, appdata=appdata)}
    spec = specs.get(client_id)
    if spec is None:
        raise ValueError(f"Bilinmeyen MCP istemcisi: {client_id}")

    if not spec.config_path.is_file():
        return {"id": spec.id, "name": spec.name, "registered": False, "removed": False}

    if spec.format == "json":
        data = _read_json_safe(spec.config_path)
        bucket = data.get(spec.root_key)
        removed = False
        if isinstance(bucket, dict):
            for alias in _KNOWN_ALIASES:
                if alias in bucket:
                    bucket.pop(alias, None)
                    removed = True
        if removed:
            _atomic_write_text(
                spec.config_path,
                json.dumps(data, ensure_ascii=False, indent=2) + "\n",
            )
        return {
            "id": spec.id,
            "name": spec.name,
            "registered": False,
            "removed": removed,
            "config_path": str(spec.config_path),
        }

    text = spec.config_path.read_text(encoding="utf-8")
    updated = text
    removed = False
    for alias in _KNOWN_ALIASES:
        pat = _toml_section_re(f"{spec.root_key}.{alias}")
        if pat.search(updated):
            updated = pat.sub("", updated)
            removed = True
    if removed:
        updated = re.sub(r"\n{3,}", "\n\n", updated).strip() + "\n"
        _atomic_write_text(spec.config_path, updated)
    return {
        "id": spec.id,
        "name": spec.name,
        "registered": False,
        "removed": removed,
        "config_path": str(spec.config_path),
    }


def register_all_detected_clients(
    *,
    mcp_url: str = DEFAULT_MCP_URL,
    bearer_token: str | None = None,
    home: Path | None = None,
    appdata: Path | None = None,
) -> dict[str, Any]:
    """Automatically register Fonekstra MCP into every AI client detected on this machine."""
    registered: list[dict[str, Any]] = []
    skipped: list[str] = []
    errors: list[dict[str, str]] = []

    for spec in _client_specs(home=home, appdata=appdata):
        if not _is_installed(spec):
            skipped.append(spec.id)
            continue
        try:
            res = register_mcp_client(
                spec.id,
                mcp_url=mcp_url,
                bearer_token=bearer_token,
                home=home,
                appdata=appdata,
            )
            registered.append(res)
        except Exception as exc:
            logger.warning("Auto MCP registration skipped for %s: %s", spec.id, exc)
            errors.append({"id": spec.id, "name": spec.name, "error": str(exc)})

    return {
        "mcp_url": mcp_url,
        "registered": registered,
        "registered_count": len(registered),
        "skipped_not_installed": skipped,
        "errors": errors,
    }
