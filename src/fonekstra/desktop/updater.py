"""Privacy-first update checker (GitHub Releases + PyPI fallback) and self-update helper."""

from __future__ import annotations

import logging
import re
import shutil
import subprocess
import threading
import time
from typing import Any

import httpx

from fonekstra import __version__
from fonekstra.desktop.autostart import is_frozen_bundle

logger = logging.getLogger(__name__)

GITHUB_REPO = "semudu/fonekstra"
GITHUB_RELEASES_URL = f"https://github.com/{GITHUB_REPO}/releases/latest"
_GITHUB_API_URL = f"https://api.github.com/repos/{GITHUB_REPO}/releases/latest"
_PYPI_API_URL = "https://pypi.org/pypi/fonekstra/json"

_CACHE_LOCK = threading.RLock()
_UPDATE_CACHE: dict[str, Any] = {"ts": 0.0, "data": None}
_CACHE_TTL_S = 6 * 3600.0


def _parse_version(raw: str) -> tuple[int, ...]:
    nums = re.findall(r"\d+", str(raw or ""))
    return tuple(int(n) for n in nums[:4]) if nums else (0,)


def _is_newer(latest: str, current: str) -> bool:
    return _parse_version(latest) > _parse_version(current)


def check_for_updates(*, force: bool = False) -> dict[str, Any]:
    """Check GitHub Releases (fallback PyPI) for a newer Fonekstra version. Zero telemetry."""
    now_m = time.monotonic()
    with _CACHE_LOCK:
        if (
            not force
            and _UPDATE_CACHE["data"] is not None
            and (now_m - float(_UPDATE_CACHE["ts"])) < _CACHE_TTL_S
        ):
            return dict(_UPDATE_CACHE["data"])

    result: dict[str, Any] = {
        "current_version": __version__,
        "latest_version": __version__,
        "update_available": False,
        "release_url": GITHUB_RELEASES_URL,
        "release_notes": "",
        "published_at": None,
        "source": "local",
        "can_self_update": not is_frozen_bundle() and bool(shutil.which("uv")),
        "checked_ok": False,
    }

    try:
        with httpx.Client(timeout=6.0, follow_redirects=True) as client:
            r = client.get(
                _GITHUB_API_URL,
                headers={"Accept": "application/vnd.github+json", "User-Agent": f"fonekstra/{__version__}"},
            )
            if r.status_code == 200:
                payload = r.json()
                tag = str(payload.get("tag_name") or "").lstrip("vV").strip()
                if tag:
                    result["latest_version"] = tag
                    result["update_available"] = _is_newer(tag, __version__)
                    result["release_url"] = str(payload.get("html_url") or GITHUB_RELEASES_URL)
                    result["release_notes"] = str(payload.get("body") or "")[:1200]
                    result["published_at"] = payload.get("published_at")
                    result["source"] = "github"
                    result["checked_ok"] = True
            else:
                rp = client.get(_PYPI_API_URL)
                if rp.status_code == 200:
                    ver = str((rp.json().get("info") or {}).get("version") or "").strip()
                    if ver:
                        result["latest_version"] = ver
                        result["update_available"] = _is_newer(ver, __version__)
                        result["release_url"] = "https://pypi.org/project/fonekstra/"
                        result["source"] = "pypi"
                        result["checked_ok"] = True
    except Exception as exc:
        logger.debug("Update check skipped: %s", exc)
        result["error"] = str(exc)

    with _CACHE_LOCK:
        _UPDATE_CACHE["ts"] = now_m
        _UPDATE_CACHE["data"] = dict(result)
    return result


def run_cli_update() -> dict[str, Any]:
    """Upgrade Fonekstra via ``uv tool upgrade`` (when installed via uv) or report installer URL."""
    if is_frozen_bundle():
        return {
            "updated": False,
            "method": "installer",
            "message": f"Yeni sürüm kurulum paketini indirip üzerine kurabilirsin: {GITHUB_RELEASES_URL}",
            "release_url": GITHUB_RELEASES_URL,
        }
    uv_bin = shutil.which("uv")
    if not uv_bin:
        return {
            "updated": False,
            "method": "manual",
            "message": "Güncellemek için: pip install -U fonekstra veya GitHub Releases sayfasından yeni kurulumu indirin.",
            "release_url": GITHUB_RELEASES_URL,
        }
    proc = subprocess.run(
        [uv_bin, "tool", "upgrade", "fonekstra"],
        capture_output=True,
        text=True,
        check=False,
    )
    ok = proc.returncode == 0
    return {
        "updated": ok,
        "method": "uv",
        "stdout": proc.stdout.strip(),
        "stderr": proc.stderr.strip(),
        "release_url": GITHUB_RELEASES_URL,
    }
