"""Тесты app/props.py: схемы и приведение значений форм к server.properties."""
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "app"))

import props  # noqa: E402


class SchemaTests(unittest.TestCase):
    def test_common_fields_present_in_both_engines(self):
        for engine in ("bedrock", "java"):
            keys = {item["key"] for item in props.schema(engine)}
            for key in ("max-players", "gamemode", "difficulty", "online-mode"):
                self.assertIn(key, keys, f"{engine}: {key}")

    def test_engine_specific_fields(self):
        bedrock = {item["key"] for item in props.schema("bedrock")}
        java = {item["key"] for item in props.schema("java")}
        self.assertIn("allow-cheats", bedrock)
        self.assertNotIn("allow-cheats", java)
        self.assertIn("pvp", java)
        self.assertNotIn("pvp", bedrock)

    def test_unknown_engine_returns_java_like_schema(self):
        # schema() исторически трактует всё, что не bedrock, как java
        keys = {item["key"] for item in props.schema("paper")}
        self.assertIn("pvp", keys)

    def test_every_item_has_type_and_label(self):
        for item in props.schema("bedrock") + props.schema("java"):
            self.assertIn(item["type"], ("bool", "int", "choice", "str"))
            self.assertTrue(item["label"])
            if item["type"] == "choice":
                self.assertTrue(item["choices"])
            if item["type"] == "int":
                self.assertIn("min", item)
                self.assertIn("max", item)


class CoerceTests(unittest.TestCase):
    BOOL = {"type": "bool", "label": "Флаг"}
    INT = {"type": "int", "label": "Число", "min": 1, "max": 100}
    CHOICE = {"type": "choice", "label": "Режим", "choices": ["survival", "creative"]}
    STR = {"type": "str", "label": "Строка"}

    def test_bool_truthy(self):
        for value in ("1", "true", "TRUE", "on", "Yes", True):
            self.assertEqual(props.coerce(value, self.BOOL), "true", repr(value))

    def test_bool_falsy(self):
        for value in ("0", "false", "off", "no", "", None, False, "что-то"):
            self.assertEqual(props.coerce(value, self.BOOL), "false", repr(value))

    def test_int_returns_string(self):
        self.assertEqual(props.coerce(10, self.INT), "10")
        self.assertEqual(props.coerce("42", self.INT), "42")

    def test_int_bounds_inclusive(self):
        self.assertEqual(props.coerce("1", self.INT), "1")
        self.assertEqual(props.coerce("100", self.INT), "100")

    def test_int_below_min(self):
        with self.assertRaises(ValueError) as ctx:
            props.coerce("0", self.INT)
        self.assertIn("минимум 1", str(ctx.exception))

    def test_int_above_max(self):
        with self.assertRaises(ValueError) as ctx:
            props.coerce("101", self.INT)
        self.assertIn("максимум 100", str(ctx.exception))

    def test_int_not_a_number(self):
        for value in ("abc", "", None, "1.5"):
            with self.assertRaises(ValueError):
                props.coerce(value, self.INT)

    def test_choice_valid(self):
        self.assertEqual(props.coerce("creative", self.CHOICE), "creative")

    def test_choice_invalid(self):
        with self.assertRaises(ValueError) as ctx:
            props.coerce("hardcore", self.CHOICE)
        self.assertIn("survival", str(ctx.exception))
        self.assertIn("creative", str(ctx.exception))

    def test_choice_is_case_sensitive(self):
        with self.assertRaises(ValueError):
            props.coerce("Survival", self.CHOICE)

    def test_str_passthrough(self):
        self.assertEqual(props.coerce("Мой мир", self.STR), "Мой мир")
        self.assertEqual(props.coerce(5, self.STR), "5")

    def test_unknown_type_falls_back_to_str(self):
        self.assertEqual(props.coerce("x", {"type": "float"}), "x")


if __name__ == "__main__":
    unittest.main()
