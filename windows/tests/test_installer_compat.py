"""Negative resource contracts for product-owned Inno translations; camera-free."""
import json
import importlib.util
from pathlib import Path
import shutil
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1] / "packaging"
SPEC = importlib.util.spec_from_file_location("zone_installer_compat", ROOT / "installer_compat.py")
COMPAT = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(COMPAT)
messages = COMPAT.messages
filipino_bytes = COMPAT.filipino_bytes
filipino_language = COMPAT.filipino_language


class InstallerCompatibilityChecks(unittest.TestCase):
    def test_every_shipped_compatibility_message_and_full_filipino_resource(self):
        for tag, count in [("et", 66), ("ms", 82), ("lv", 23), ("fil", 281)]:
            with self.subTest(tag=tag):
                values, evidence = messages(tag)
                self.assertEqual(len(values), count)
                self.assertFalse(evidence["upstream_translation"])
        path, _ = filipino_language()
        self.assertEqual(path.read_bytes(), filipino_bytes(messages("fil")[0]))
        self.assertIn(b"LanguageID=$0464", path.read_bytes())

    def test_missing_named_token_or_message_is_rejected(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            for name in ["filipino-installer-baseline.json", "filipino-installer-overrides.json"]:
                shutil.copyfile(ROOT / name, root / name)
            p = root / "filipino-installer-overrides.json"
            values = json.loads(p.read_text())
            key = next(key for key, value in values.items() if "[name/ver]" in value)
            values[key] = values[key].replace("[name/ver]", "[name]")
            p.write_text(json.dumps(values))
            with self.assertRaisesRegex(ValueError, "Invalid product-owned"):
                messages("fil", root)
            del values[key]
            p.write_text(json.dumps(values))
            with self.assertRaisesRegex(ValueError, "Incomplete product-owned"):
                messages("fil", root)

    def test_changed_baseline_fails_closed(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            for name in ["malay-installer-baseline.json", "malay-installer-overrides.json"]:
                shutil.copyfile(ROOT / name, root / name)
            p = root / "malay-installer-baseline.json"
            p.write_bytes(p.read_bytes() + b" ")
            with self.assertRaisesRegex(ValueError, "Changed installer source baseline"):
                messages("ms", root)


if __name__ == "__main__":
    unittest.main()
