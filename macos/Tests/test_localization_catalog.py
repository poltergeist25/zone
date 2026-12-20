#!/usr/bin/env python3
"""Synthetic validator/stager regressions. Every tree is a temporary directory;
foreign values are test fixtures, never product translations."""
from pathlib import Path
import json
import plistlib
import shutil
import subprocess
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
TOOL = ROOT / "tools/localization_catalog.py"
PROMPT = "Synthetic camera prompt. Video stays on this Mac."
SWIFT = 'let a = L("Hello \\(name)")\nlet b = LF("%.1f seconds", 2.0)\nlet c = L("Camera off")\n'
ENGLISH = {"Hello {0}": "Hello {0}", "%.1f seconds": "%.1f seconds", "Camera off": "Camera off",
           "Posture": "Posture", "Progress": "Progress", "Settings": "Settings", "Green": "Green", "Yellow": "Yellow", "Red": "Red"}


def strings(values):
    return "".join(json.dumps(k, ensure_ascii=False) + " = " + json.dumps(v, ensure_ascii=False) + ";\n" for k, v in values.items())


def plural(variants, value_type="f"):
    rule = {"NSStringFormatSpecTypeKey": "NSStringPluralRuleType", "NSStringFormatValueTypeKey": value_type}
    rule.update(variants)
    return {"%.1f seconds": {"NSStringLocalizedFormatKey": "%#@s@", "s": rule}}


class CatalogTree:
    def __init__(self, base):
        self.root = Path(base) / "src"
        (self.root / "Sources").mkdir(parents=True)
        (self.root / "Sources/App.swift").write_text(SWIFT)
        (self.root / "Info.plist").write_bytes(plistlib.dumps({"CFBundleDevelopmentRegion": "en", "NSCameraUsageDescription": PROMPT}))
        self.locale("en", ENGLISH, PROMPT, plural({"one": "%.1f seconds", "other": "%.1f seconds"}))
        self.registry(["en"])

    def registry(self, tags):
        (self.root / "Resources/Localizations.json").write_text(json.dumps(tags))

    def locale(self, tag, messages, prompt=PROMPT, plurals=None):
        directory = self.root / "Resources" / (tag + ".lproj")
        directory.mkdir(parents=True, exist_ok=True)
        (directory / "Localizable.strings").write_text(strings(messages), encoding="utf-8")
        (directory / "InfoPlist.strings").write_text(strings({"NSCameraUsageDescription": prompt} if prompt is not None else {"CFBundleName": "Synthetic"}), encoding="utf-8")
        if plurals is not None:
            (directory / "Localizable.stringsdict").write_bytes(plistlib.dumps(plurals))
        elif (directory / "Localizable.stringsdict").exists():
            (directory / "Localizable.stringsdict").unlink()
        return directory

    def run(self, *extra):
        return subprocess.run([sys.executable, str(TOOL), "--root", str(self.root), *extra], capture_output=True, text=True)


def translated(prefix):
    return {k: (prefix + " " + v if k != "%.1f seconds" else prefix + " %.1f s") for k, v in ENGLISH.items()}


class LocalizationCatalogTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory(prefix="zone-l10n-")
        self.tree = CatalogTree(self.temp.name)

    def tearDown(self):
        self.temp.cleanup()

    def assertFails(self, text):
        result = self.tree.run()
        self.assertNotEqual(result.returncode, 0, result.stdout)
        self.assertIn(text, result.stderr)

    def test_baseline_english_passes(self):
        result = self.tree.run()
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(json.loads(result.stdout)["approved_languages"], ["en"])

    def test_unapproved_draft_directory_rejected(self):
        self.tree.locale("es", translated("ES"), "ES prompt", plural({"one": "%.1f s", "other": "%.1f s"}))
        self.assertFails("draft locale")

    def test_registry_without_resources_rejected(self):
        self.tree.registry(["en", "fr"])
        self.assertFails("draft locale")

    def test_unsupported_and_malformed_registry_rejected(self):
        self.tree.registry(["en", "xx"])
        self.assertFails("Unsupported locale")
        (self.tree.root / "Resources/Localizations.json").write_text("[\"en\",")
        self.assertFails("malformed Localizations.json")
        for alias in ("sr-latn", "sr-cyrl", "sr", "sh", "tl"):
            self.tree.registry(["en", alias])
            self.assertFails("Unsupported locale")
        self.tree.registry(["es", "en"])
        self.assertFails("starting with en")

    def test_malformed_substitutions_rejected(self):
        self.tree.registry(["en", "es"])
        for broken in ["Hola {1}", "Hola {0", "Hola {0} {0}", "Hola", "Hola {0} 100%"]:
            messages = translated("ES")
            messages["Hello {0}"] = broken
            self.tree.locale("es", messages, "ES prompt", plural({"one": "%.1f s", "other": "%.1f s"}))
            self.assertFails("placeholder mismatch")
        messages = translated("ES")
        messages["%.1f seconds"] = "%d s"
        self.tree.locale("es", messages, "ES prompt", plural({"one": "%.1f s", "other": "%.1f s"}))
        self.assertFails("placeholder mismatch")

    def test_missing_message_and_camera_prompt_rejected(self):
        self.tree.registry(["en", "es"])
        messages = translated("ES")
        del messages["Camera off"]
        self.tree.locale("es", messages, "ES prompt", plural({"one": "%.1f s", "other": "%.1f s"}))
        self.assertFails("missing or obsolete")
        self.tree.locale("es", translated("ES"), None, plural({"one": "%.1f s", "other": "%.1f s"}))
        self.assertFails("InfoPlist keys differ")
        self.tree.locale("es", translated("ES"), "   ", plural({"one": "%.1f s", "other": "%.1f s"}))
        self.assertFails("missing camera prompt")
        self.tree.locale("en", ENGLISH, "Changed prompt", plural({"one": "%.1f seconds", "other": "%.1f seconds"}))
        self.assertFails("camera prompt must match Info.plist")

    def test_plural_resources_validated_per_locale(self):
        self.tree.registry(["en", "ar", "he"])
        six = {name: "%.1f ث" for name in ["zero", "one", "two", "few", "many", "other"]}
        self.tree.locale("he", translated("HE"), "HE prompt", plural({"one": "%.1f ש", "two": "%.1f ש", "other": "%.1f ש"}))
        self.tree.locale("ar", translated("AR"), "AR prompt", plural({"one": "%.1f ث", "other": "%.1f ث"}))
        self.assertFails("ar: plural categories")
        self.tree.locale("ar", translated("AR"), "AR prompt", plural(six))
        self.assertEqual(self.tree.run().returncode, 0, self.tree.run().stderr)
        self.tree.locale("ar", translated("AR"), "AR prompt", plural(dict(six, other="%d ث")))
        self.assertFails("plural placeholder mismatch")
        self.tree.locale("ar", translated("AR"), "AR prompt", plural(six, value_type="d"))
        self.assertFails("plural value type")
        self.tree.locale("ar", translated("AR"), "AR prompt", None)
        self.assertFails("missing ar.lproj/Localizable.stringsdict")
        self.tree.locale("ar", translated("AR"), "AR prompt", plural(six))
        self.tree.locale("en", ENGLISH, PROMPT, plural({"one": "%.1f seconds", "few": "%.1f seconds", "other": "%.1f seconds"}))
        self.assertFails("en: plural categories")
        self.tree.locale("en", ENGLISH, PROMPT, plural({"one": "%.1f secs", "other": "%.1f seconds"}))
        self.assertFails("plural copy must equal")
        (self.tree.root / "Resources/en.lproj/Localizable.stringsdict").write_text("<plist><dict>")
        self.assertFails("malformed en.lproj/Localizable.stringsdict")

    def test_new_locale_required_and_allowed_plural_categories(self):
        expected = {
            "uk": {"one", "few", "many", "other"}, "cs": {"one", "few", "many", "other"},
            "th": {"other"}, "ro": {"one", "few", "other"},
            "fi": {"one", "other"}, "da": {"one", "other"}, "nb": {"one", "other"},
            "hu": {"one", "other"}, "el": {"one", "other"}, "pt-PT": {"one", "many", "other"},
            "bg": {"one", "other"}, "sk": {"one", "few", "many", "other"},
            "hr": {"one", "few", "other"}, "sr-Latn": {"one", "few", "other"},
            "sr-Cyrl": {"one", "few", "other"}, "lt": {"one", "few", "many", "other"},
            "sl": {"one", "two", "few", "other"}, "et": {"one", "other"},
            "ms": {"other"}, "lv": {"zero", "one", "other"}, "fil": {"one", "other"},
            **{tag: {"one", "other"} for tag in ["bn", "ur", "ta", "te", "fa", "mr", "gu", "kn", "ml", "pa-Guru"]},
        }
        frozen = json.loads((ROOT.parent / "windows/tests/fixtures/CLDR-CARDINALS.json").read_text())["rules"]
        native = json.loads((ROOT / "Tests/fixtures/CLDR49-CARDINALS-LANGUAGES50.json").read_text())["languages"]
        frozen.update({entry["cldr_locale"]: entry["rules"] for entry in native.values()})
        # The Windows contract may list either the previous or the languages50 batch.
        for tag in json.loads((ROOT.parent / "windows/tests/fixtures/LANGUAGE-CONTRACT.json").read_text())["new"] + list(native):
            rules = frozen["sr" if tag.startswith("sr-") else "pa" if tag == "pa-Guru" else tag]
            self.assertEqual(expected[tag], {key.removeprefix("pluralRule-count-") for key in rules})
        for tag, categories in expected.items():
            with self.subTest(tag=tag):
                self.tree.registry(["en", tag])
                forms = {category: "QA %.1f " + category for category in categories}
                self.tree.locale(tag, translated("QA " + tag), "QA prompt", plural(forms))
                result = self.tree.run()
                self.assertEqual(result.returncode, 0, result.stderr)
                for category in categories:
                    broken = {key: value for key, value in forms.items() if key != category}
                    self.tree.locale(tag, translated("QA " + tag), "QA prompt", plural(broken))
                    self.assertFails(tag + ": plural categories")
                unsupported = "two" if "two" not in categories else "invented"
                self.tree.locale(tag, translated("QA " + tag), "QA prompt", plural({**forms, unsupported: "QA %.1f unsupported"}))
                self.assertFails(tag + ": plural categories")
                # Foundation permits an explicit zero override even for locales
                # without a CLDR zero category. Other invented categories fail.
                self.tree.locale(tag, translated("QA " + tag), "QA prompt", plural(dict(forms, zero="QA %.1f zero")))
                result = self.tree.run()
                self.assertEqual(result.returncode, 0, result.stderr)
                shutil.rmtree(self.tree.root / "Resources" / (tag + ".lproj"))
        for unsupported in ("nn", "pa", "pa-Arab", "pa-guru", "ur-Arab", "pnb"):
            self.tree.registry(["en", unsupported])
            self.assertFails("Unsupported locale")

    def test_stage_all_fifty_one_synthetic_locales(self):
        expected = ["en", "es", "fr", "de", "pt-BR", "ja", "ko", "zh-Hans", "ar", "he", "it", "zh-Hant",
                    "pl", "id", "tr", "ru", "nl", "vi", "hi", "sv", "uk", "cs", "th", "ro", "fi", "da", "nb", "hu", "el", "pt-PT", "bg", "sk", "hr", "lt", "sr-Latn", "sr-Cyrl", "sl", "et", "ms", "lv", "fil",
                    "bn", "ur", "ta", "te", "fa", "mr", "gu", "kn", "ml", "pa-Guru"]
        # Include all CLDR categories used by each locale, independent of the
        # validator's own tables. These labels are synthetic, not translations.
        groups = {
            "ar": {"zero", "one", "two", "few", "many", "other"}, "he": {"one", "two", "other"},
            "pl": {"one", "few", "many", "other"}, "ru": {"one", "few", "many", "other"},
            "uk": {"one", "few", "many", "other"}, "cs": {"one", "few", "many", "other"},
            "ro": {"one", "few", "other"},
            "sk": {"one", "few", "many", "other"}, "hr": {"one", "few", "other"},
            "sr-Latn": {"one", "few", "other"}, "sr-Cyrl": {"one", "few", "other"},
            "lt": {"one", "few", "many", "other"}, "sl": {"one", "two", "few", "other"},
            "lv": {"zero", "one", "other"},
        }
        for tag in expected[1:]:
            categories = groups.get(tag, {"other"} if tag in {"ja", "ko", "zh-Hans", "zh-Hant", "id", "vi", "th", "ms"}
                                    else {"one", "many", "other"} if tag in {"fr", "es", "pt-BR", "it", "pt-PT"}
                                    else {"one", "other"})
            self.tree.locale(tag, translated("QA " + tag), "QA prompt", plural({c: "QA %.1f " + c for c in categories}))
        self.tree.registry(expected)
        contents = Path(self.temp.name) / "qa/Zone.app/Contents"
        contents.mkdir(parents=True)
        (contents / "Info.plist").write_bytes(plistlib.dumps({"CFBundleIdentifier": "synthetic"}))
        destination = contents / "Resources"
        result = self.tree.run("--stage", str(destination))
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(json.loads(result.stdout)["approved_languages"], expected)
        self.assertEqual(plistlib.loads((contents / "Info.plist").read_bytes())["CFBundleLocalizations"], expected)
        self.assertEqual({p.stem for p in destination.glob("*.lproj")}, set(expected))
        for tag in expected:
            for filename in ["Localizable.strings", "InfoPlist.strings", "Localizable.stringsdict"]:
                self.assertEqual((destination / (tag + ".lproj") / filename).read_bytes(),
                                 (self.tree.root / "Resources" / (tag + ".lproj") / filename).read_bytes())

    def test_stage_keeps_plurals_region_and_localizations(self):
        self.tree.registry(["en", "pt-BR", "zh-Hans"])
        self.tree.locale("pt-BR", translated("PT"), "PT prompt", plural({"one": "%.1f s", "other": "%.1f s"}))
        self.tree.locale("zh-Hans", translated("ZH"), "ZH prompt", plural({"other": "%.1f 秒"}))
        app = Path(self.temp.name) / "qa/Zone.app/Contents"
        (app / "Resources/old.lproj").mkdir(parents=True)
        (app / "Info.plist").write_bytes(plistlib.dumps({"CFBundleIdentifier": "synthetic"}))
        result = self.tree.run("--stage", str(app / "Resources"))
        self.assertEqual(result.returncode, 0, result.stderr)
        info = plistlib.loads((app / "Info.plist").read_bytes())
        self.assertEqual(info["CFBundleDevelopmentRegion"], "en")
        self.assertEqual(info["CFBundleLocalizations"], ["en", "pt-BR", "zh-Hans"])
        self.assertEqual(sorted(p.name for p in (app / "Resources").glob("*.lproj")), ["en.lproj", "pt-BR.lproj", "zh-Hans.lproj"])
        for tag in ["en", "pt-BR", "zh-Hans"]:
            for name in ["Localizable.strings", "InfoPlist.strings", "Localizable.stringsdict"]:
                self.assertEqual((app / "Resources" / (tag + ".lproj") / name).read_bytes(),
                                 (self.tree.root / "Resources" / (tag + ".lproj") / name).read_bytes())
        self.assertFalse((app / "Resources/old.lproj").exists())

    def test_stage_refuses_invalid_destination_and_stray_files(self):
        bad = Path(self.temp.name) / "Resources"
        bad.mkdir()
        self.assertNotEqual(self.tree.run("--stage", str(bad)).returncode, 0)
        (self.tree.root / "Resources/en.lproj/Draft.strings").write_text("")
        self.assertFails("unexpected resources")

    def test_real_source_catalog_has_all_fifty_one_locales_and_is_complete(self):
        result = subprocess.run([sys.executable, str(TOOL)], capture_output=True, text=True)
        self.assertEqual(result.returncode, 0, result.stderr)
        summary = json.loads(result.stdout)
        self.assertEqual(summary["approved_languages"], ["en", "es", "fr", "de", "pt-BR", "ja", "ko", "zh-Hans", "ar", "he", "it", "zh-Hant", "pl", "id", "tr", "ru", "nl", "vi", "hi", "sv", "uk", "cs", "th", "ro", "fi", "da", "nb", "hu", "el", "pt-PT", "bg", "sk", "hr", "lt", "sr-Latn", "sr-Cyrl", "sl", "et", "ms", "lv", "fil", "bn", "ur", "ta", "te", "fa", "mr", "gu", "kn", "ml", "pa-Guru"])
        self.assertEqual(summary["messages"], 261)  # +1 automatic-learning explanation; privacy status line replaced, not added
        self.assertEqual(summary["plural_rules"], 1)
        self.assertEqual(sorted(p.name for p in (ROOT / "Resources").glob("*.lproj")), sorted(tag + ".lproj" for tag in summary["approved_languages"]))

    def test_privacy_and_learning_copy_is_consumed_and_translated_everywhere(self):
        privacy = "Zone never records or broadcasts."
        learning = next(line.split('" = "')[0][1:] for line in (ROOT / "Resources/en.lproj/Localizable.strings").read_text().splitlines() if line.startswith('"As you work, Zone learns'))
        self.assertIn('L("' + privacy + '")', (ROOT / "Sources/PostureZoneApp.swift").read_text())
        self.assertIn('L("' + learning + '")', (ROOT / "Sources/ProgressViews.swift").read_text())
        self.assertNotIn("Your video stays on this Mac.\")", (ROOT / "Sources/PostureZoneApp.swift").read_text())
        for tag in json.loads((ROOT / "Resources/Localizations.json").read_text()):
            catalog = json.loads(subprocess.check_output(["/usr/bin/plutil", "-convert", "json", "-o", "-", str(ROOT / "Resources" / (tag + ".lproj/Localizable.strings"))]))
            self.assertNotIn("Your video stays on this Mac.", catalog, tag)
            for key in (privacy, learning):
                self.assertTrue(catalog[key].strip(), tag)
                self.assertIn("Zone", catalog[key], tag)
                if tag != "en":
                    self.assertNotEqual(catalog[key], key, tag + " leaks English")


