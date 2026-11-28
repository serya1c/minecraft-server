"""Тесты app/panel.py: хеширование пароля, конфиг панели, сессии."""
import json
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "app"))

import panel  # noqa: E402


class HashTests(unittest.TestCase):
    def test_hash_is_salted(self):
        first = panel._hash("secret123", rounds=1000)
        second = panel._hash("secret123", rounds=1000)
        self.assertNotEqual(first, second)
        self.assertEqual(len(first.split("$")), 4)
        self.assertTrue(first.startswith("pbkdf2_sha256$1000$"))

    def test_hash_verifies(self):
        stored = panel._hash("secret123", rounds=1000)
        self.assertTrue(panel.verify("secret123", stored))

    def test_wrong_password(self):
        stored = panel._hash("secret123", rounds=1000)
        self.assertFalse(panel.verify("secret124", stored))
        self.assertFalse(panel.verify("", stored))
        self.assertFalse(panel.verify("secret123 ", stored))

    def test_malformed_stored_value(self):
        for bad in ("", "garbage", "pbkdf2_sha256$1000$deadbeef", "a$b$c$d$e", "md5$1$aa$bb"):
            self.assertFalse(panel.verify("secret123", bad), bad)


class PanelConfigTests(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.data_dir = Path(self._tmp.name)
        self.panel = panel.Panel(str(self.data_dir))

    def tearDown(self):
        self._tmp.cleanup()

    def test_fresh_panel_is_not_configured(self):
        self.assertFalse(self.panel.configured)
        self.assertFalse(self.panel.path.exists())
        self.assertEqual(self.panel.config["version"], 1)

    def test_setup_writes_config_without_plain_password(self):
        self.panel.setup("Мой мир", "longpassword", "bedrock", "mc.example.org", 19132)
        self.assertTrue(self.panel.configured)
        raw = (self.data_dir / "panel.json").read_text(encoding="utf-8")
        self.assertNotIn("longpassword", raw)
        cfg = json.loads(raw)
        self.assertEqual(cfg["name"], "Мой мир")
        self.assertEqual(cfg["engine"], "bedrock")
        self.assertEqual(cfg["public_host"], "mc.example.org")
        self.assertEqual(cfg["port"], 19132)
        self.assertTrue(panel.verify("longpassword", cfg["password"]))

    def test_setup_defaults_name(self):
        self.panel.setup("", "longpassword", "java")
        self.assertEqual(self.panel.config["name"], "Мой мир")

    def test_config_survives_reload(self):
        self.panel.setup("Мир", "longpassword", "java")
        again = panel.Panel(str(self.data_dir))
        self.assertTrue(again.configured)
        self.assertEqual(again.config["engine"], "java")

    def test_broken_config_falls_back_to_defaults(self):
        (self.data_dir / "panel.json").write_text("{не json", encoding="utf-8")
        fresh = panel.Panel(str(self.data_dir))
        self.assertFalse(fresh.configured)

    def test_update_setting_only_known_fields(self):
        self.panel.setup("Мир", "longpassword", "java")
        self.panel.update_setting(name="Новый мир", public_host="host.local",
                                  motd="Привет", description="Описание",
                                  secret="не должно попасть")
        self.assertEqual(self.panel.config["name"], "Новый мир")
        self.assertEqual(self.panel.config["public_host"], "host.local")
        self.assertEqual(self.panel.config["motd"], "Привет")
        self.assertNotIn("secret", self.panel.config)

    def test_update_setting_ignores_none(self):
        self.panel.setup("Мир", "longpassword", "java")
        self.panel.update_setting(name=None, port=None)
        self.assertEqual(self.panel.config["name"], "Мир")
        self.assertIsNone(self.panel.config.get("port"))


class PanelSessionTests(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.panel = panel.Panel(self._tmp.name)
        self.panel.setup("Мир", "longpassword", "java")

    def tearDown(self):
        self._tmp.cleanup()

    def test_login_rejects_wrong_password(self):
        self.assertIsNone(self.panel.login("nope"))

    def test_login_returns_working_token(self):
        token = self.panel.login("longpassword")
        self.assertTrue(token)
        self.assertEqual(len(token), 43)  # token_urlsafe(32)
        self.assertTrue(self.panel.check(token))

    def test_unknown_token_is_rejected(self):
        self.assertFalse(self.panel.check("нет-такого"))
        self.assertFalse(self.panel.check(None))

    def test_logout_invalidates_token(self):
        token = self.panel.login("longpassword")
        self.panel.logout(token)
        self.assertFalse(self.panel.check(token))

    def test_expired_token_is_dropped(self):
        token = self.panel.login("longpassword")
        self.panel._sessions[token] = 1.0  # далеко в прошлом
        self.assertFalse(self.panel.check(token))
        self.assertNotIn(token, self.panel._sessions)

    def test_change_password_invalidates_sessions(self):
        token = self.panel.login("longpassword")
        self.panel.change_password("другой-пароль")
        self.assertFalse(self.panel.check(token))
        self.assertIsNone(self.panel.login("longpassword"))
        self.assertIsNotNone(self.panel.login("другой-пароль"))

    def test_tokens_are_unique(self):
        first = self.panel.login("longpassword")
        second = self.panel.login("longpassword")
        self.assertNotEqual(first, second)
        self.assertTrue(self.panel.check(first))
        self.assertTrue(self.panel.check(second))


if __name__ == "__main__":
    unittest.main()
