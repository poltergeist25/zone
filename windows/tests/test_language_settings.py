"""Camera-free, stdlib language contracts. Synthetic catalogs are never released."""
from copy import deepcopy
from decimal import Decimal
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from zone import i18n
from zone.core import Calibration, Settings, Store


def fixture_catalog(language):
    catalog = json.loads((i18n.ROOT / "en.json").read_text(encoding="utf-8"))
    catalog["language"] = language
    rule, categories = i18n.PLURAL_RULES[language]
    catalog["plural_rule"] = rule
    catalog["direction"] = "rtl" if language in ("ar", "he", "ur", "fa") else "ltr"
    for key, entry in catalog["messages"].items():
        if "forms" in entry:
            entry["forms"] = {category: category + " " + key for category in categories}
    return catalog


class LanguageSettingsTests(unittest.TestCase):
    def test_serbian_scripts_regions_extensions_and_legacy_aliases(self):
        tags = [tag for tag, _ in i18n.LANGUAGE_CHOICES]
        aliases = {"sr": "sr-Cyrl", "sr-RS": "sr-Cyrl", "sr_RS.UTF-8": "sr-Cyrl",
                   "sr-BA": "sr-Cyrl", "sr-ME": "sr-Cyrl", "sr-Cyrl-ME": "sr-Cyrl",
                   "sr-Latn-RS": "sr-Latn", "sr-Latn-BA": "sr-Latn", "sr-Latn-ME": "sr-Latn",
                   "SR_latn_RS": "sr-Latn", "sr-Latn-RS-u-nu-latn": "sr-Latn",
                   "sr-Latn-BA-u-ca-gregory": "sr-Latn", "sr-Latn-ME-u-nu-latn": "sr-Latn",
                   "sr-Cyrl-RS-u-nu-latn": "sr-Cyrl",
                   "sr-Latn-RS-x-cyrl": "sr-Latn", "sr-RS-u-nu-latn": "sr-Cyrl",
                   "sh": "sr-Latn", "sh-BA": "sr-Latn", "tl": "fil", "tl-PH": "fil",
                   "fil-PH": "fil", "ms-MY": "ms", "ms-SG": "ms",
                   "bg-BG": "bg", "sk-SK": "sk", "hr-HR": "hr", "lt-LT": "lt",
                   "sl-SI": "sl", "et-EE": "et", "lv-LV": "lv"}
        for alias, canonical in aliases.items():
            with self.subTest(alias=alias):
                self.assertEqual(i18n.resolve_language([alias], tags), canonical)
                if alias not in tags:
                    self.assertEqual(i18n.language_preference(alias), "system")
        for tag in ("sr-Arab-RS", "sr-Grek-BA", "sr-Latn-Cyrl-RS", "sh-Arab-BA", "sr-Arab-RS-u-nu-latn"):
            self.assertEqual(i18n.resolve_language([tag], tags), "en")
            self.assertEqual(i18n.resolve_language([tag, "fr"], tags), "fr")
        for requested, other in (("sr", "sr-Latn"), ("sr-RS", "sr-Latn"),
                                 ("sr-Latn-RS", "sr-Cyrl"), ("sh-BA", "sr-Cyrl")):
            self.assertEqual(i18n.resolve_language([requested], ["en", other]), "en")
            self.assertEqual(i18n.resolve_language([requested, "fr"], ["en", other, "fr"]), "fr")
        self.assertEqual(i18n.resolve_language(["zh-Hant-CN-u-nu-latn"], tags), "zh-Hant")

    def test_every_new_canonical_choice_switches_from_a_complete_cache(self):
        old = i18n._startup_catalog
        self.addCleanup(lambda: setattr(i18n, "_startup_catalog", old))
        self.addCleanup(i18n.current_catalog.cache_clear)
        tags = [tag for tag, _ in i18n.LANGUAGE_CHOICES]
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "languages.json").write_text(json.dumps({"approved": tags}))
            for tag in tags:
                catalog = fixture_catalog(tag)
                catalog["messages"]["Language"]["text"] = "QA " + tag
                (root / (tag + ".json")).write_text(json.dumps(catalog))
            for tag in tags:
                loaded = i18n.configure_language(tag, system_language="en", root=root)
                self.assertEqual(loaded.language, tag)
                self.assertEqual(loaded.direction, "rtl" if tag in ("ar", "he", "ur", "fa") else "ltr")
                with patch.object(Path, "read_text", side_effect=AssertionError("lookup did filesystem IO")):
                    for _ in range(10):
                        self.assertEqual(i18n.t("Language"), "QA " + tag)
                        self.assertIs(i18n.current_catalog(), loaded)

    def test_canonical_aliases_and_traditional_script_boundary(self):
        tags = [tag for tag, _ in i18n.LANGUAGE_CHOICES]
        aliases = {"zh": "zh-Hans", "zh-CN": "zh-Hans", "zh-SG": "zh-Hans",
                   "zh-Hans-CN": "zh-Hans", "pt": "pt-BR", "pt_BR.UTF-8": "pt-BR",
                   "zh-TW": "zh-Hant", "zh-HK": "zh-Hant", "zh-MO": "zh-Hant",
                   "zh-Hant": "zh-Hant", "zh-Hant-CN": "zh-Hant", "zh-Hans-TW": "zh-Hans",
                   "iw": "he", "iw-IL": "he", "in-ID": "id", "id_ID.UTF-8": "id",
                   "es-MX": "es", "xx": "en"}
        for alias, expected in aliases.items():
            self.assertEqual(i18n.resolve_language([alias], tags), expected)
        for tag in ("zh-Hans-Hant", "zh-Latn-TW", "zh-US"):
            self.assertEqual(i18n.resolve_language([tag], tags), "en")
        self.assertEqual(i18n.resolve_language(["zh-TW", "fr"], ["en", "zh-Hans", "fr"]), "fr")
        self.assertEqual(i18n.resolve_language(["zh-CN", "fr"], ["en", "zh-Hant", "fr"]), "fr")
        registry = json.loads((i18n.ROOT / "languages.json").read_text())
        self.assertEqual(registry["approved"], tags)
        self.assertEqual([option["tag"] for option in registry["options"]], tags)
        for tag in ("pt-br", "zh-hans", "sr-latn", "sr-cyrl", "sr", "tl"):
            with self.assertRaises(ValueError):
                i18n.approved_languages({"approved": ["en", tag]})

    def test_canonical_filename_metadata_and_rule_labels_are_strict(self):
        english = fixture_catalog("en")
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "en.json").write_text(json.dumps(english))
            for tag in ("pt-BR", "zh-Hans", "sr-Latn", "sr-Cyrl"):
                catalog = fixture_catalog(tag)
                (root / "languages.json").write_text(json.dumps({"approved": ["en", tag]}))
                (root / (tag + ".json")).write_text(json.dumps(catalog))
                self.assertEqual(i18n.Catalog(tag.lower(), root).language, tag)
                self.assertEqual(i18n.check_released_catalogs(root), (2, 147))  # +1 automatic-learning explanation; privacy footer replaced
                catalog["language"] = tag.lower()
                (root / (tag + ".json")).write_text(json.dumps(catalog))
                self.assertEqual(i18n.Catalog(tag, root).language, "en")
            for tag in ("es", "de", "en"):
                catalog = fixture_catalog(tag)
                catalog["plural_rule"] = "english"
                i18n.validate_catalog(catalog, english, complete=True, language=tag)

    def test_picker_ids_and_autonyms(self):
        self.assertEqual([tag for tag, _ in i18n.LANGUAGE_CHOICES],
                         ["en", "es", "fr", "de", "pt-BR", "ja", "ko", "zh-Hans", "ar", "he",
                          "it", "zh-Hant", "pl", "id", "tr", "ru", "nl", "vi", "hi", "sv", "uk", "cs", "th", "ro", "fi", "da", "nb", "hu", "el", "pt-PT", "bg", "sk", "hr", "lt", "sr-Latn", "sr-Cyrl", "sl", "et", "ms", "lv", "fil",
                          "bn", "ur", "ta", "te", "fa", "mr", "gu", "kn", "ml", "pa-Guru"])
        self.assertEqual(dict(i18n.LANGUAGE_CHOICES)["ar"], "العربية")
        self.assertEqual(dict(i18n.LANGUAGE_CHOICES)["he"], "עברית")

    def test_only_three_new_english_keys(self):
        messages = i18n.Catalog().messages
        self.assertEqual(len(messages), 147)  # +1 automatic-learning explanation; privacy footer replaced
        for key in ("Language", "System default", "Restart Zone to apply the language."):
            self.assertEqual(messages[key]["text"], key)
            self.assertTrue(messages[key]["context"])

    def test_exact_safe_preferences_and_legacy_settings(self):
        with tempfile.TemporaryDirectory() as tmp:
            store = Store(Path(tmp) / "settings.json")
            self.assertEqual(store.load().language, "system")
            base = Settings(camera="fixture", calibration=Calibration(.3, .4, .6), delay=3.5)
            base.remember_camera()
            store.save(base)
            original = json.loads(store.path.read_text())
            for invalid in (None, [], {}, True, 1, "", "../ar", "zz", "pt-br", "en/../../ar"):
                data = {**original, "language": invalid}
                store.path.write_text(json.dumps(data))
                restored = store.load()
                self.assertEqual(restored.language, "system")
                self.assertEqual(restored.calibration, base.calibration)
                self.assertEqual(restored.calibrations, base.calibrations)
                self.assertEqual(restored.delay, 3.5)
            original.pop("language")
            store.path.write_text(json.dumps(original))
            self.assertEqual(store.load().language, "system")
            for tag, _ in i18n.LANGUAGE_CHOICES:
                base.language = tag
                store.save(base)
                self.assertEqual(store.load().language, tag)

    def test_system_resolution_overrides_and_cached_lookups(self):
        old = i18n._startup_catalog
        self.addCleanup(lambda: setattr(i18n, "_startup_catalog", old))
        self.addCleanup(i18n.current_catalog.cache_clear)
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            for tag in ("en", "fr", "pt-BR", "zh-Hans", "ar"):
                (root / (tag + ".json")).write_text(json.dumps(fixture_catalog(tag)))
            (root / "languages.json").write_text(json.dumps({"approved": ["en", "fr", "pt-BR", "zh-Hans", "ar"]}))
            for preference, system, expected in (("system", "fr-CA", "fr"), ("en", "ar", "en"),
                    ("ar", "en", "ar"), ("pt-BR", "en", "pt-BR"), ("system", "pt-PT", "en"),
                    ("system", "zh-CN", "zh-Hans"), ("system", "zh-Hant-TW", "en"),
                    ("../ar", "fr", "fr"), ("he", "ar", "en")):
                with self.subTest(preference=preference, system=system):
                    c = i18n.configure_language(preference, system_language=system, root=root)
                    self.assertEqual(c.language, expected)
                    self.assertEqual(c.direction, "rtl" if expected == "ar" else "ltr")
            with patch.object(Path, "read_text", side_effect=AssertionError("lookup did filesystem IO")):
                for _ in range(100):
                    self.assertEqual(i18n.t("Language"), "Language")

    def test_startup_settings_reader_is_read_only_and_safe(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "settings.json"
            for data, expected in (({"language": "ja"}, "ja"), ({"language": {}}, {}), ([], "system")):
                path.write_text(json.dumps(data))
                before = path.read_bytes()
                with patch.object(i18n, "configure_language") as configure:
                    i18n.configure_from_settings(path)
                    configure.assert_called_once_with(expected)
                self.assertEqual(path.read_bytes(), before)
            path.write_text("broken")
            with patch.object(i18n, "configure_language") as configure:
                i18n.configure_from_settings(path)
                configure.assert_called_once_with("system")
        with patch.object(i18n.locale, "getlocale", side_effect=ValueError("unknown locale")), patch("sys.platform", "darwin"):
            self.assertEqual(i18n._system_language(), "en")

    def test_cardinal_zero_integer_and_decimal_rules(self):
        cases = {
            "en": [(0,"other"),(1,"one"),(2,"other"),("1.0","other"),("0.5","other")],
            "de": [(0,"other"),(1,"one"),("1.0","other")],
            "es": [(0,"other"),(1,"one"),("1.0","one"),("1.5","other"),(1000000,"other")],
            "fr": [(0,"one"),(1,"one"),(2,"other"),("0.5","one"),("1.9","one"),(1000000,"many"),("1000000.0","other")],
            "pt-BR": [(0,"one"),(1,"one"),(2,"other"),("0.5","one"),("1.9","one"),(1000000,"many")],
            "ar": [(0,"zero"),(1,"one"),(2,"two"),(3,"few"),(10,"few"),(11,"many"),(99,"many"),(100,"other"),(103,"few"),("0.0","zero"),("2.0","two"),("3.5","other")],
            "he": [(0,"other"),(1,"one"),(2,"two"),(10,"other"),("0.5","one"),("0.0","one"),("1.0","other"),("2.0","other")],
            "it": [(0,"other"),(1,"one"),(2,"other"),(1000000,"many"),("1.0","other"),("1000000.0","other")],
            "pl": [(0,"many"),(1,"one"),(2,"few"),(4,"few"),(5,"many"),(12,"many"),(14,"many"),(21,"many"),(22,"few"),(101,"many"),("1.0","other"),("2.5","other")],
            "ru": [(0,"many"),(1,"one"),(2,"few"),(5,"many"),(11,"many"),(14,"many"),(21,"one"),(22,"few"),(101,"one"),("1.0","other"),("2.5","other")],
            "tr": [(0,"other"),(1,"one"),("1.0","one"),(2,"other")],
            "hi": [(0,"one"),(1,"one"),(2,"other"),("0.5","one"),("1.0","one"),("1.5","other")],
            "nl": [(0,"other"),(1,"one"),("1.0","other"),(2,"other")],
            "sv": [(0,"other"),(1,"one"),("1.0","other"),(2,"other")],
        }
        for tag in ("ja", "ko", "zh-Hans", "zh-Hant", "id", "vi"):
            cases[tag] = [(0,"other"),(1,"other"),(2,"other"),("0.5","other")]
        for tag, values in cases.items():
            for value, expected in values:
                with self.subTest(tag=tag, value=value):
                    count = Decimal(value) if isinstance(value, str) else value
                    self.assertEqual(i18n.plural_category(tag, count), expected)
                    self.assertEqual(i18n.plural_category(tag, -count), expected)
        for count in (None, True, [], "garbage", float("inf"), Decimal("NaN")):
            self.assertEqual(i18n.plural_category("ar", count), "other")

    def test_each_rule_validates_and_dispatches_its_own_categories(self):
        english = fixture_catalog("en")
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "en.json").write_text(json.dumps(english))
            (root / "languages.json").write_text(json.dumps({"approved": list(i18n.PLURAL_RULES)}))
            for tag, (_, categories) in i18n.PLURAL_RULES.items():
                catalog = fixture_catalog(tag)
                (root / (tag + ".json")).write_text(json.dumps(catalog))
                i18n.validate_catalog(catalog, english, complete=True, language=tag)
                loaded = i18n.Catalog(tag, root)
                for count in (0, 1, 2, 3, 11, 100, 1000000, Decimal("0.5"), Decimal("1.0")):
                    category = i18n.plural_category(tag, count)
                    self.assertEqual(loaded.text("{count} seconds", count=count), f"{category} {count} seconds")
                broken = deepcopy(catalog)
                forms = broken["messages"]["{count} seconds"]["forms"]
                forms["invented"] = "{count} seconds"
                with self.assertRaisesRegex(ValueError, "every supported category"):
                    i18n.validate_catalog(broken, english, complete=True, language=tag)
            self.assertEqual(i18n.check_released_catalogs(root), (51, 147))  # +1 automatic-learning explanation; privacy footer replaced

    def test_invalid_registry_catalog_and_direction_fail_closed(self):
        english = fixture_catalog("en")
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "en.json").write_text(json.dumps(english))
            for registry in ({"approved": ["en", "../../ar"]}, {"approved": ["en", []]},
                             {"approved": ["en", "ar", "ar"]}, [], {"approved": ["ar"]}):
                (root / "languages.json").write_text(json.dumps(registry))
                self.assertEqual(i18n.Catalog("ar", root).language, "en")
            (root / "languages.json").write_text(json.dumps({"approved": ["en", "ar"]}))
            for mutation in ("missing", "wrong-direction", "wrong-language", "bad-json", "wrong-rule"):
                catalog = fixture_catalog("ar")
                if mutation == "missing":
                    catalog["messages"].pop("Language")
                elif mutation == "wrong-direction":
                    catalog["direction"] = "ltr"
                elif mutation == "wrong-language":
                    catalog["language"] = "he"
                elif mutation == "wrong-rule":
                    catalog["plural_rule"] = "one-other"
                (root / "ar.json").write_text("invalid" if mutation == "bad-json" else json.dumps(catalog))
                self.assertEqual(i18n.Catalog("ar", root).language, "en")
                self.assertEqual(i18n.Catalog("ar", root).direction, "ltr")
            (root / "ar.json").write_text(json.dumps(fixture_catalog("ar")))
            (root / "languages.json").write_text('{"approved":["en"],"approved":["en","ar"]}')
            self.assertEqual(i18n.Catalog("ar", root).language, "en")
            (root / "languages.json").write_text(json.dumps({"approved": ["en", "ar"]}))
            broken = fixture_catalog("ar")
            broken["messages"]["Couldn’t save settings: {error}"]["text"] = "{error:bad-spec}"
            (root / "ar.json").write_text(json.dumps(broken))
            self.assertEqual(i18n.Catalog("ar", root).language, "en")
            (root / "en.json").write_text("broken")
            (root / "ar.json").write_text(json.dumps(fixture_catalog("ar")))
            self.assertEqual(i18n.Catalog("ar", root).language, "en")


if __name__ == "__main__":
    unittest.main()
