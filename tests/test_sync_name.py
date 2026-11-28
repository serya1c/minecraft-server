"""Имя мира — единый источник правды: panel.json:name пишется в свойства движка."""
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "app"))
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import server


class SyncNameTest(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.mkdtemp()
        server.DATA_DIR = Path(self.dir)
        self.app = server.App()
        self.app.panel.setup("Старое имя", "password123", "bedrock", "play.example.com", 19132)
        self.app._build_engine()

    def test_bedrock_name_is_written_to_server_properties(self):
        engine = self.app.engine
        engine.write_props({"server-name": "Старое имя", "max-players": "10"})
        self.app.panel.update_setting(name="ender")
        self.app.sync_name()
        props = engine.read_props()
        self.assertEqual(props["server-name"], "ender")
        self.assertEqual(props["max-players"], "10", "остальные свойства не должны теряться")

    def test_empty_name_is_ignored(self):
        engine = self.app.engine
        engine.write_props({"server-name": "ender"})
        self.app.panel.update_setting(name="")
        self.app.sync_name()
        self.assertEqual(engine.read_props()["server-name"], "ender")


if __name__ == "__main__":
    unittest.main()
