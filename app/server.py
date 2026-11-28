"""CraftHearth — HTTP-сервер панели (stdlib, без внешних зависимостей)."""
import json
import mimetypes
import os
import socket
import threading
import time
import urllib.parse
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

from engines import get_engine
from panel import Panel
from props import schema, coerce
from resources import snapshot, load_average
from tasks import TaskRunner
from packs import PackManager
import updates

ROOT = Path(__file__).resolve().parent
STATIC = ROOT / "static"
DATA_DIR = Path(os.environ.get("DATA_DIR", "/data"))
PORT = int(os.environ.get("PANEL_PORT", "8093"))
VERSION = "0.1.0"

app = None


class App:
    def __init__(self):
        self.panel = Panel(str(DATA_DIR))
        self.engine = None
        self.packs = None
        self.tasks = TaskRunner(str(DATA_DIR), lambda: self.engine, self.event)
        self.events_path = DATA_DIR / "events.jsonl"
        self._build_engine()

    def _build_engine(self):
        cfg = self.panel.config
        kind = cfg.get("engine")
        if kind:
            self.engine = get_engine(kind, data_dir=str(DATA_DIR))
            self.packs = PackManager(self.engine)
            if cfg.get("port"):
                self.engine.default_port = int(cfg["port"])
            self.sync_name()
            if cfg.get("autostart", True) and self.engine.is_installed():
                try:
                    self.engine.start()
                    self.event("start", "сервер поднят автоматически после старта панели")
                except Exception as exc:
                    self.event("error", f"автостарт: {exc}")

    def sync_name(self):
        """Имя мира — единый источник правды: panel.json:name."""
        name = (self.panel.config.get("name") or "").strip()
        if not name or not self.engine:
            return
        try:
            props = self.engine.read_props()
        except Exception:
            return
        key = "server-name" if self.engine.kind == "bedrock" else "motd"
        if props.get(key) != name:
            try:
                self.engine.write_props({key: name})
            except Exception:
                pass

    def address(self):
        cfg = self.panel.config
        host = (cfg.get("public_host") or "").strip()
        port = cfg.get("port") or (self.engine.default_port if self.engine else None)
        if not host:
            return ""
        if not port:
            return host
        return f"{host}:{port}"

    def render_landing(self):
        import html as _html
        path = STATIC / "landing.html"
        if not path.exists():
            return "<!doctype html><meta charset=utf-8><title>CraftHearth</title><p>Страница ещё не готова."
        page = path.read_text(encoding="utf-8")
        cfg = self.panel.config
        discord = (cfg.get("discord_url") or "").strip()
        discord_html = ""
        if discord:
            safe = _html.escape(discord, quote=True)
            discord_html = (f'<a class="button" href="{safe}" target="_blank" rel="noopener noreferrer">'
                            'Мы в Discord</a>')
        engine = cfg.get("engine") or ""
        label = {"bedrock": "Bedrock Edition", "java": "Java Edition"}.get(engine, "Minecraft")
        values = {
            "SITE_TITLE": _html.escape(cfg.get("name") or "Наш мир"),
            "SITE_DESCRIPTION": _html.escape(cfg.get("description") or ""),
            "SITE_URL": "https://" + (cfg.get("public_host") or "localhost"),
            "ADDRESS": _html.escape(self.address()),
            "ENGINE_LABEL": label,
            "PROTOCOL": (self.engine.protocol if self.engine else ""),
            "DISCORD_LINK": discord_html,
        }
        for key, value in values.items():
            page = page.replace("{{" + key + "}}", value)
        import re
        page = re.sub(r"\{\{[A-Z_]+\}\}", "", page)
        return page

    # --- события ---
    def event(self, kind, message):
        rec = {"ts": int(time.time()), "kind": kind, "message": message}
        try:
            with open(self.events_path, "a", encoding="utf-8") as fh:
                fh.write(json.dumps(rec, ensure_ascii=False) + "\n")
        except OSError:
            pass
        # зеркалим в журнал сервера, чтобы видеть в консоли панели
        if self.engine:
            try:
                with open(self.engine._console_log, "a", encoding="utf-8") as fh:
                    fh.write(f"{time.strftime('%H:%M:%S')} [panel] {kind}: {message}\n")
            except OSError:
                pass

    def events(self, limit=50):
        if not self.events_path.exists():
            return []
        lines = self.events_path.read_text(encoding="utf-8", errors="replace").splitlines()[-limit:]
        out = []
        for line in lines:
            try:
                out.append(json.loads(line))
            except Exception:
                continue
        return list(reversed(out))

    # --- состояние ---
    def state(self, authed=False):
        cfg = self.panel.config
        data = {
            "version": VERSION,
            "configured": self.panel.configured,
            "name": cfg.get("name"),
            "engine": cfg.get("engine"),
            "public_host": cfg.get("public_host"),
            "port": cfg.get("port") or (self.engine.default_port if self.engine else None),
            "protocol": self.engine.protocol if self.engine else None,
            "description": cfg.get("description") or "",
            "discord_url": cfg.get("discord_url") or "",
            "address": self.address(),
        }
        if self.engine:
            st = self.engine.status()
            data["server"] = st
        if authed:
            data["resources"] = snapshot(str(DATA_DIR))
            data["load"] = load_average()
            data["events"] = self.events(20)
            data["tasks"] = len(self.tasks.list())
        return data


