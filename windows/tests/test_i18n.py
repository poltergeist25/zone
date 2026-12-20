"""Translation contract checks. No camera, network, real settings, or locale mutation."""
import ast
from copy import deepcopy
from decimal import Decimal
import json
import re
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

from zone.i18n import LANGUAGE_CHOICES, PLURAL_RULES, language_preference, plural_category, Catalog, ROOT, check_released_catalogs, current_catalog, normalize_language, placeholders, resolve_language, t, validate_catalog


def frozen_category(rules, raw):
    """Small independent evaluator of the frozen CLDR relation grammar.

    CLDR '=' ranges match only integers; operands retain written fraction zeros.
    This oracle reads official rules rather than the implementation's families.
    """
    n = abs(Decimal(raw))
    whole, _, fraction = format(n, "f").partition(".")
    operands = {"n": n, "i": int(whole), "v": len(fraction),
                "f": int(fraction or "0")}

    def relation(text):
        match = re.fullmatch(r"([nivf])(?: % (\d+))? (!=|=) ([\d.,]+)", text.strip())
        if match is None:
            raise AssertionError("Unexpected frozen CLDR relation: " + text)
        operand, modulus, operator, ranges = match.groups()
        value = operands[operand]
        if modulus:
            value %= int(modulus)
        matched = False
        if value == int(value):
            for item in ranges.split(","):
                low, _, high = item.partition("..")
                matched |= int(low) <= value <= int(high or low)
        return matched if operator == "=" else not matched

    for category, source in rules.items():
        expression = source.split("@")[0].strip()
        if expression and any(all(relation(term) for term in group.split(" and "))
                              for group in expression.split(" or ")):
            return category.removeprefix("pluralRule-count-")
    return "other"


