"""Bedrock Dedicated Server (BDS)."""
import json
import os
import re
import shutil
import zipfile
from pathlib import Path

from .base import BaseEngine, EngineError

DOWNLOAD = "https://www.minecraft.net/bedrockdedicatedserver/bin-linux/bedrock-server-{version}.zip"


class BedrockEngine(BaseEngine):
    kind = "bedrock"
    label = "Bedrock (BDS)"
    default_port = 19132
    protocol = "udp"

    # --- установка ---
    def installed_version(self):
        marker = self.server_dir / ".version"
        if marker.exists():
            return marker.read_text().strip() or None
        return None

    def is_installed(self):
        return (self.server_dir / "bedrock_server").exists()

    def install(self, version: str):
        import urllib.request
        if not version:
            raise EngineError("не указана версия BDS")
        url = DOWNLOAD.format(version=version)
        tmp = self.dir / f"bds-{version}.zip"
        req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0", "Accept": "*/*"})
        with urllib.request.urlopen(req, timeout=120) as r, open(tmp, "wb") as fh:
            shutil.copyfileobj(r, fh)
        if tmp.stat().st_size < 1_000_000:
            raise EngineError("сервер вернул не архив — вероятно, версия недоступна")
        target = self.server_dir
        target.mkdir(parents=True, exist_ok=True)
        with zipfile.ZipFile(tmp) as z:
            z.extractall(target)
        tmp.unlink(missing_ok=True)
        os.chmod(target / "bedrock_server", 0o755)
        (target / ".version").write_text(version)
        self._ensure_props()
        return version

    def _ensure_props(self):
        p = self.props_path()
        if not p.exists():
            p.write_text(
                "server-name=CraftHearth\n"
                "gamemode=survival\ndifficulty=easy\nallow-cheats=false\n"
                "max-players=10\nonline-mode=true\nallow-list=true\n"
                "player-idle-timeout=30\nview-distance=32\ntick-distance=4\n"
                "level-name=worlds/Bedrock level\nserver-port=19132\n"
                "server-udp-ports=19132\n"
                "server-portv6=19133\n", encoding="utf-8")

    # --- запуск ---
    def start(self):
        if self.is_running():
            return "уже запущен"
        if not self.is_installed():
            raise EngineError("сервер не установлен")
        env = dict(os.environ, LD_LIBRARY_PATH=str(self.server_dir))
        self._spawn([str(self.server_dir / "bedrock_server")], self.server_dir)
        return "запущен"

    # --- игроки ---
    def online_players(self):
        players = []
        for line in self._last_lines[-400:]:
            m = re.search(r"Player connected: ([^,]+), xuid: (\d+)", line)
            if m:
                players.append({"name": m.group(1), "id": m.group(2)})
                continue
            m = re.search(r"Player disconnected: ([^,]+), xuid: (\d+)", line)
            if m:
                players = [p for p in players if p["id"] != m.group(2)]
        return players

    # --- allowlist / permissions ---
    def _read_json(self, name, default):
        p = self.server_dir / name
        if not p.exists():
            return default
        try:
            return json.loads(p.read_text(encoding="utf-8") or "[]")
        except Exception:
            return default

    def allowlist(self):
        return self._read_json("allowlist.json", [])

    def save_allowlist(self, entries):
        (self.server_dir / "allowlist.json").write_text(
            json.dumps(entries, ensure_ascii=False, indent=2), encoding="utf-8")
        return entries

    def permissions(self):
        return self._read_json("permissions.json", [])

    def save_permissions(self, entries):
        (self.server_dir / "permissions.json").write_text(
            json.dumps(entries, ensure_ascii=False, indent=2), encoding="utf-8")
        return entries

    def status(self):
        st = super().status()
        st["version"] = self.installed_version()
        return st
