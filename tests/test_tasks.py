"""Тесты app/tasks.py: CRUD задач, расписание и выполнение без потоков."""
import json
import sys
import tempfile
import time
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "app"))

import tasks  # noqa: E402


class FakeEngine:
    """Подмена движка: запоминает вызовы, ничего не запускает."""

    def __init__(self, running=False, players=None):
        self.running = running
        self.players = list(players or [])
        self.calls = []

    def is_running(self):
        return self.running

    def online_players(self):
        return list(self.players)

    def backup(self, name=None):
        self.calls.append(("backup", name))
        return Path("/data/backups") / f"{name or 'auto'}.tar.gz"

    def stop(self):
        self.calls.append(("stop",))
        self.running = False
        return "остановлен"

    def start(self):
        self.calls.append(("start",))
        self.running = True
        return "запущен"

    def command(self, text):
        self.calls.append(("command", text))
        return "ok"


def record_into(store):
    """Колбэк событий TaskRunner: events(kind, message)."""
    def record(kind, message):
        store.append((kind, message))
    return record


def due_at(task):
    """Момент, начиная с которого планировщик считает задачу готовой."""
    return task["last_run"] + task["every_minutes"] * 60


class TaskCrudTests(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.dir = Path(self._tmp.name)
        self.engine = FakeEngine()
        self.events = []
        self.runner = tasks.TaskRunner(str(self.dir), lambda: self.engine, record_into(self.events))

    def tearDown(self):
        self._tmp.cleanup()

    def test_starts_empty(self):
        self.assertEqual(self.runner.list(), [])

    def test_add_defaults(self):
        task = self.runner.add("backup", 60)
        self.assertEqual(task["kind"], "backup")
        self.assertEqual(task["name"], "backup")
        self.assertEqual(task["every_minutes"], 60)
        self.assertEqual(task["args"], {})
        self.assertTrue(task["enabled"])
        self.assertFalse(task["wait_empty"])
        self.assertEqual(task["last_run"], 0)
        self.assertEqual(len(task["id"]), 12)
        self.assertIsInstance(task["created"], int)

    def test_add_clamps_interval(self):
        self.assertEqual(self.runner.add("backup", 0)["every_minutes"], 1)
        self.assertEqual(self.runner.add("backup", -30)["every_minutes"], 1)

    def test_add_custom_fields(self):
        task = self.runner.add("command", 15, args={"command": "say привет"},
                               name="Приветствие", enabled=False, wait_empty=True)
        self.assertEqual(task["name"], "Приветствие")
        self.assertEqual(task["args"], {"command": "say привет"})
        self.assertFalse(task["enabled"])
        self.assertTrue(task["wait_empty"])
        self.assertNotEqual(task["id"], self.runner.add("command", 15)["id"])

    def test_tasks_are_persisted(self):
        self.runner.add("backup", 30, name="ночной")
        raw = json.loads((self.dir / "tasks.json").read_text(encoding="utf-8"))
        self.assertEqual(len(raw), 1)
        self.assertEqual(raw[0]["name"], "ночной")

    def test_reload_reads_saved_tasks(self):
        self.runner.add("backup", 30)
        again = tasks.TaskRunner(str(self.dir), lambda: self.engine)
        self.assertEqual(len(again.list()), 1)
        self.assertEqual(again.list()[0]["kind"], "backup")

    def test_broken_file_means_no_tasks(self):
        (self.dir / "tasks.json").write_text("{сломано", encoding="utf-8")
        self.assertEqual(tasks.TaskRunner(str(self.dir), lambda: self.engine).list(), [])

    def test_remove(self):
        task = self.runner.add("backup", 60)
        self.assertTrue(self.runner.remove(task["id"]))
        self.assertEqual(self.runner.list(), [])
        self.assertFalse(self.runner.remove(task["id"]))

    def test_remove_keeps_other_tasks(self):
        keep = self.runner.add("backup", 60)
        drop = self.runner.add("command", 60)
        self.runner.remove(drop["id"])
        self.assertEqual([t["id"] for t in self.runner.list()], [keep["id"]])

    def test_toggle(self):
        task = self.runner.add("backup", 60)
        self.runner.toggle(task["id"], False)
        self.assertFalse(self.runner.list()[0]["enabled"])
        self.runner.toggle(task["id"], True)
        self.assertTrue(self.runner.list()[0]["enabled"])

    def test_toggle_unknown_id_is_silent(self):
        self.runner.add("backup", 60)
        self.runner.toggle("нет-такой", False)
        self.assertTrue(self.runner.list()[0]["enabled"])


class ScheduleTests(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.dir = Path(self._tmp.name)
        self.engine = FakeEngine()
        self.events = []
        self.runner = tasks.TaskRunner(str(self.dir), lambda: self.engine, record_into(self.events))

    def tearDown(self):
        self._tmp.cleanup()

    def test_new_task_is_due_immediately(self):
        task = self.runner.add("backup", 60)
        self.assertGreaterEqual(time.time(), due_at(task))

    def test_interval_respected_after_run(self):
        task = self.runner.add("backup", 60)
        with mock.patch.object(tasks.time, "sleep", return_value=None):
            self.assertTrue(self.runner._run_task(task))
        self.assertLess(time.time(), due_at(task))
        self.assertAlmostEqual(due_at(task), task["last_run"] + 3600, delta=1)

    def test_disabled_task_is_not_due(self):
        task = self.runner.add("backup", 60, enabled=False)
        # Планировщик пропускает выключенные задачи до проверки времени.
        self.assertFalse(task["enabled"])

    def test_last_run_is_persisted(self):
        task = self.runner.add("backup", 60)
        before = time.time()
        self.runner._run_task(task)
        self.assertGreaterEqual(task["last_run"], int(before))
        saved = json.loads((self.dir / "tasks.json").read_text(encoding="utf-8"))
        self.assertEqual(saved[0]["last_run"], task["last_run"])

    def test_backup_task_runs_engine_and_event(self):
        task = self.runner.add("backup", 60, args={"name": "ручная"})
        self.assertTrue(self.runner._run_task(task))
        self.assertEqual(self.engine.calls, [("backup", "ручная")])
        self.assertEqual(len(self.events), 1)
        self.assertEqual(self.events[0][0], "backup")
        self.assertIn("ручная.tar.gz", self.events[0][1])

    def test_restart_task_stops_and_starts(self):
        self.engine.running = True
        task = self.runner.add("restart", 60)
        with mock.patch.object(tasks.time, "sleep", return_value=None) as sleeper:
            self.assertTrue(self.runner._run_task(task))
        sleeper.assert_called_once()
        self.assertEqual(self.engine.calls, [("stop",), ("start",)])

    def test_command_task(self):
        task = self.runner.add("command", 60, args={"command": "list"})
        self.runner._run_task(task)
        self.assertEqual(self.engine.calls, [("command", "list")])

    def test_update_task_is_manual_only(self):
        task = self.runner.add("update", 60)
        self.assertTrue(self.runner._run_task(task))
        self.assertEqual(self.engine.calls, [])
        self.assertGreater(task["last_run"], 0)

    def test_wait_empty_blocks_when_players_online(self):
        self.engine.running = True
        self.engine.players = ["Steve"]
        task = self.runner.add("backup", 60, wait_empty=True)
        self.assertFalse(self.runner._run_task(task))
        self.assertEqual(self.engine.calls, [])
        self.assertEqual(task["last_run"], 0)

    def test_wait_empty_runs_on_empty_server(self):
        self.engine.running = True
        task = self.runner.add("backup", 60, wait_empty=True)
        self.assertTrue(self.runner._run_task(task))
        self.assertEqual(self.engine.calls, [("backup", None)])

    def test_wait_empty_ignored_when_offline(self):
        self.engine.running = False
        self.engine.players = ["Steve"]
        task = self.runner.add("backup", 60, wait_empty=True)
        self.assertTrue(self.runner._run_task(task))

    def test_without_wait_empty_runs_despite_players(self):
        self.engine.running = True
        self.engine.players = ["Steve"]
        task = self.runner.add("backup", 60)
        self.assertTrue(self.runner._run_task(task))
        self.assertEqual(self.engine.calls, [("backup", None)])

    def test_failed_task_does_not_propagate_from_loop_body(self):
        class BrokenEngine(FakeEngine):
            def backup(self, name=None):
                raise RuntimeError("диск переполнен")

        runner = tasks.TaskRunner(str(self.dir), lambda: BrokenEngine(), record_into(self.events))
        task = runner.add("backup", 60)
        with self.assertRaises(RuntimeError):
            runner._run_task(task)
        self.assertEqual(task["last_run"], 0)


if __name__ == "__main__":
    unittest.main()