class LocalizationTests(unittest.TestCase):
    def test_next_languages_match_frozen_official_cardinals(self):
        root = Path(__file__).resolve().parent / "fixtures"
        contract = json.loads((root / "LANGUAGE-CONTRACT.json").read_text())
        frozen = json.loads((root / "CLDR-CARDINALS.json").read_text())["rules"]
        self.assertEqual([tag for tag, _ in LANGUAGE_CHOICES], contract["existing"] + contract["new"])
        families = {"bg": "one-number", "sk": "czech", "hr": "serbo-croatian",
                    "sr-Latn": "serbo-croatian", "sr-Cyrl": "serbo-croatian",
                    "lt": "lithuanian", "sl": "slovenian", "et": "one-other",
                    "ms": "other", "lv": "latvian", "fil": "filipino",
                    "bn": "hindi", "ur": "one-other", "ta": "one-number", "te": "one-number",
                    "fa": "hindi", "mr": "one-number", "gu": "hindi", "kn": "hindi",
                    "ml": "one-number", "pa-Guru": "punjabi"}
        self.assertEqual(contract["new"], list(families)[-10:])
        self.assertEqual(set(families), set(contract["existing"][30:] + contract["new"]))
        # Exhaust all small integers and fractions, plus operand-sensitive samples.
        samples = [str(i) for i in range(205)]
        samples += [f"{i}.{f:02d}" for i in (0, 1, 2, 11, 21) for f in range(100)]
        samples += ["1.0", "1.00", "1.1", "1.11", "1.21", "2.10", "0.4", "0.6", "0.9",
                    "0.001", "1.011", "2.121", "11.1", "19.9", "2.0", "1E+2", "1.0E-2"]
        for tag in families:
            rules = frozen[tag.split("-")[0]]
            self.assertEqual(PLURAL_RULES[tag], (families[tag], {key.removeprefix("pluralRule-count-") for key in rules}))
            for raw in samples:
                expected = frozen_category(rules, raw)
                for sign in ("", "-"):
                    with self.subTest(tag=tag, count=sign + raw):
                        self.assertEqual(plural_category(tag, Decimal(sign + raw)), expected)
            for invalid in (None, True, [], "invalid", Decimal("NaN"), Decimal("Infinity")):
                self.assertEqual(plural_category(tag, invalid), "other")

    def test_visible_fraction_regressions_and_canonical_rule_aliases(self):
        cases = {
            "bg": [("1", "one"), ("1.0", "one")],
            "sk": [("1", "one"), ("1.0", "many"), ("2.10", "many")],
            "hr": [("1", "one"), ("1.0", "other"), ("1.1", "one"), ("1.11", "other"), ("1.21", "one"), ("2.10", "other")],
            "lt": [("2.0", "few"), ("2.1", "many"), ("11.0", "other"), ("11.1", "many")],
            "sl": [("1", "one"), ("1.0", "few"), ("102", "two")],
            "et": [("1", "one"), ("1.0", "other")],
            "lv": [("1.0", "one"), ("1.11", "zero"), ("1.21", "one"), ("1.011", "one"), ("11.1", "one"), ("2.10", "other")],
            "fil": [("0", "one"), ("4", "other"), ("1.0", "one"), ("0.4", "other"), ("0.6", "other"), ("0.9", "other")],
            "bn": [("0", "one"), ("0.5", "one"), ("1", "one"), ("1.0", "one"), ("1.5", "other"), ("2", "other")],
            "ur": [("1", "one"), ("1.0", "other"), ("0", "other"), ("0.5", "other"), ("21", "other")],
            "ta": [("1", "one"), ("1.0", "one"), ("1.00", "one"), ("0", "other"), ("0.5", "other"), ("1.1", "other")],
            "pa-Guru": [("0", "one"), ("0.0", "one"), ("1", "one"), ("1.0", "one"), ("0.5", "other"),
                        ("0.1", "other"), ("1.1", "other"), ("2", "other")],
        }
        cases["fa"] = cases["gu"] = cases["kn"] = cases["bn"]
        cases["te"] = cases["mr"] = cases["ml"] = cases["ta"]
        cases["sr-Latn"] = cases["sr-Cyrl"] = cases["hr"]
        for tag, values in cases.items():
            for raw, expected in values:
                with self.subTest(tag=tag, count=raw):
                    self.assertEqual(plural_category(tag, Decimal(raw)), expected)
        for alias, tag in [("sr", "sr-Cyrl"), ("sr-Latn-RS-u-nu-latn", "sr-Latn"),
                           ("sh-BA", "sr-Latn"), ("tl-PH", "fil"), ("ms-SG", "ms"),
                           ("pa", "pa-Guru"), ("pa-IN", "pa-Guru"), ("pa-Guru-IN", "pa-Guru"),
                           ("bn-BD", "bn"), ("ur-IN", "ur"), ("fa-AF", "fa"), ("ta-LK", "ta")]:
            for raw in ("1", "1.0", "1.1", "1.11", "2.10", "0.4"):
                self.assertEqual(plural_category(alias, Decimal(raw)), plural_category(tag, Decimal(raw)))

    def test_fifty_language_script_region_and_unsupported_script_negotiation(self):
        tags = [tag for tag, _ in LANGUAGE_CHOICES]
        for requested, expected in [
                ("pa", "pa-Guru"), ("pa-IN", "pa-Guru"), ("pa_IN.UTF-8", "pa-Guru"), ("pa-Guru", "pa-Guru"),
                ("pa-Guru-IN", "pa-Guru"), ("pa-Guru-PK", "pa-Guru"), ("PA-guru-in-u-nu-latn", "pa-Guru"),
                ("pa-Arab", "en"), ("pa-Arab-PK", "en"), ("pa-PK", "en"), ("pa_PK", "en"), ("pa-Latn", "en"),
                ("pa-Arab-u-nu-arab", "en"), ("pnb", "en"), ("pa-Guru-Arab", "en"),
                ("bn-BD", "bn"), ("bn-IN", "bn"), ("bn-Beng-BD", "bn"), ("bn-Latn", "en"),
                ("ur-PK", "ur"), ("ur-IN", "ur"), ("ur-Arab-PK", "ur"), ("ur-Latn", "en"),
                ("ur-Aran", "ur"), ("ur-Aran-PK", "ur"), ("ur_Aran_PK", "ur"), ("ur-Aran-IN-u-nu-latn", "ur"),
                ("ur-Latn-PK", "en"), ("ur-Arab-Aran", "en"), ("ur-Deva", "en"), ("fa-Aran", "en"),
                ("fa-IR", "fa"), ("fa-AF", "fa"), ("fa-Arab-IR", "fa"), ("fa-Latn", "en"), ("fa-Cyrl", "en"),
                ("ta-IN", "ta"), ("ta-LK", "ta"), ("ta-SG", "ta"), ("ta-Latn", "en"),
                ("te-IN", "te"), ("mr-IN", "mr"), ("mr-Deva-IN", "mr"), ("mr-Latn", "en"),
                ("gu-IN", "gu"), ("kn-IN", "kn"), ("ml-IN", "ml"), ("ml-Mlym-IN-u-nu-latn", "ml"),
                ("hi-IN", "hi"), ("hi-Latn", "hi")]:
            with self.subTest(requested=requested):
                self.assertEqual(resolve_language([requested], tags), expected)
                self.assertEqual(resolve_language([requested], ["en"]), "en")
        # An unsupported Shahmukhi preference falls through to the next choice.
        self.assertEqual(resolve_language(["pa-Arab-PK", "ur-PK"], tags), "ur")
        self.assertEqual(resolve_language(["pa-PK", "pa-IN"], tags), "pa-Guru")
        # Apple maximizes Urdu to Nastaliq (ur-Aran-PK); Windows must agree.
        self.assertEqual(resolve_language(["ur-Aran-PK"], ["en", "ur"]), "ur")
        self.assertEqual(resolve_language(["ur-Latn-PK", "fr"], tags), "fr")
        self.assertEqual(Catalog("ur-Aran-PK").language, "ur")
        self.assertEqual(Catalog("ur-Aran-PK").direction, "rtl")
        self.assertEqual(resolve_language(["pa"], ["en", "hi"]), "en")
        self.assertEqual(Catalog("pa").language, "pa-Guru")
        self.assertEqual(Catalog("pa-Arab-PK").language, "en")
        self.assertEqual(Catalog("ur-PK").direction, "rtl")
        self.assertEqual(Catalog("fa-IR").direction, "rtl")
        self.assertEqual(Catalog("bn-BD").direction, "ltr")
        for alias in ["pa", "pa-IN", "pa-guru", "bn-BD", "ur-PK", "fa-IR"]:
            self.assertEqual(language_preference(alias), "system")
        for tag in ["bn", "ur", "ta", "te", "fa", "mr", "gu", "kn", "ml", "pa-Guru"]:
            self.assertEqual(language_preference(tag), tag)

    def test_fifty_language_plural_boundaries_and_numeric_operands(self):
        counts = ["0", "1", "1.0", "0.5", "1.5", "2", "11", "21", "101", "1000000", "0.0", "1.00"]
        expected = {
            "bn": "one one one one other other other other other other one one",
            "ur": "other one other other other other other other other other other other",
            "ta": "other one one other other other other other other other other one",
            "pa-Guru": "one one one other other other other other other other one one",
        }
        for tag in ("fa", "gu", "kn"):
            expected[tag] = expected["bn"]
        for tag in ("te", "mr", "ml"):
            expected[tag] = expected["ta"]
        for tag, categories in expected.items():
            self.assertEqual(len(categories.split()), len(counts))
            for raw, category in zip(counts, categories.split()):
                for signed in (raw, "-" + raw):
                    with self.subTest(tag=tag, count=signed):
                        self.assertEqual(plural_category(tag, Decimal(signed)), category)
            # Python numbers carry no written precision: float 1.0 is numeric one.
            self.assertEqual(plural_category(tag, 1), plural_category(tag, Decimal("1")))
            self.assertEqual(plural_category(tag, 0.5), plural_category(tag, Decimal("0.5")))
            for value in [None, "invalid", Decimal("NaN"), Decimal("Infinity")]:
                self.assertEqual(plural_category(tag, value), "other")
        self.assertEqual(plural_category("ur", 1.0), "other")
        self.assertEqual(plural_category("ta", 1.0), "one")
        self.assertEqual(plural_category("pa", Decimal("0.5")), "other")
        catalog = Catalog("pa-Guru")
        self.assertEqual(catalog.text("{count} seconds", count=0), catalog.messages["{count} seconds"]["forms"]["one"].format(count=0))

    def test_normalized_os_language_matches_only_approved_catalogs(self):
        self.assertEqual(normalize_language("pt_BR.UTF-8"), "pt-br")
        self.assertEqual(resolve_language(["es-MX", "fr-CA"], ["en", "es", "fr"]), "es")
        self.assertEqual(resolve_language(["fr-CA"], ["en", "fr"]), "fr")
        self.assertEqual(resolve_language(["de-DE"], ["en"]), "en")
        self.assertEqual(resolve_language(["zz", "es"], ["en", "es"]), "es")

    def test_all_fifty_one_locales_are_released(self):
        languages = ["en", "es", "fr", "de", "pt-BR", "ja", "ko", "zh-Hans", "ar", "he",
                     "it", "zh-Hant", "pl", "id", "tr", "ru", "nl", "vi", "hi", "sv", "uk", "cs", "th", "ro", "fi", "da", "nb", "hu", "el", "pt-PT", "bg", "sk", "hr", "lt", "sr-Latn", "sr-Cyrl", "sl", "et", "ms", "lv", "fil",
                     "bn", "ur", "ta", "te", "fa", "mr", "gu", "kn", "ml", "pa-Guru"]
        self.assertEqual(json.loads((ROOT/"languages.json").read_text())["approved"], languages)
        self.assertEqual(Catalog("es-MX").language, "es")
        self.assertEqual(check_released_catalogs(), (51, len(Catalog().messages)))
        for tag in languages:
            with self.subTest(tag=tag):
                self.assertEqual(Catalog(tag).language, tag)

    def test_new_locale_negotiation_and_exact_preferences(self):
        tags = [tag for tag, _ in LANGUAGE_CHOICES]
        self.assertEqual(len(tags), 51)
        self.assertEqual(tags[20:], ["uk", "cs", "th", "ro", "fi", "da", "nb", "hu", "el", "pt-PT", "bg", "sk", "hr", "lt", "sr-Latn", "sr-Cyrl", "sl", "et", "ms", "lv", "fil",
                                     "bn", "ur", "ta", "te", "fa", "mr", "gu", "kn", "ml", "pa-Guru"])
        self.assertEqual(set(PLURAL_RULES), set(tags))
        for requested, expected in [("pt", "pt-BR"), ("pt_PT", "pt-PT"), ("pt-PT", "pt-PT"),
                                    ("nb", "nb"), ("nb-NO", "nb"), ("no", "nb"), ("no-NO", "nb"),
                                    ("nn", "en"), ("nn-NO", "en"), ("uk-UA", "uk"), ("ru-UA", "ru"),
                                    ("cs-CZ", "cs"), ("th-TH", "th"), ("ro-RO", "ro"),
                                    ("fi-FI", "fi"), ("da-DK", "da"), ("hu-HU", "hu"), ("el-GR", "el")]:
            with self.subTest(requested=requested):
                self.assertEqual(resolve_language([requested], tags), expected)
                self.assertEqual(resolve_language([requested], ["en"]), "en")
        self.assertEqual(resolve_language(["uk-UA", "ru"], ["en", "ru"]), "ru")
        self.assertEqual(resolve_language(["uk-UA"], ["en", "ru"]), "en")
        self.assertEqual(resolve_language(["nn-NO"], ["en", "nb"]), "en")
        for tag in tags:
            self.assertEqual(language_preference(tag), tag)
        for alias in ["no", "no-NO", "nb-NO", "pt_PT", "nn", "nn-NO"]:
            self.assertEqual(language_preference(alias), "system")

    def test_new_plural_boundaries_preserve_visible_decimal_operands(self):
        counts = ["0", "1", "1.0", "1.5", "2", "4", "5", "11", "21", "22", "101", "1000000"]
        expected = {
            "uk": "many one other other few few many many one few one many",
            "cs": "other one many many few few other other other other other other",
            "th": "other other other other other other other other other other other other",
            "ro": "few one few few few few few few other other few other",
            "fi": "other one other other other other other other other other other other",
            "da": "other one one one other other other other other other other other",
            "nb": "other one one other other other other other other other other other",
            "hu": "other one one other other other other other other other other other",
            "el": "other one one other other other other other other other other other",
            "pt-PT": "other one other other other other other other other other other many",
        }
        for tag, categories in expected.items():
            self.assertEqual(len(categories.split()), len(counts))
            for raw, category in zip(counts, categories.split()):
                for signed in (raw, "-" + raw):
                    with self.subTest(tag=tag, count=signed):
                        self.assertEqual(plural_category(tag, Decimal(signed)), category)
        for raw, category in [("0.1", "one"), ("0.10", "one"), ("0.0", "other"),
                              ("1.00", "one"), ("1.50", "one"), ("2.1", "other")]:
            self.assertEqual(plural_category("da", Decimal(raw)), category)
        for raw, category in [("19", "few"), ("20", "other"), ("100", "other"),
                              ("119", "few"), ("120", "other"), ("0.00", "few")]:
            self.assertEqual(plural_category("ro", Decimal(raw)), category)
        self.assertEqual(plural_category("uk", 21), "one")
        self.assertEqual(plural_category("pt-BR", 0), "one")
        self.assertEqual(plural_category("pt-PT", 0), "other")
        self.assertEqual(plural_category("pt-PT", Decimal("1000000.0")), "other")
        for value in [None, "invalid", Decimal("NaN"), Decimal("Infinity")]:
            for tag in expected:
                self.assertEqual(plural_category(tag, value), "other")

    def test_new_catalog_families_validate_and_load_using_synthetic_complete_catalogs(self):
        english = json.loads((ROOT / "en.json").read_text())
        tags = [tag for tag, _ in LANGUAGE_CHOICES][20:]
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "en.json").write_text(json.dumps(english))
            (root / "languages.json").write_text(json.dumps({"approved": ["en", *tags]}))
            for tag in tags:
                family, categories = PLURAL_RULES[tag]
                fixture = deepcopy(english)
                fixture.update(language=tag, plural_rule=family, direction="rtl" if tag in ("ur", "fa") else "ltr")
                fixture["messages"]["Camera off"]["text"] = "QA " + tag
                for key, entry in fixture["messages"].items():
                    if "forms" in entry:
                        entry["forms"] = {category: key for category in categories}
                path = root / (tag + ".json")
                path.write_text(json.dumps(fixture))
                with self.subTest(tag=tag):
                    self.assertEqual(Catalog(tag, root).language, tag)
                    self.assertEqual(Catalog(tag, root).text("Camera off"), "QA " + tag)
                    self.assertEqual(Catalog(tag, root).text("{count} seconds", count=2), "2 seconds")
                    broken = deepcopy(fixture)
                    unsupported = "two" if "two" not in categories else "invented"
                    broken["messages"]["{count} seconds"]["forms"][unsupported] = "{count} QA"
                    with self.assertRaisesRegex(ValueError, "every supported category"):
                        validate_catalog(broken, english, complete=True, language=tag)
                    if len(categories) > 1:
                        broken = deepcopy(fixture)
                        del broken["messages"]["{count} seconds"]["forms"][next(c for c in categories if c != "other")]
                        with self.assertRaisesRegex(ValueError, "every supported category"):
                            validate_catalog(broken, english, complete=True, language=tag)
                    broken = deepcopy(fixture)
                    broken["plural_rule"] = "unimplemented"
                    path.write_text(json.dumps(broken))
                    self.assertEqual(Catalog(tag, root).language, "en")
                    path.write_text(json.dumps(fixture))
            self.assertEqual(check_released_catalogs(root), (32, len(english["messages"])))

    def test_release_gate_rejects_incomplete_wrong_language_and_plural_catalogs(self):
        english = json.loads((ROOT/"en.json").read_text())
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root/"en.json").write_text(json.dumps(english))
            (root/"languages.json").write_text(json.dumps({"approved": ["en", "de"]}))
            translated = deepcopy(english)
            translated["language"] = "de"
            translated["messages"].pop("Camera off")
            (root/"de.json").write_text(json.dumps(translated))
            with self.assertRaisesRegex(ValueError, "every English key"):
                check_released_catalogs(root)
            translated = deepcopy(english)
            (root/"de.json").write_text(json.dumps(translated))
            with self.assertRaisesRegex(ValueError, "language metadata"):
                check_released_catalogs(root)
            translated["language"] = "de"
            translated["plural_rule"] = "untested-rule"
            (root/"de.json").write_text(json.dumps(translated))
            with self.assertRaisesRegex(ValueError, "plural-rule"):
                check_released_catalogs(root)
            translated["plural_rule"] = "one-other"
            translated["messages"]["{count} seconds"]["forms"].pop("one")
            (root/"de.json").write_text(json.dumps(translated))
            with self.assertRaisesRegex(ValueError, "every supported category"):
                check_released_catalogs(root)

    def test_every_english_entry_preserves_current_text_and_named_fields(self):
        c = Catalog()
        self.assertGreater(len(c.messages), 100)
        for key, entry in c.messages.items():
            with self.subTest(key=key):
                if "text" in entry:
                    values = {field: "VALUE" for field in placeholders(key)}
                    self.assertEqual(c.text(key, **values), key.format(**values))
                self.assertTrue(entry["context"])

    def test_named_arguments_reorder_safely_and_missing_arguments_fail(self):
        self.assertEqual(t("{reason}. Camera off; turn Camera on when you’re ready.", reason="Sleep"), "Sleep. Camera off; turn Camera on when you’re ready.")
        with self.assertRaisesRegex(ValueError, "Missing translation"):
            t("Couldn’t save settings: {error}")
        with self.assertRaises(ValueError):
            placeholders("{error.__class__}")

    def test_plural_and_unicode_are_not_concatenated(self):
        self.assertEqual(t("{count} seconds", count=1), "1 second")
        self.assertEqual(t("{count} seconds", count=2), "2 seconds")
        self.assertEqual(t("Couldn’t save settings: {error}", error="é 日本語 العربية"), "Couldn’t save settings: é 日本語 العربية")

    def test_incomplete_or_invalid_approved_catalog_falls_back_to_english(self):
        english = json.loads((ROOT/"en.json").read_text())
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root/"en.json").write_text(json.dumps(english))
            (root/"languages.json").write_text(json.dumps({"approved": ["en", "de"]}))
            draft = deepcopy(english)
            draft["language"] = "de"
            draft["messages"]["Camera off"]["text"] = "Kamera aus"
            (root/"de.json").write_text(json.dumps(draft))
            c = Catalog("de-DE", root)
            self.assertEqual(c.text("Camera off"), "Kamera aus")
            self.assertEqual(c.text("Pause"), "Pause")
            draft["messages"].pop("Pause")
            (root/"de.json").write_text(json.dumps(draft))
            self.assertEqual(Catalog("de", root).language, "en")
            draft["messages"] = {"Couldn’t save settings: {error}": {"text": "Wrong {unexpected}", "context": "Broken QA fixture"}}
            (root/"de.json").write_text(json.dumps(draft))
            self.assertEqual(Catalog("de", root).language, "en")
            (root/"de.json").unlink()
            self.assertEqual(Catalog("de", root).language, "en")

    def test_unknown_keys_remain_readable_and_catalog_is_cached(self):
        self.assertEqual(t("Unknown provider diagnostic"), "Unknown provider diagnostic")
        self.assertIs(current_catalog(), current_catalog())

    def test_missing_or_malformed_base_resources_preserve_readable_english(self):
        with tempfile.TemporaryDirectory() as tmp:
            self.assertEqual(Catalog("es", tmp).text("Camera off"), "Camera off")
            (Path(tmp)/"en.json").write_text("not json")
            (Path(tmp)/"languages.json").write_text("not json")
            self.assertEqual(Catalog("de", tmp).text("Couldn’t save settings: {error}", error="disk"), "Couldn’t save settings: disk")

    def test_all_literal_runtime_lookups_and_display_states_have_context(self):
        catalog = Catalog().messages
        for path in Path(__file__).resolve().parents[1].joinpath("zone").glob("*.py"):
            for node in ast.walk(ast.parse(path.read_text())):
                if isinstance(node, ast.Call) and isinstance(node.func, ast.Name) and node.func.id == "t" and node.args and isinstance(node.args[0], ast.Constant):
                    self.assertIn(node.args[0].value, catalog, f"{path.name}:{node.lineno}")
        for state in ["Green", "Yellow", "Red", "Camera off", "Paused", "Finding you", "Height saved", "Hold your comfortable height", "Set your height", "One person at a time", "Camera interrupted", "Couldn’t save height. Try again."]:
            self.assertIn(state, catalog)

    def test_user_facing_qt_literals_cannot_bypass_catalog(self):
        functions = {"QLabel", "QPushButton", "QCheckBox", "QAction", "setText", "setAccessibleName", "setAccessibleDescription", "setToolTip", "setWindowTitle", "addItem"}
        for name in ["ui.py", "progress_view.py"]:
            path = Path(__file__).resolve().parents[1]/"zone"/name
            for node in ast.walk(ast.parse(path.read_text())):
                if not isinstance(node, ast.Call) or not node.args:
                    continue
                func = node.func.id if isinstance(node.func, ast.Name) else node.func.attr if isinstance(node.func, ast.Attribute) else ""
                value = node.args[0]
                if func in functions and isinstance(value, ast.Constant) and isinstance(value.value, str):
                    self.assertIn(value.value, ["", "—"], f"Untranslated display string {name}:{node.lineno}")

    def test_privacy_and_learning_copy_is_consumed_and_translated_everywhere(self):
        root = Path(__file__).resolve().parents[1]/"zone"
        privacy = "Zone never records or broadcasts."
        learning = next(key for key in Catalog().messages if key.startswith("As you work, Zone learns"))
        self.assertIn('bind_text(QLabel(), "'+privacy+'")', (root/"ui.py").read_text())
        self.assertIn('bind_text(QLabel(), "'+learning+'")', (root/"progress_view.py").read_text())
        for tag in json.loads((root/"locales/languages.json").read_text())["approved"]:
            messages = json.loads((root/"locales"/(tag+".json")).read_text())["messages"]
            self.assertNotIn("On this PC. Always private.", messages, tag)
            for key in (privacy, learning):
                self.assertIn("Zone", messages[key]["text"], tag)
                if tag != "en":
                    self.assertNotEqual(messages[key]["text"], key, tag+" leaks English")

    def test_frozen_packaging_includes_catalogs_and_installer_messages_are_external(self):
        root = Path(__file__).resolve().parents[1]
        self.assertIn("--add-data 'zone/locales;zone/locales'", (root/"build.ps1").read_text())
        installer = (root/"packaging/Zone.iss").read_text()
        self.assertIn("[CustomMessages]", installer)
        for key in ["DesktopShortcut", "ReleaseCameraFailed", "SafeUpdateFailed", "OpenAfterUpdate", "CloseBeforeUninstall"]:
            self.assertIn("english."+key+"=", installer)

    def test_translation_import_has_no_camera_model_or_qt_import_side_effect(self):
        result = subprocess.run([sys.executable, "-c", "import sys; import zone.i18n; assert not any(x in sys.modules for x in ['cv2','mediapipe','PySide6.QtWidgets']); print('clean')"], capture_output=True, text=True, check=True)
        self.assertEqual(result.stdout.strip(), "clean")

    def test_qt_controls_consume_a_fixture_translation_without_changing_state_ids(self):
        from PySide6.QtWidgets import QApplication
        from zone.core import Store, Result
        from zone.ui import MainWindow
        app = QApplication.instance() or QApplication([])
        english = json.loads((ROOT/"en.json").read_text())
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root/"en.json").write_text(json.dumps(english))
            (root/"languages.json").write_text(json.dumps({"approved": ["en", "de"]}))
            fixture = deepcopy(english)
            fixture["language"] = "de"
            for key, text in {"Camera off": "Kamera aus", "Progress": "Fortschritt", "Green": "Grün"}.items():
                fixture["messages"][key]["text"] = text
            (root/"de.json").write_text(json.dumps(fixture))
            with patch("zone.i18n.current_catalog", return_value=Catalog("de", root)):
                window = MainWindow(Store(root/"settings.json"), root/"unused.task", preview=True)
                try:
                    self.assertEqual(window.camera_button.text(), "Kamera aus")
                    self.assertEqual(window.nav_buttons[1].text(), "Fortschritt")
                    window.session.result = Result("Green", score=100)
                    window.refresh_controls()
                    self.assertEqual(window.status.text(), "Grün")
                    self.assertEqual(window.session.result.state, "Green")
                    self.assertIsNone(window.worker)
                finally:
                    window.timer.stop()
                    window.visible_timer.stop()
                    window.save_timer.stop()
                    window.card.hide()
                    window.hide()
                    window.deleteLater()
                    app.processEvents()


if __name__ == "__main__":
    unittest.main()