class LanguagesFiftyPluralOracleTests(unittest.TestCase):
    """The native fixture derives from official CLDR 49 rule strings; re-evaluate
    its recorded official samples and numeric expectations with the oracle."""
    def test_fixture_is_self_consistent_and_matches_validator(self):
        sys.path.insert(0, str(ROOT / "tools"))
        import cldr_plural_fixture as oracle
        import localization_catalog as validator
        fixture = json.loads((ROOT / "Tests/fixtures/CLDR49-CARDINALS-LANGUAGES50.json").read_text())
        self.assertEqual(fixture["sha256"], oracle.SOURCE_SHA256)
        self.assertEqual(fixture["version"]["_cldrVersion"], "49")
        self.assertEqual(list(fixture["languages"]), sorted(oracle.LANGUAGES50))
        for tag, entry in fixture["languages"].items():
            with self.subTest(tag=tag):
                self.assertEqual(set(entry["categories"]), validator.PLURALS_REQUIRED[tag])
                self.assertGreater(len(entry["official_samples_visible"]), 40)
                for sample, category in entry["official_samples_visible"].items():
                    self.assertEqual(oracle.category(entry["rules"], sample), category, sample)
                for value, category in entry["numeric"] + entry["numeric_official_decimals"]:
                    self.assertEqual(oracle.category(entry["rules"], oracle.numeric_text(value)), category, value)
        rules = fixture["languages"]
        # Numeric arguments vs visible decimals: the batch's distinguishing cases.
        self.assertEqual(oracle.category(rules["ur"]["rules"], "1.0"), "other")
        self.assertEqual(oracle.category(rules["ur"]["rules"], oracle.numeric_text(1.0)), "one")
        self.assertEqual(oracle.category(rules["pa-Guru"]["rules"], "0.5"), "other")
        self.assertEqual(oracle.category(rules["bn"]["rules"], "0.5"), "one")
        self.assertEqual(oracle.category(rules["ta"]["rules"], "0.0"), "other")


if __name__ == "__main__":
    unittest.main()
