"""Negative resource contracts for product-owned Inno translations; camera-free."""
import json
import importlib.util
from pathlib import Path
import shutil
import tempfile
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1] / "packaging"
SPEC = importlib.util.spec_from_file_location("zone_installer_compat", ROOT / "installer_compat.py")
COMPAT = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(COMPAT)
messages = COMPAT.messages
filipino_bytes = COMPAT.filipino_bytes
filipino_language = COMPAT.filipino_language
product_bytes = COMPAT.product_bytes
product_language = COMPAT.product_language
lang_options = COMPAT.lang_options


class InstallerCompatibilityChecks(unittest.TestCase):
    def test_every_shipped_compatibility_message_and_full_filipino_resource(self):
        for tag, count in [("et", 66), ("ms", 82), ("lv", 23), ("fil", 281), ("bn", 67), ("mr", 67), ("ur", 23),
                           ("te", 281), ("gu", 281), ("kn", 281), ("ml", 281), ("pa-Guru", 281)]:
            with self.subTest(tag=tag):
                values, evidence = messages(tag)
                self.assertEqual(len(values), count)
                self.assertFalse(evidence["upstream_translation"])
        path, _ = filipino_language()
        self.assertEqual(path.read_bytes(), filipino_bytes(messages("fil")[0]))
        self.assertIn(b"LanguageID=$0464", path.read_bytes())

    def test_new_product_owned_resources_are_complete_unicode_and_honestly_labelled(self):
        english = json.loads((ROOT / "filipino-installer-baseline.json").read_text(encoding="utf-8"))["messages"]
        expected = {"te": ("Telugu.isl", "తెలుగు", "$044A"), "gu": ("Gujarati.isl", "ગુજરાતી", "$0447"),
                    "kn": ("Kannada.isl", "ಕನ್ನಡ", "$044B"), "ml": ("Malayalam.isl", "മലയാളം", "$044C"),
                    "pa-Guru": ("Punjabi.isl", "ਪੰਜਾਬੀ", "$0446")}
        for tag, (filename, name, language_id) in expected.items():
            with self.subTest(tag=tag):
                path, evidence = product_language(tag)
                values = messages(tag)[0]
                data = path.read_bytes()
                self.assertEqual(path.name, filename)
                self.assertEqual(data, product_bytes(tag, values))
                self.assertTrue(data.startswith(b"\xef\xbb\xbf; Zone-authored "))
                self.assertIn(b"not an Inno upstream file", data)
                for line in ("LanguageName=" + name, "LanguageID=" + language_id, "LanguageCodePage=0"):
                    self.assertIn(line.encode("utf-8"), data)
                self.assertEqual(list(values), list(english))
                self.assertFalse(evidence["upstream_translation"])
                # Same compiler grammar and accelerator presence as English.
                for key, value in values.items():
                    self.assertEqual(COMPAT.inno_tokens(value), COMPAT.inno_tokens(english[key]), key)
                    self.assertEqual("&" in value, "&" in english[key], key)
                    if english[key].strip() and english[key] not in ("OK", "%1 KB", "%1 MB", "%1 (%2)", "%1 (%2, %3)"):
                        self.assertNotEqual(value, english[key], key)

    def test_upstream_header_corrections_are_scoped_and_validated(self):
        self.assertEqual(lang_options("mr"), {"LanguageName": "मराठी", "LanguageID": "$044E"})
        self.assertEqual(lang_options("ur"), {"LanguageName": "اردو", "RightToLeft": "yes"})
        for tag in ("bn", "ta", "fa", "te", "hi", "fil"):
            self.assertEqual(lang_options(tag), {})
        for bad in ({"LanguageID": "0x44E"}, {"RightToLeft": "true"}, {"DialogFontName": "Arial"},
                    {"LanguageName": "Bad\nName"}, {"LanguageName": "{#Unsafe}"}):
            with patch.dict(COMPAT.LANG_OPTIONS, {"mr": bad}):
                with self.assertRaisesRegex(ValueError, "Invalid installer language option"):
                    lang_options("mr")

    def test_changed_product_resource_or_partial_catalog_fails_closed(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "product-languages").mkdir()
            for name in ["punjabi-installer-baseline.json", "punjabi-installer-overrides.json"]:
                shutil.copyfile(ROOT / name, root / name)
            shutil.copyfile(ROOT / "product-languages/Punjabi.isl", root / "product-languages/Punjabi.isl")
            product_language("pa-Guru", root)
            target = root / "product-languages/Punjabi.isl"
            target.write_bytes(target.read_bytes().replace("ਅੱਗੇ".encode(), b"Next", 1))
            with self.assertRaisesRegex(ValueError, "differs from its authored catalog"):
                product_language("pa-Guru", root)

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
