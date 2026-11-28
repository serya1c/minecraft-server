"""Java Edition: Paper (или любой совместимый jar) + RCON."""
import json
import os
import re
import socket
import struct
import urllib.request
from pathlib import Path

from .base import BaseEngine, EngineError

PAPER_API = "https://api.papermc.io/v2/projects/paper"


class RconError(EngineError):
    pass


class Rcon:
    def __init__(self, host="127.0.0.1", port=25575, password=""):
        self.host, self.port, self.password = host, port, password
        self.rid = 0

    def _pack(self, typ, body):
        self.rid += 1
        payload = struct.pack("<ii", self.rid, typ) + body.encode() + b"\x00\x00"
        return struct.pack("<i", len(payload)) + payload

    def _read(self, sock):
        raw = self._recv(sock, 4)
        (length,) = struct.unpack("<i", raw)
        data = self._recv(sock, length)
        rid, typ = struct.unpack("<ii", data[:8])
        return rid, typ, data[8:-2].decode("utf-8", "replace")

    @staticmethod
    def _recv(sock, n):
        buf = b""
        while len(buf) < n:
            chunk = sock.recv(n - len(buf))
            if not chunk:
                raise RconError("соединение RCON закрыто")
            buf += chunk
        return buf

    def command(self, cmd):
        with socket.create_connection((self.host, self.port), timeout=5) as s:
            s.sendall(self._pack(3, self.password))
            rid, typ, _ = self._read(s)
            if rid == -1:
                raise RconError("неверный пароль RCON")
            s.sendall(self._pack(2, cmd))
            return self._read(s)[2]


class JavaEngine(BaseEngine):
    kind = "java"
    label = "Java (Paper)"
    default_port = 25565
    protocol = "tcp"
    rcon_port = 25575

    def jar_path(self):
        return self.server_dir / "server.jar"

    def is_installed(self):
        return self.jar_path().exists()

    def installed_version(self):
        marker = self.server_dir / ".version"
        return marker.read_text().strip() if marker.exists() else None

    # --- установка ---
    def install(self, version: str = None):
        if not version:
            version = latest_paper_version()
        build = latest_paper_build(version)
        name = build["downloads"]["application"]["name"]
        url = f"{PAPER_API}/versions/{version}/builds/{build['build']}/downloads/{name}"
        req = urllib.request.Request(url, headers={"User-Agent": "CraftHearth/0.1"})
        with urllib.request.urlopen(req, timeout=120) as r, open(self.jar_path(), "wb") as fh:
            fh.write(r.read())
        (self.server_dir / ".version").write_text(version)
        self._ensure_files()
        return version

    def _ensure_files(self):
        (self.server_dir / "eula.txt").write_text("eula=true\n", encoding="utf-8")
        p = self.props_path()
        if not p.exists():
            p.write_text(
                "server-port=25565\nmotd=CraftHearth\ngamemode=survival\ndifficulty=easy\n"
                "max-players=10\nonline-mode=true\nwhite-list=true\nenable-rcon=true\n"
                "rcon.port=25575\nrcon.password=crafthearth\nlevel-name=world\n",
                encoding="utf-8")
        (self.server_dir / "banned-ips.json").touch()
        (self.server_dir / "banned-players.json").touch()
        (self.server_dir / "whitelist.json").touch()
        (self.server_dir / "ops.json").touch()

    # --- запуск ---
    def start(self):
        if self.is_running():
            return "уже запущен"
        if not self.is_installed():
            raise EngineError("сервер не установлен")
        self._ensure_files()
        self._spawn(["java", "-Xms1G", "-Xmx2G", "-jar", "server.jar", "nogui"], self.server_dir)
        return "запущен"

    # --- команды ---
    def rcon(self):
        props = self.read_props()
        return Rcon(port=int(props.get("rcon.port", 25575)),
                    password=props.get("rcon.password", "crafthearth"))

    def command(self, text):
        if not self.is_running():
            raise EngineError("сервер не запущен")
        try:
            return self.rcon().command(text)
        except OSError:
            return super().command(text)

    def online_players(self):
        if not self.is_running():
            return []
        try:
            out = self.rcon().command("list")
        except Exception:
            return []
        m = re.search(r"players online:\s*(.*)$", out, re.I)
        if not m or not m.group(1).strip():
            return []
        names = [n.strip() for n in m.group(1).split(",") if n.strip()]
        return [{"name": n, "id": None} for n in names]

    # --- списки ---
    def _read_json(self, name):
        p = self.server_dir / name
        if not p.exists():
            return []
        try:
            return json.loads(p.read_text(encoding="utf-8") or "[]")
        except Exception:
            return []

    def whitelist(self):
        return self._read_json("whitelist.json")

    def ops(self):
        return self._read_json("ops.json")

    def banned(self):
        return self._read_json("banned-players.json")

    def status(self):
        st = super().status()
        st["version"] = self.installed_version()
        return st


def latest_paper_version():
    req = urllib.request.Request(f"{PAPER_API}", headers={"User-Agent": "CraftHearth/0.1"})
    data = json.loads(urllib.request.urlopen(req, timeout=30).read())
    return data["versions"][-1]


def latest_paper_build(version):
    url = f"{PAPER_API}/versions/{version}/builds"
    req = urllib.request.Request(url, headers={"User-Agent": "CraftHearth/0.1"})
    builds = json.loads(urllib.request.urlopen(req, timeout=30).read())["builds"]
    return builds[-1]
