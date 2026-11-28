"""Конфигурация панели, пароли, сессии."""
import hashlib
import hmac
import json
import os
import secrets
import threading
import time
from pathlib import Path

CONFIG_NAME = "panel.json"
PBKDF2_ROUNDS = 200_000


def _hash(password: str, salt: bytes = None, rounds: int = PBKDF2_ROUNDS):
    salt = salt or secrets.token_bytes(16)
    dk = hashlib.pbkdf2_hmac("sha256", password.encode(), salt, rounds)
    return f"pbkdf2_sha256${rounds}${salt.hex()}${dk.hex()}"


def verify(password: str, stored: str) -> bool:
    try:
        algo, rounds, salt, digest = stored.split("$")
    except ValueError:
        return False
    calc = hashlib.pbkdf2_hmac("sha256", password.encode(), bytes.fromhex(salt), int(rounds))
    return hmac.compare_digest(calc.hex(), digest)


class Panel:
    def __init__(self, data_dir: str):
        self.data_dir = Path(data_dir)
        self.data_dir.mkdir(parents=True, exist_ok=True)
        self.path = self.data_dir / CONFIG_NAME
        self._lock = threading.Lock()
        self._sessions = {}
        self.config = self._load()
        self._tasks = None

    def _load(self):
        if self.path.exists():
            try:
                return json.loads(self.path.read_text(encoding="utf-8"))
            except Exception:
                pass
        return {"version": 1, "configured": False}

    def save(self):
        with self._lock:
            tmp = self.path.with_suffix(".tmp")
            tmp.write_text(json.dumps(self.config, ensure_ascii=False, indent=2), encoding="utf-8")
            tmp.replace(self.path)

    @property
    def configured(self):
        return bool(self.config.get("configured"))

    def setup(self, name, password, engine, public_host=None, port=None):
        self.config.update({
            "configured": True,
            "name": name or "Мой мир",
            "engine": engine,
            "password": _hash(password),
            "public_host": public_host or "",
            "port": port,
            "created_at": int(time.time()),
        })
        self.save()

    def update_setting(self, **kw):
        for k in ("name", "public_host", "port", "motd", "description", "discord_url"):
            if k in kw and kw[k] is not None:
                self.config[k] = kw[k]
        self.save()

    def change_password(self, password):
        self.config["password"] = _hash(password)
        self._sessions.clear()
        self.save()

    # --- сессии ---
    def login(self, password):
        stored = self.config.get("password", "")
        if not verify(password, stored):
            return None
        token = secrets.token_urlsafe(32)
        self._sessions[token] = time.time() + 7 * 86400
        return token

    def check(self, token):
        exp = self._sessions.get(token)
        if not exp or exp < time.time():
            self._sessions.pop(token, None)
            return False
        return True

    def logout(self, token):
        self._sessions.pop(token, None)
