"""Клиентские наборы: аддоны/паки для Bedrock, плагины и ресурспаки для Java."""
import json
import shutil
import time
import zipfile
from pathlib import Path

BEDROCK_TYPES = {".mcpack", ".mcaddon", ".zip"}


class PackManager:
    def __init__(self, engine):
        self.engine = engine
        self.root = Path(engine.server_dir)
        if engine.kind == "bedrock":
            self.behavior = self.root / "behavior_packs"
            self.resource = self.root / "resource_packs"
            self.disabled = self.root / "disabled_packs"
            for p in (self.behavior, self.resource, self.disabled):
                p.mkdir(parents=True, exist_ok=True)
        else:
            self.plugins = self.root / "plugins"
            self.disabled = self.root / "plugins-disabled"
            for p in (self.plugins, self.disabled):
                p.mkdir(parents=True, exist_ok=True)

    # --- список ---
    def _dirs(self):
        if self.engine.kind == "bedrock":
            return [("behavior", self.behavior), ("resource", self.resource)]
        return [("plugin", self.plugins)]

    def list(self):
        out = []
        for kind, folder in self._dirs():
            if not folder.exists():
                continue
            for entry in sorted(folder.iterdir()):
                if entry.name.startswith("."):
                    continue
                size = 0
                if entry.is_dir():
                    for f in entry.rglob("*"):
                        if f.is_file():
                            size += f.stat().st_size
                    label = entry.name
                    version = _manifest_version(entry)
                else:
                    size = entry.stat().st_size
                    label = entry.stem
                    version = None
                out.append({"name": entry.name, "label": label, "kind": kind,
                            "size": size, "version": version, "enabled": True,
                            "mtime": int(entry.stat().st_mtime)})
        if self.disabled.exists():
            for entry in sorted(self.disabled.iterdir()):
                size = entry.stat().st_size if entry.is_file() else sum(
                    f.stat().st_size for f in entry.rglob("*") if f.is_file())
                out.append({"name": entry.name, "label": entry.stem if entry.is_file() else entry.name,
                            "kind": "disabled", "size": size, "version": None, "enabled": False,
                            "mtime": int(entry.stat().st_mtime)})
        return out

    # --- установка ---
    def install(self, filename: str, payload: bytes):
        safe = Path(filename).name
        suffix = Path(safe).suffix.lower()
        if self.engine.kind == "bedrock":
            if suffix not in BEDROCK_TYPES:
                raise ValueError("Bedrock принимает .mcpack, .mcaddon или .zip")
            return self._install_bedrock(safe, payload)
        if suffix != ".jar":
            raise ValueError("Java принимает .jar (плагин)")
        dest = self.plugins / safe
        dest.write_bytes(payload)
        return {"installed": safe, "kind": "plugin"}

    def _install_bedrock(self, filename, payload):
        tmp = self.root / (".upload-" + str(int(time.time())))
        tmp.write_bytes(payload)
        installed = []
        try:
            if not zipfile.is_zipfile(tmp):
                raise ValueError("файл не похож на архив пака")
            with zipfile.ZipFile(tmp) as z:
                names = z.namelist()
                # .mcaddon — несколько паков внутри
                manifests = [n for n in names if n.lower().endswith("manifest.json")]
                if len(manifests) > 1:
                    for i, man in enumerate(manifests):
                        prefix = man[: -len("manifest.json")]
                        kind = _manifest_type(z.read(man))
                        target = self.behavior if kind == "data" else self.resource
                        folder = target / f"{Path(filename).stem}-{i+1}"
                        folder.mkdir(parents=True, exist_ok=True)
                        for n in names:
                            if n.startswith(prefix) and not n.endswith("/"):
                                rel = n[len(prefix):]
                                out = folder / rel
                                out.parent.mkdir(parents=True, exist_ok=True)
                                out.write_bytes(z.read(n))
                        installed.append(str(folder.relative_to(self.root)))
                else:
                    kind = _manifest_type(z.read(manifests[0])) if manifests else "resources"
                    target = self.behavior if kind == "data" else self.resource
                    folder = target / Path(filename).stem
                    folder.mkdir(parents=True, exist_ok=True)
                    z.extractall(folder)
                    installed.append(str(folder.relative_to(self.root)))
        finally:
            tmp.unlink(missing_ok=True)
        return {"installed": installed}

    # --- вкл/выкл и удаление ---
    def toggle(self, name, enabled):
        for kind, folder in self._dirs():
            entry = folder / name
            if entry.exists():
                if not enabled:
                    shutil.move(str(entry), str(self.disabled / name))
                    return {"name": name, "enabled": False}
                return {"name": name, "enabled": True}
        entry = self.disabled / name
        if entry.exists() and enabled:
            if self.engine.kind == "bedrock":
                target = self.resource if (entry / "manifest.json").exists() else self.behavior
                shutil.move(str(entry), str(target / name))
            else:
                shutil.move(str(entry), str(self.plugins / name))
            return {"name": name, "enabled": True}
        raise ValueError("пак не найден")

    def remove(self, name):
        for _, folder in self._dirs():
            entry = folder / name
            if entry.exists():
                shutil.rmtree(entry) if entry.is_dir() else entry.unlink()
                return True
        entry = self.disabled / name
        if entry.exists():
            shutil.rmtree(entry) if entry.is_dir() else entry.unlink()
            return True
        return False


def _manifest_type(raw: bytes) -> str:
    try:
        data = json.loads(raw.decode("utf-8", "replace"))
    except Exception:
        return "resources"
    for module in data.get("modules", []):
        if str(module.get("type", "")).lower() == "data":
            return "data"
    return "resources"


def _manifest_version(folder: Path):
    m = folder / "manifest.json"
    if not m.exists():
        return None
    try:
        data = json.loads(m.read_text(encoding="utf-8", errors="replace"))
        v = data.get("header", {}).get("version")
        return ".".join(str(x) for x in v) if isinstance(v, list) else v
    except Exception:
        return None
