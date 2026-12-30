"""Optional local AES-256-GCM vault encryption (scrypt) and MCP Bearer token auth."""

from __future__ import annotations

import base64
import gc
import hashlib
import hmac
import json
import logging
import os
import secrets
import threading
from datetime import datetime, timezone
from pathlib import Path
from typing import TYPE_CHECKING, Any

from cryptography.hazmat.primitives.ciphers.aead import AESGCM

if TYPE_CHECKING:
    from fonekstra._db import PortfolioDB

logger = logging.getLogger(__name__)

_SCRYPT_N = 2**14
_SCRYPT_R = 8
_SCRYPT_P = 1
_SENTINEL = b"fonekstra-vault-v1-ok"
_NONCE_LEN = 12


def _now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


def _derive_key(password: str, salt: bytes) -> bytes:
    return hashlib.scrypt(
        password.encode("utf-8"),
        salt=salt,
        n=_SCRYPT_N,
        r=_SCRYPT_R,
        p=_SCRYPT_P,
        dklen=32,
    )


def _encrypt_bytes(key: bytes, plaintext: bytes) -> bytes:
    nonce = os.urandom(_NONCE_LEN)
    ct = AESGCM(key).encrypt(nonce, plaintext, None)
    return nonce + ct


def _decrypt_bytes(key: bytes, blob: bytes) -> bytes:
    if len(blob) <= _NONCE_LEN:
        raise ValueError("Şifreli kasa dosyası bozuk")
    nonce, ct = blob[:_NONCE_LEN], blob[_NONCE_LEN:]
    return AESGCM(key).decrypt(nonce, ct, None)


def _sha256_hex(raw: str) -> str:
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()


