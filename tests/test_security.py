"""Tests for optional AES-256-GCM vault encryption, auth gate, and MCP Bearer tokens."""

from __future__ import annotations

from pathlib import Path

from starlette.testclient import TestClient

from fonekstra._service import FonekstraService
from fonekstra._settings import FonekstraSettings
from fonekstra.web_api import create_fonekstra_app


def _make_app(tmp_path: Path):
    cfg = FonekstraSettings(
        portfolio_db=str(tmp_path / "portfolio.sqlite"),
        market_db=str(tmp_path / "market.duckdb"),
        attachments_dir=str(tmp_path / "attachments"),
        tefas_min_interval_seconds=0.0,
        kap_min_interval_seconds=0.0,
    )
    svc = FonekstraService(cfg)
    app = create_fonekstra_app(svc, start_sync=False, run_warmup=False)
    return svc, app


def test_vault_password_encrypt_lock_unlock_and_disable(tmp_path: Path) -> None:
    svc, app = _make_app(tmp_path)
    plain_path = tmp_path / "portfolio.sqlite"
    enc_path = tmp_path / "portfolio.sqlite.enc"

    with TestClient(app) as client:
        # Initially unlocked & open
        st0 = client.get("/api/v1/security/status").json()
        assert st0["password_enabled"] is False
        assert st0["locked"] is False

        # Create portfolio + transaction
        assert client.post("/api/v1/portfolios", json={"name": "Gizli"}).status_code == 201
        assert (
            client.post(
                "/api/v1/transactions",
                json={
                    "portfolio": "Gizli",
                    "fund_code": "AFT",
                    "tx_type": "BUY",
                    "tx_date": "2026-01-10",
                    "units": 100,
                    "unit_price": 1.25,
                },
            ).status_code
            == 201
        )

        # Enable password -> seals encrypted snapshot and sets session cookie
        r_en = client.post("/api/v1/security/password/enable", json={"password": "strong-password"})
        assert r_en.status_code == 200
        assert r_en.json()["password_enabled"] is True
        assert enc_path.is_file()

        # Lock -> removes plaintext portfolio.sqlite from disk
        r_lock = client.post("/api/v1/security/lock")
        assert r_lock.status_code == 200
        assert r_lock.json()["locked"] is True
        assert enc_path.is_file()
        assert not plain_path.exists()

        # API now blocks unauthenticated access
        assert client.get("/api/v1/portfolios").status_code == 401
        # Health stays public
        assert client.get("/health").status_code == 200

        # Wrong password rejected
        assert (
            client.post("/api/v1/security/unlock", json={"password": "wrong-password"}).status_code
            == 401
        )

        # Correct password unlocks and restores data intact
        r_un = client.post("/api/v1/security/unlock", json={"password": "strong-password"})
        assert r_un.status_code == 200
        assert r_un.json()["locked"] is False
        pfs = client.get("/api/v1/portfolios").json()["portfolios"]
        assert len(pfs) == 1 and pfs[0]["name"] == "Gizli"
        assert len(client.get("/api/v1/transactions").json()["transactions"]) == 1

        # Disable password restores plaintext & removes .enc
        r_dis = client.post(
            "/api/v1/security/password/disable", json={"password": "strong-password"}
        )
        assert r_dis.status_code == 200
        assert r_dis.json()["password_enabled"] is False
        assert plain_path.is_file()
        assert not enc_path.exists()


def test_mcp_bearer_token_lifecycle(tmp_path: Path) -> None:
    _svc, app = _make_app(tmp_path)
    with TestClient(app) as client:
        # Create token
        r_tok = client.post("/api/v1/security/tokens", json={"label": "Claude Desktop"})
        assert r_tok.status_code == 201
        tok_data = r_tok.json()
        raw_token = tok_data["token"]
        tid = tok_data["item"]["id"]
        assert raw_token.startswith("fk_")

        # Missing or bad token on /mcp rejected with 401
        assert client.post("/mcp", json={}).status_code == 401
        assert (
            client.post("/mcp", json={}, headers={"Authorization": "Bearer fk_invalid"}).status_code
            == 401
        )

        # Valid token passes middleware (reaches FastMCP handler, so != 401)
        r_ok = client.post("/mcp", json={}, headers={"Authorization": f"Bearer {raw_token}"})
        assert r_ok.status_code != 401

        # Revoke token -> rejected again
        assert client.delete(f"/api/v1/security/tokens/{tid}").status_code == 200
        # After last token revoked and password disabled, auth is open again
        st = client.get("/api/v1/security/status").json()
        assert st["mcp_token_count"] == 0
        assert st["mcp_auth_required"] is False