def require_auth(handler):
    token = handler.cookies().get("ch_session")
    return bool(token and app.panel.check(token))


class Handler(BaseHTTPRequestHandler):
    server_version = f"CraftHearth/{VERSION}"
    protocol_version = "HTTP/1.1"

    # --- утилиты ---
    def cookies(self):
        raw = self.headers.get("Cookie", "")
        out = {}
        for part in raw.split(";"):
            if "=" in part:
                k, v = part.split("=", 1)
                out[k.strip()] = urllib.parse.unquote(v.strip())
        return out

    def send_json(self, obj, status=200, headers=None):
        body = json.dumps(obj, ensure_ascii=False).encode()
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        for k, v in (headers or {}).items():
            self.send_header(k, v)
        self.end_headers()
        self.wfile.write(body)

    def send_html(self, text: str, status=200):
        body = text.encode()
        self.send_response(status)
        self.send_header("Content-Type", "text/html; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-cache")
        self.end_headers()
        self.wfile.write(body)

    def send_file(self, path: Path, status=200):
        if not path.exists():
            return self.send_json({"error": "not found"}, 404)
        body = path.read_bytes()
        ctype = mimetypes.guess_type(str(path))[0] or "application/octet-stream"
        if path.suffix == ".js":
            ctype = "application/javascript; charset=utf-8"
        if path.suffix in (".html", ".css", ".js", ".svg"):
            ctype += "; charset=utf-8"
        self.send_response(status)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-cache")
        self.end_headers()
        self.wfile.write(body)

    def body(self):
        length = int(self.headers.get("Content-Length") or 0)
        if not length:
            return {}
        raw = self.rfile.read(length)
        try:
            return json.loads(raw.decode() or "{}")
        except json.JSONDecodeError:
            return {}

    def query(self):
        parsed = urllib.parse.urlparse(self.path)
        return parsed.path, urllib.parse.parse_qs(parsed.query)

    # --- маршруты ---
    def do_GET(self):
        path, qs = self.query()
        try:
            if path == "/health":
                return self.send_json({"panel": "ok", "version": VERSION})
            if path == "/api/state":
                return self.send_json(app.state(authed=require_auth(self)))
            if not require_auth(self):
                if path == "/":
                    return self.send_html(app.render_landing())
                if path in ("/admin", "/index.html"):
                    target = "admin.html" if app.panel.configured else "setup.html"
                    return self.send_file(STATIC / target)
                if path.startswith("/static/") or path in ("/app.js", "/style.css", "/setup.js", "/landing.js"):
                    rel = path.lstrip("/")
                    rel = rel[len("static/"):] if rel.startswith("static/") else rel
                    return self.send_file(STATIC / rel)
                if path.startswith("/api/"):
                    return self.send_json({"error": "нужен вход"}, 401)
                return self.send_file(STATIC / "landing.html")

            # авторизованные GET
            if path.startswith("/static/"):
                return self.send_file(STATIC / path[len("/static/"):])
            if path in ("/", "/admin"):
                return self.send_file(STATIC / "admin.html")
            if path == "/api/console":
                n = int(qs.get("lines", ["200"])[0])
                return self.send_json({"lines": app.engine.log_tail(n) if app.engine else []})
            if path == "/api/settings":
                if not app.engine:
                    return self.send_json({"error": "сервер не настроен"}, 400)
                return self.send_json({
                    "engine": app.engine.kind,
                    "props": app.engine.read_props(),
                    "schema": schema(app.engine.kind),
                    "panel": {"name": app.panel.config.get("name"),
                              "public_host": app.panel.config.get("public_host"),
                              "description": app.panel.config.get("description") or "",
                              "discord_url": app.panel.config.get("discord_url") or ""},
                })
            if path == "/api/players":
                return self.send_json(self.players_payload())
            if path == "/api/backups":
                return self.send_json({"backups": self.list_backups()})
            if path == "/api/packs":
                return self.send_json({"packs": app.packs.list() if app.packs else [],
                                       "engine": app.engine.kind if app.engine else None})
            if path == "/api/tasks":
                return self.send_json({"tasks": app.tasks.list()})
            if path == "/api/events":
                return self.send_json({"events": app.events(int(qs.get("limit", ["50"])[0]))})
            if path == "/api/resources":
                return self.send_json(snapshot(str(DATA_DIR)))
            if path == "/api/versions":
                engine = app.panel.config.get("engine")
                try:
                    return self.send_json({"engine": engine, "available": updates.latest(engine)})
                except Exception as exc:
                    return self.send_json({"engine": engine, "error": str(exc)})
            return self.send_json({"error": "нет такого метода"}, 404)
        except Exception as exc:
            return self.send_json({"error": str(exc)}, 500)

    def do_POST(self):
        path, qs = self.query()
        try:
            if path == "/api/packs" and "multipart/form-data" in (self.headers.get("Content-Type") or ""):
                if not require_auth(self):
                    return self.send_json({"error": "нужен вход"}, 401)
                return self.send_json(self._upload_pack())
            data = self.body()
            if path == "/api/setup":
                if app.panel.configured:
                    return self.send_json({"error": "панель уже настроена"}, 400)
                name = (data.get("name") or "Мой мир").strip()
                password = data.get("password") or ""
                engine = data.get("engine") or "bedrock"
                if len(password) < 8:
                    return self.send_json({"error": "пароль короче 8 символов"}, 400)
                if engine not in ("bedrock", "java"):
                    return self.send_json({"error": "неизвестный движок"}, 400)
                app.panel.setup(name, password, engine, data.get("public_host"), data.get("port"))
                app._build_engine()
                version = data.get("version")
                if version:
                    threading.Thread(target=self._install_bg, args=(version,), daemon=True).start()
                token = app.panel.login(password)
                return self.send_json({"ok": True}, 200, {"Set-Cookie": f"ch_session={token}; Path=/; HttpOnly; SameSite=Lax"})
            if path == "/api/login":
                token = app.panel.login(data.get("password") or "")
                if not token:
                    return self.send_json({"error": "неверный пароль"}, 401)
                return self.send_json({"ok": True}, 200, {"Set-Cookie": f"ch_session={token}; Path=/; HttpOnly; SameSite=Lax"})
            if path == "/api/logout":
                app.panel.logout(self.cookies().get("ch_session"))
                return self.send_json({"ok": True}, 200, {"Set-Cookie": "ch_session=; Path=/; Max-Age=0"})
            if not require_auth(self):
                return self.send_json({"error": "нужен вход"}, 401)
            if path.startswith("/api/server/"):
                action = path.rsplit("/", 1)[-1]
                if not app.engine:
                    return self.send_json({"error": "сервер не настроен"}, 400)
                if action == "start":
                    app.panel.config["autostart"] = True
                    app.panel.save()
                    return self.send_json({"result": app.engine.start()})
                if action == "stop":
                    app.panel.config["autostart"] = False
                    app.panel.save()
                    return self.send_json({"result": app.engine.stop()})
                if action == "restart":
                    app.engine.stop()
                    time.sleep(2)
                    return self.send_json({"result": app.engine.start()})
                return self.send_json({"error": "неизвестное действие"}, 400)
            if path == "/api/console":
                cmd = (data.get("command") or "").strip().lstrip("/")
                if not cmd:
                    return self.send_json({"error": "пустая команда"}, 400)
                app.event("console", cmd)
                return self.send_json({"result": app.engine.command(cmd)})
            if path == "/api/players":
                return self.send_json(self.player_action(data))
            if path == "/api/backups":
                path_ = app.engine.backup(data.get("name"))
                app.event("backup", path_.name)
                return self.send_json({"ok": True, "name": path_.name})
            if path == "/api/backups/restore":
                return self.send_json({"result": app.engine.restore(data.get("name", ""))})
            if path == "/api/packs/toggle":
                return self.send_json(app.packs.toggle(data.get("name", ""), bool(data.get("enabled"))))
            if path == "/api/tasks":
                task = app.tasks.add(data.get("kind", "backup"), data.get("every_minutes", 60),
                                     data.get("args"), data.get("name"), data.get("enabled", True),
                                     data.get("wait_empty", False))
                return self.send_json({"task": task})
            if path == "/api/update":
                version = data.get("version")
                threading.Thread(target=self._install_bg, args=(version,), daemon=True).start()
                return self.send_json({"ok": True, "started": True})
            return self.send_json({"error": "нет такого метода"}, 404)
        except Exception as exc:
            return self.send_json({"error": str(exc)}, 500)

    def do_PUT(self):
        path, _ = self.query()
        if not require_auth(self):
            return self.send_json({"error": "нужен вход"}, 401)
        try:
            data = self.body()
            if path == "/api/settings":
                if not app.engine:
                    return self.send_json({"error": "сервер не настроен"}, 400)
                spec = {s["key"]: s for s in schema(app.engine.kind)}
                changes = {}
                for k, v in (data.get("props") or {}).items():
                    if k not in spec:
                        return self.send_json({"error": f"неизвестное свойство: {k}"}, 400)
                    changes[k] = coerce(v, spec[k])
                if changes:
                    app.engine.write_props(changes)
                    app.event("settings", f"обновлено свойств: {len(changes)}")
                if data.get("panel"):
                    app.panel.update_setting(**data["panel"])
                    if "name" in data["panel"]:
                        app.sync_name()
                return self.send_json({"ok": True, "changed": list(changes)})
            return self.send_json({"error": "нет такого метода"}, 404)
        except ValueError as exc:
            return self.send_json({"error": str(exc)}, 400)
        except Exception as exc:
            return self.send_json({"error": str(exc)}, 500)

    def do_DELETE(self):
        path, qs = self.query()
        if not require_auth(self):
            return self.send_json({"error": "нужен вход"}, 401)
        if path == "/api/backups":
            name = qs.get("name", [""])[0]
            target = Path(app.engine.backups_dir) / name
            if target.exists():
                target.unlink()
                return self.send_json({"ok": True})
            return self.send_json({"error": "нет такого файла"}, 404)
        if path == "/api/packs":
            ok = app.packs.remove(qs.get("name", [""])[0])
            return self.send_json({"ok": ok})
        if path == "/api/tasks":
            ok = app.tasks.remove(qs.get("id", [""])[0])
            return self.send_json({"ok": ok})
        return self.send_json({"error": "нет такого метода"}, 404)

    # --- вспомогательное ---
    def _upload_pack(self):
        import email
        from email import policy
        ctype = self.headers.get("Content-Type", "")
        length = int(self.headers.get("Content-Length") or 0)
        if length > 200 * 1024 * 1024:
            return {"error": "файл больше 200 МБ"}
        raw = self.rfile.read(length)
        msg = email.message_from_bytes(
            b"Content-Type: " + ctype.encode() + b"\r\nMIME-Version: 1.0\r\n\r\n" + raw,
            policy=policy.default)
        for part in msg.iter_parts():
            filename = part.get_filename()
            if filename:
                payload = part.get_payload(decode=True) or b""
                result = app.packs.install(filename, payload)
                app.event("packs", f"установлен {filename}")
                return {"ok": True, **result}
        return {"error": "в запросе нет файла"}

    def _install_bg(self, version):
        try:
            app.event("install", f"установка {version or 'последней версии'}")
            installed = app.engine.install(version)
            app.event("install", f"установлено: {installed}")
        except Exception as exc:
            app.event("error", f"установка: {exc}")

    def list_backups(self):
        out = []
        if not app.engine:
            return out
        for p in sorted(Path(app.engine.backups_dir).glob("*.tar.gz"), key=lambda x: x.stat().st_mtime, reverse=True):
            out.append({"name": p.name, "size": p.stat().st_size, "mtime": int(p.stat().st_mtime)})
        return out

    def players_payload(self):
        engine = app.engine
        if not engine:
            return {"online": [], "allow": [], "privileged": [], "banned": []}
        if engine.kind == "bedrock":
            return {"online": engine.online_players(), "allow": engine.allowlist(),
                    "privileged": engine.permissions(), "banned": []}
        return {"online": engine.online_players(), "allow": engine.whitelist(),
                "privileged": engine.ops(), "banned": engine.banned()}

    def player_action(self, data):
        engine = app.engine
        action = data.get("action")
        name = (data.get("name") or "").strip()
        if not engine:
            return {"error": "сервер не настроен"}
        if engine.kind == "bedrock":
            allow = engine.allowlist()
            perms = engine.permissions()
            if action == "allow":
                xuid = str(data.get("xuid") or "").strip()
                if not xuid:
                    return {"error": "для Bedrock нужен XUID"}
                if not any(e.get("xuid") == xuid for e in allow):
                    allow.append({"name": name, "xuid": xuid, "ignoresPlayerLimit": False})
                engine.save_allowlist(allow)
            elif action == "unallow":
                engine.save_allowlist([e for e in allow if e.get("name") != name and e.get("xuid") != str(data.get("xuid", ""))])
            elif action in ("op", "deop"):
                perms = [p for p in perms if p.get("xuid") != str(data.get("xuid", ""))]
                if action == "op":
                    perms.append({"permission": "operator", "xuid": str(data.get("xuid", ""))})
                engine.save_permissions(perms)
            elif action in ("kick", "ban"):
                engine.command(f"{action} \"{name}\"")
            return self.players_payload()
        # Java
        try:
            if action == "allow":
                engine.command(f"whitelist add {name}")
            elif action == "unallow":
                engine.command(f"whitelist remove {name}")
            elif action == "op":
                engine.command(f"op {name}")
            elif action == "deop":
                engine.command(f"deop {name}")
            elif action == "kick":
                engine.command(f"kick {name}")
            elif action == "ban":
                engine.command(f"ban {name}")
            elif action == "unban":
                engine.command(f"pardon {name}")
        except Exception as exc:
            return {"error": str(exc)}
        return self.players_payload()

    def log_message(self, fmt, *args):
        pass


def main():
    global app
    app = App()
    app.tasks.start()
    srv = ThreadingHTTPServer(("0.0.0.0", PORT), Handler)
    srv.daemon_threads = True
    print(f"CraftHearth {VERSION} на порту {PORT}, данные в {DATA_DIR}", flush=True)
    try:
        srv.serve_forever()
    except KeyboardInterrupt:
        pass


if __name__ == "__main__":
    main()