class SecurityManager:
    """Manages optional personal SQLite encryption and SHA-256 hashed MCP Bearer tokens."""

    def __init__(self, portfolio_db_path: Path) -> None:
        self.portfolio_db_path = portfolio_db_path.expanduser().resolve()
        self.enc_path = Path(str(self.portfolio_db_path) + ".enc")
        self.config_path = self.portfolio_db_path.parent / "security.json"
        self._lock = threading.RLock()
        self._master_key: bytes | None = None
        self._sessions: set[str] = set()
        self._cfg: dict[str, Any] = self._load_cfg()

    def _default_cfg(self) -> dict[str, Any]:
        return {
            "enabled": False,
            "salt_b64": None,
            "key_check_b64": None,
            "mcp_tokens": [],
        }

    def _load_cfg(self) -> dict[str, Any]:
        if not self.config_path.is_file():
            return self._default_cfg()
        try:
            data = json.loads(self.config_path.read_text(encoding="utf-8"))
            if isinstance(data, dict):
                return {**self._default_cfg(), **data}
        except Exception as exc:
            logger.warning("Failed to read security.json: %s", exc)
        return self._default_cfg()

    def _save_cfg(self) -> None:
        self.config_path.parent.mkdir(parents=True, exist_ok=True)
        tmp = Path(str(self.config_path) + ".tmp")
        tmp.write_text(json.dumps(self._cfg, ensure_ascii=False, indent=2), encoding="utf-8")
        os.replace(tmp, self.config_path)

    def _verify_password_key(self, password: str) -> bytes:
        salt_b64 = self._cfg.get("salt_b64")
        check_b64 = self._cfg.get("key_check_b64")
        if not salt_b64 or not check_b64:
            raise ValueError("Parola yapılandırması bulunamadı")
        salt = base64.b64decode(salt_b64)
        key = _derive_key(password, salt)
        try:
            dec = _decrypt_bytes(key, base64.b64decode(check_b64))
        except Exception as exc:
            raise ValueError("Parola hatalı") from exc
        if not hmac.compare_digest(dec, _SENTINEL):
            raise ValueError("Parola hatalı")
        return key

    def _remove_plaintext_db_files(self) -> None:
        for suffix in ("", "-wal", "-shm"):
            p = Path(str(self.portfolio_db_path) + suffix)
            if p.exists():
                try:
                    p.unlink()
                except OSError:
                    gc.collect()
                    p.unlink()

    def _seal_db_file(self, key: bytes, db: PortfolioDB) -> None:
        # Flush SQLite WAL into main db file before encrypting
        try:
            db.checkpoint()
        except Exception as exc:
            logger.debug("WAL checkpoint skipped: %s", exc)

        db.close()
        if self.portfolio_db_path.is_file():
            plaintext = self.portfolio_db_path.read_bytes()
            encrypted = _encrypt_bytes(key, plaintext)
            tmp_enc = Path(str(self.enc_path) + ".tmp")
            tmp_enc.write_bytes(encrypted)
            os.replace(tmp_enc, self.enc_path)

    def seal_snapshot(self, db: PortfolioDB) -> None:
        """Atomically update the encrypted ``.enc`` snapshot while the vault remains unlocked."""
        with self._lock:
            if not self._cfg.get("enabled") or self._master_key is None:
                return
            tmp_plain = Path(str(self.enc_path) + ".bak.tmp")
            tmp_enc = Path(str(self.enc_path) + ".tmp")
            try:
                if not db.checkpoint_and_backup(tmp_plain):
                    return
                plaintext = tmp_plain.read_bytes()
                encrypted = _encrypt_bytes(self._master_key, plaintext)
                tmp_enc.write_bytes(encrypted)
                os.replace(tmp_enc, self.enc_path)
            except Exception as exc:
                logger.warning("Encrypted vault snapshot update failed: %s", exc)
            finally:
                tmp_plain.unlink(missing_ok=True)
                tmp_enc.unlink(missing_ok=True)

    def is_password_enabled(self) -> bool:
        with self._lock:
            return bool(self._cfg.get("enabled"))

    def is_locked(self) -> bool:
        with self._lock:
            return bool(self._cfg.get("enabled")) and self._master_key is None

    def has_mcp_tokens(self) -> bool:
        with self._lock:
            return bool(self._cfg.get("mcp_tokens"))

    def status(self, *, session_token: str | None = None) -> dict[str, Any]:
        with self._lock:
            tokens_pub = [
                {
                    "id": t["id"],
                    "label": t["label"],
                    "prefix": t["prefix"],
                    "created_at": t.get("created_at"),
                    "last_used_at": t.get("last_used_at"),
                }
                for t in self._cfg.get("mcp_tokens", [])
            ]
            enabled = bool(self._cfg.get("enabled"))
            locked = enabled and self._master_key is None
            authenticated = (
                True
                if not enabled
                else (not locked and bool(session_token and session_token in self._sessions))
            )
            return {
                "password_enabled": enabled,
                "locked": locked,
                "authenticated": authenticated,
                "vault_encrypted_on_disk": self.enc_path.is_file(),
                "mcp_token_count": len(tokens_pub),
                "mcp_auth_required": enabled or len(tokens_pub) > 0,
                "mcp_tokens": tokens_pub,
            }

    def enable_password(self, password: str, db: PortfolioDB) -> str:
        if not password or len(password) < 6:
            raise ValueError("Parola en az 6 karakter olmalıdır")
        with self._lock:
            if self._cfg.get("enabled"):
                raise ValueError("Parola kilidi zaten etkin")
            salt = os.urandom(16)
            key = _derive_key(password, salt)
            check_blob = _encrypt_bytes(key, _SENTINEL)

            # Seal a backup encrypted snapshot while keeping DB open for active session
            self._seal_db_file(key, db)
            db.open()

            self._cfg["enabled"] = True
            self._cfg["salt_b64"] = base64.b64encode(salt).decode("ascii")
            self._cfg["key_check_b64"] = base64.b64encode(check_blob).decode("ascii")
            self._save_cfg()

            self._master_key = key
            sess = secrets.token_urlsafe(32)
            self._sessions.add(sess)
            return sess

    def disable_password(self, current_password: str, db: PortfolioDB) -> None:
        with self._lock:
            if not self._cfg.get("enabled"):
                return
            key = self._verify_password_key(current_password)
            # Ensure plaintext DB is present on disk
            if not self.portfolio_db_path.is_file() and self.enc_path.is_file():
                plaintext = _decrypt_bytes(key, self.enc_path.read_bytes())
                self.portfolio_db_path.parent.mkdir(parents=True, exist_ok=True)
                self.portfolio_db_path.write_bytes(plaintext)
            db.open()
            if self.enc_path.is_file():
                self.enc_path.unlink(missing_ok=True)
            self._cfg["enabled"] = False
            self._cfg["salt_b64"] = None
            self._cfg["key_check_b64"] = None
            self._save_cfg()
            self._master_key = None
            self._sessions.clear()

    def unlock(self, password: str, db: PortfolioDB) -> str:
        with self._lock:
            if not self._cfg.get("enabled"):
                db.open()
                return ""
            key = self._verify_password_key(password)
            if self.enc_path.is_file() and not self.portfolio_db_path.is_file():
                plaintext = _decrypt_bytes(key, self.enc_path.read_bytes())
                self.portfolio_db_path.parent.mkdir(parents=True, exist_ok=True)
                self.portfolio_db_path.write_bytes(plaintext)
            db.open()
            self._master_key = key
            sess = secrets.token_urlsafe(32)
            self._sessions.add(sess)
            return sess

    def lock(self, db: PortfolioDB) -> None:
        with self._lock:
            if not self._cfg.get("enabled"):
                return
            if self._master_key is not None:
                self._seal_db_file(self._master_key, db)
                self._remove_plaintext_db_files()
            else:
                db.close()
            self._master_key = None
            self._sessions.clear()

    def seal_on_shutdown(self, db: PortfolioDB) -> None:
        with self._lock:
            if self._cfg.get("enabled") and self._master_key is not None:
                try:
                    self.lock(db)
                except Exception as exc:
                    logger.warning("Failed to seal encrypted vault on shutdown: %s", exc)
            else:
                db.close()

    def validate_session(self, token: str | None) -> bool:
        with self._lock:
            if not self._cfg.get("enabled"):
                return True
            if self._master_key is None or not token:
                return False
            return token in self._sessions

    def create_mcp_token(self, label: str = "MCP İstemci") -> dict[str, Any]:
        clean_label = label.strip() or "MCP İstemci"
        raw_token = "fk_" + secrets.token_urlsafe(32)
        item = {
            "id": secrets.token_hex(6),
            "label": clean_label,
            "prefix": raw_token[:10] + "…",
            "token_hash": _sha256_hex(raw_token),
            "created_at": _now_iso(),
            "last_used_at": None,
        }
        with self._lock:
            tokens = list(self._cfg.get("mcp_tokens", []))
            tokens.append(item)
            self._cfg["mcp_tokens"] = tokens
            self._save_cfg()
        return {
            "token": raw_token,
            "item": {
                "id": item["id"],
                "label": item["label"],
                "prefix": item["prefix"],
                "created_at": item["created_at"],
                "last_used_at": None,
            },
        }

    def revoke_mcp_token(self, token_id: str) -> bool:
        with self._lock:
            tokens = list(self._cfg.get("mcp_tokens", []))
            kept = [t for t in tokens if t.get("id") != token_id]
            if len(kept) == len(tokens):
                return False
            self._cfg["mcp_tokens"] = kept
            self._save_cfg()
            return True

    def verify_mcp_bearer(self, auth_header: str | None) -> bool:
        with self._lock:
            tokens = self._cfg.get("mcp_tokens", [])
            if not tokens and not self._cfg.get("enabled"):
                return True
            if not auth_header or not auth_header.lower().startswith("bearer "):
                return False
            candidate = auth_header[7:].strip()
            if not candidate:
                return False
            cand_hash = _sha256_hex(candidate)
            for t in tokens:
                stored = str(t.get("token_hash") or "")
                if stored and hmac.compare_digest(cand_hash, stored):
                    t["last_used_at"] = _now_iso()
                    self._save_cfg()
                    return True
            return False
