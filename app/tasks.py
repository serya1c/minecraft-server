"""Планировщик задач: бэкапы, перезапуски, команды по расписанию."""
import json
import threading
import time
import uuid
from pathlib import Path


class TaskRunner:
    def __init__(self, data_dir: str, get_engine, events=None):
        self.path = Path(data_dir) / "tasks.json"
        self.get_engine = get_engine
        self.events = events or (lambda *a, **k: None)
        self._stop = threading.Event()
        self._thread = None
        self.tasks = self._load()

    def _load(self):
        if self.path.exists():
            try:
                return json.loads(self.path.read_text(encoding="utf-8"))
            except Exception:
                return []
        return []

    def save(self):
        self.path.write_text(json.dumps(self.tasks, ensure_ascii=False, indent=2), encoding="utf-8")

    def list(self):
        return self.tasks

    def add(self, kind, every_minutes, args=None, name=None, enabled=True, wait_empty=False):
        task = {
            "id": uuid.uuid4().hex[:12],
            "name": name or kind,
            "kind": kind,
            "every_minutes": max(1, int(every_minutes)),
            "args": args or {},
            "enabled": enabled,
            "wait_empty": wait_empty,
            "last_run": 0,
            "created": int(time.time()),
        }
        self.tasks.append(task)
        self.save()
        return task

    def remove(self, task_id):
        before = len(self.tasks)
        self.tasks = [t for t in self.tasks if t["id"] != task_id]
        self.save()
        return len(self.tasks) != before

    def toggle(self, task_id, enabled):
        for t in self.tasks:
            if t["id"] == task_id:
                t["enabled"] = bool(enabled)
        self.save()

    # --- исполнение ---
    def _run_task(self, task):
        engine = self.get_engine()
        kind = task["kind"]
        if task.get("wait_empty") and engine.is_running():
            if engine.online_players():
                return False  # подождём следующего тика
        if kind == "backup":
            path = engine.backup(task["args"].get("name"))
            self.events("backup", f"резервная копия {path.name}")
        elif kind == "restart":
            engine.stop()
            time.sleep(3)
            engine.start()
            self.events("restart", "сервер перезапущен по расписанию")
        elif kind == "command":
            engine.command(task["args"].get("command", "list"))
            self.events("command", task["args"].get("command", ""))
        elif kind == "update":
            self.events("update", "обновление запускается вручную из панели")
        task["last_run"] = int(time.time())
        self.save()
        return True

    def _loop(self):
        while not self._stop.is_set():
            now = time.time()
            for task in list(self.tasks):
                if not task.get("enabled"):
                    continue
                due = task.get("last_run", 0) + task.get("every_minutes", 60) * 60
                if now >= due:
                    try:
                        self._run_task(task)
                    except Exception as exc:  # задача не должна убивать цикл
                        self.events("error", f"{task.get('name')}: {exc}")
            self._stop.wait(30)

    def start(self):
        if self._thread and self._thread.is_alive():
            return
        self._thread = threading.Thread(target=self._loop, daemon=True)
        self._thread.start()

    def stop(self):
        self._stop.set()
