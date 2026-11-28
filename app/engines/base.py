"""Общий интерфейс движка сервера."""
import os
import shutil
import subprocess
import threading
import time
from pathlib import Path


class EngineError(RuntimeError):
    pass


class BaseEngine:
    kind = "base"
    label = "Minecraft"
    default_port = 0
    protocol = "tcp"

    def __init__(self, data_dir: str):
        self.dir = Path(data_dir)
        self.server_dir = self.dir / "server"
        self.logs_dir = self.dir / "logs"
        self.backups_dir = self.dir / "backups"
        for p in (self.dir, self.server_dir, self.logs_dir, self.backups_dir):
            p.mkdir(parents=True, exist_ok=True)
        self._proc = None
        self._lock = threading.Lock()
        self._log_path = self.logs_dir / "server.log"
        self._console_log = self.logs_dir / "console.log"
        self._last_lines = []

    # --- процесс ---
    def is_running(self) -> bool:
        p = self._proc
        return bool(p and p.poll() is None)

    def _spawn(self, argv, cwd):
        self._log_path.parent.mkdir(parents=True, exist_ok=True)
        log = open(self._log_path, "ab", buffering=0)
        self._proc = subprocess.Popen(
            argv, cwd=str(cwd), stdin=subprocess.PIPE, stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT, bufsize=0, start_new_session=True)
        threading.Thread(target=self._pump, args=(self._proc, log), daemon=True).start()
        return self._proc

    def _pump(self, proc, log):
        for raw in iter(proc.stdout.readline, b""):
            line = raw.decode("utf-8", "replace").rstrip()
            log.write(raw)
            self._last_lines.append(line)
            if len(self._last_lines) > 400:
                del self._last_lines[:-400]
            with open(self._console_log, "a", encoding="utf-8") as fh:
                fh.write(time.strftime("%H:%M:%S ") + line + "\n")
        proc.wait()

    def command(self, text: str) -> str:
        if not self.is_running():
            raise EngineError("сервер не запущен")
        self._proc.stdin.write((text.strip() + "\n").encode())
        self._proc.stdin.flush()
        return "отправлено"

    def stop(self, timeout=60):
        if not self.is_running():
            return "уже остановлен"
        try:
            self.command("stop")
        except EngineError:
            pass
        try:
            self._proc.wait(timeout=timeout)
        except subprocess.TimeoutExpired:
            self._proc.kill()
        return "остановлен"

    def log_tail(self, lines=200):
        out = []
        for path in (self._log_path,):
            if path.exists():
                with open(path, "r", errors="replace") as fh:
                    out = fh.readlines()[-lines:]
        return [x.rstrip("\n") for x in out]

    # --- свойства ---
    def props_path(self) -> Path:
        return self.server_dir / "server.properties"

    def read_props(self) -> dict:
        p = self.props_path()
        data = {}
        if p.exists():
            for line in p.read_text(encoding="utf-8", errors="replace").splitlines():
                if not line or line.lstrip().startswith("#") or "=" not in line:
                    continue
                k, v = line.split("=", 1)
                data[k.strip()] = v.strip()
        return data

    def write_props(self, changes: dict):
        p = self.props_path()
        lines = p.read_text(encoding="utf-8").splitlines() if p.exists() else []
        seen = set()
        out = []
        for line in lines:
            if "=" in line and not line.lstrip().startswith("#"):
                k = line.split("=", 1)[0].strip()
                if k in changes:
                    out.append(f"{k}={changes[k]}")
                    seen.add(k)
                    continue
            out.append(line)
        for k, v in changes.items():
            if k not in seen:
                out.append(f"{k}={v}")
        p.write_text("\n".join(out) + "\n", encoding="utf-8")

    # --- бэкапы ---
    def backup(self, name=None):
        import tarfile
        ts = time.strftime("%Y%m%d-%H%M%S")
        name = name or f"backup-{ts}"
        dest = self.backups_dir / f"{name}.tar.gz"
        with tarfile.open(dest, "w:gz") as tar:
            tar.add(self.server_dir, arcname="server")
        return dest

    def restore(self, archive: str):
        import tarfile
        path = self.backups_dir / archive
        if not path.exists():
            raise EngineError("архив не найден")
        self.stop()
        shutil.rmtree(self.server_dir, ignore_errors=True)
        self.server_dir.mkdir(parents=True, exist_ok=True)
        with tarfile.open(path, "r:gz") as tar:
            tar.extractall(self.dir)
        if self.kind == "java":
            (self.server_dir / "eula.txt").write_text("eula=true\n")
        return "восстановлено"

    def status(self):
        return {
            "engine": self.kind,
            "label": self.label,
            "running": self.is_running(),
            "installed": self.is_installed(),
            "players": self.online_players(),
            "port": self.default_port,
            "protocol": self.protocol,
        }

    def is_installed(self) -> bool:
        raise NotImplementedError

    def online_players(self):
        raise NotImplementedError
