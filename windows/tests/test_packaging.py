import importlib.util
import json
import re
import shutil
from pathlib import Path
import struct
import tempfile
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location("zone_packaging_prepare", ROOT / "packaging/prepare.py")
prepare = importlib.util.module_from_spec(spec)
spec.loader.exec_module(prepare)


class PackagingTests(unittest.TestCase):
    def test_next_locale_installer_inputs_are_complete_canonical_and_fail_closed(self):
        expected = {
            "bn": ("bengali", "Bengali.islu"), "ur": ("urdu", "Urdu.isl"),
            "ta": ("tamil", "Tamil.isl"), "te": ("telugu", "Telugu.isl"),
            "fa": ("farsi", "Farsi.isl"), "mr": ("marathi", "Marathi.islu"),
            "gu": ("gujarati", "Gujarati.isl"), "kn": ("kannada", "Kannada.isl"),
            "ml": ("malayalam", "Malayalam.isl"), "pa-Guru": ("punjabi", "Punjabi.isl"),
        }
        self.assertEqual(list(expected), json.loads((ROOT / "zone/locales/languages.json").read_text())["approved"][-10:])
        self.assertEqual(prepare.PRODUCT_OWNED, {"fil", "te", "gu", "kn", "ml", "pa-Guru"})
        self.assertEqual({tag: prepare.INSTALLER_LANGUAGES[tag] for tag in expected}, expected)
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            compiler = root / "ISCC.exe"
            compiler.write_bytes(b"synthetic compiler; never executed")
            languages = root / "Languages"
            languages.mkdir()
            output = root / "languages.iss"
            messages = {"translations": {tag: {key: "QA " + tag for key in prepare.INSTALLER_MESSAGES}
                                         for tag in expected}}
            for tag, (_, filename) in expected.items():
                if tag not in prepare.PRODUCT_OWNED:
                    with self.assertRaisesRegex(ValueError, "language file is missing"):
                        prepare.installer_languages(compiler, messages, [tag], output)
                    self.assertFalse(output.exists())
                    self.assertFalse(output.with_suffix(".json").exists())
                (languages / filename).write_text("synthetic vendor input " + filename)
            receipt = prepare.installer_languages(compiler, messages, list(expected), output)
            self.assertEqual([item["tag"] for item in receipt["languages"]], list(expected))
            include = output.read_text(encoding="utf-8-sig")
            origins = {item["tag"]: item["origin"] for item in receipt["languages"]}
            for tag, (name, filename) in expected.items():
                if tag in prepare.PRODUCT_OWNED:
                    self.assertIn(f'Name: "{name}"; MessagesFile: "{(ROOT / "packaging/product-languages" / filename).resolve()}"', include)
                    self.assertEqual(origins[tag], "product-owned")
                else:
                    self.assertIn(f'Name: "{name}"; MessagesFile: "compiler:Languages\\{filename}"', include)
                    self.assertEqual(origins[tag], "compiler")
                expected_lines = 5 + {"bn": 67, "mr": 67 + 2, "ur": 23 + 2}.get(tag, 0)
                self.assertEqual(sum(line.startswith(name + ".") for line in include.splitlines()), expected_lines)
            before = output.read_bytes(), output.with_suffix(".json").read_bytes()
            del messages["translations"]["pa-Guru"]["DesktopShortcut"]
            with self.assertRaisesRegex(ValueError, "all five"):
                prepare.installer_languages(compiler, messages, list(expected), output)
            self.assertEqual((output.read_bytes(), output.with_suffix(".json").read_bytes()), before)
            for alias in ("pa", "pa-guru", "pa-Arab", "pa-IN", "bn-BD", "ur-PK", "fa-IR", "ta-LK"):
                with self.assertRaisesRegex(ValueError, "Unsupported installer language"):
                    prepare.installer_languages(compiler, messages, [alias], output)

    def test_fifty_one_locale_installer_mapping_and_default_build_request(self):
        expected = ["es", "fr", "de", "pt-BR", "ja", "ko", "zh-Hans", "ar", "he", "it", "zh-Hant",
                    "pl", "id", "tr", "ru", "nl", "vi", "hi", "sv", "uk", "cs", "th", "ro", "fi", "da", "nb", "hu", "el", "pt-PT", "bg", "sk", "hr", "lt", "sr-Latn", "sr-Cyrl", "sl", "et", "ms", "lv", "fil",
                    "bn", "ur", "ta", "te", "fa", "mr", "gu", "kn", "ml", "pa-Guru"]
        self.assertEqual(list(prepare.INSTALLER_LANGUAGES), expected)
        self.assertEqual(expected, json.loads((ROOT / "zone/locales/languages.json").read_text())["approved"][1:])
        new_files = ["Ukrainian.isl", "Czech.isl", "Thai.isl", "Romanian.isl", "Finnish.isl", "Danish.isl",
                     "Norwegian.isl", "Hungarian.isl", "Greek.isl", "Portuguese.isl",
                     "Bulgarian.isl", "Slovak.isl", "Croatian.isl", "Lithuanian.isl",
                     "SerbianLatin.isl", "SerbianCyrillic.isl", "Slovenian.isl", "Estonian.isl",
                     "Malaysian.isl", "Latvian.isl", "Filipino.isl",
                     "Bengali.islu", "Urdu.isl", "Tamil.isl", "Telugu.isl", "Farsi.isl", "Marathi.islu",
                     "Gujarati.isl", "Kannada.isl", "Malayalam.isl", "Punjabi.isl"]
        self.assertEqual([prepare.INSTALLER_LANGUAGES[tag][1] for tag in expected[19:]], new_files)
        defaults = re.search(r"\$InstallerLanguages = @\(([^)]+)\)", (ROOT / "build.ps1").read_text()).group(1)
        self.assertEqual(re.findall(r"'([^']+)'", defaults), expected)
        for unsupported in ("nn", "pa", "pa-Arab", "pa-PK"):
            self.assertNotIn(unsupported, prepare.INSTALLER_LANGUAGES)

    def test_hindi_compatibility_overrides_require_complete_safe_source_bound_messages(self):
        with tempfile.TemporaryDirectory() as temp:
            directory = Path(temp)
            baseline = directory / "hindi-installer-baseline.json"
            baseline.write_bytes((ROOT / "packaging/hindi-installer-baseline.json").read_bytes())
            catalog = directory / "hindi-installer-overrides.json"
            source = json.loads(baseline.read_text())["messages"]
            # English here is an explicitly synthetic validator fixture, never
            # an authored/published Hindi catalog.
            with self.assertRaisesRegex(ValueError, "missing or changed"):
                prepare.hindi_installer_overrides(directory)
            catalog.write_text(json.dumps(source))
            messages, evidence = prepare.hindi_installer_overrides(directory)
            self.assertEqual(messages, source)
            self.assertEqual(evidence["sha256"], prepare.digest(catalog))
            broken = dict(source)
            broken.pop("ErrorExtractionFailed")
            catalog.write_text(json.dumps(broken))
            with self.assertRaisesRegex(ValueError, "every source message"):
                prepare.hindi_installer_overrides(directory)
            for value in ("Missing %1", "Bad\n[Code]", "{#Unsafe}", " "):
                broken = {**source, "ErrorDownloadFailed": value}
                catalog.write_text(json.dumps(broken))
                with self.assertRaisesRegex(ValueError, "invalid"):
                    prepare.hindi_installer_overrides(directory)
            catalog.write_text(json.dumps(source))
            with patch.object(Path, "is_symlink", lambda path: path.name == catalog.name):
                with self.assertRaisesRegex(ValueError, "missing or changed"):
                    prepare.hindi_installer_overrides(directory)
            baseline.write_bytes(baseline.read_bytes() + b" ")
            with self.assertRaisesRegex(ValueError, "missing or changed"):
                prepare.hindi_installer_overrides(directory)

    def test_explicit_pinned_vendor_snapshot_fills_missing_compiler_languages(self):
        vendor = ROOT / "packaging/vendor-languages"
        directory, provenance = prepare.verified_vendor_languages(vendor)
        self.assertEqual(provenance["source_commit"], prepare.VENDOR_LANGUAGE_COMMIT)
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            compiler = root / "ISCC.exe"
            compiler.write_bytes(b"synthetic compiler; never executed")
            output = root / "languages.iss"
            translations = {"translations": {tag: {key: "QA supplied message" for key in prepare.INSTALLER_MESSAGES}
                                               for tag in prepare.INSTALLER_LANGUAGES}}
            receipt = prepare.installer_languages(compiler, translations, list(prepare.INSTALLER_LANGUAGES), output, vendor)
            text = output.read_text(encoding="utf-8-sig")
            self.assertEqual(len(receipt["languages"]), 50)
            self.assertTrue(all(item["origin"] == ("product-owned" if item["tag"] in prepare.PRODUCT_OWNED else "pinned-vendor")
                                for item in receipt["languages"]))
            for filename in ("Tamil.isl", "Farsi.isl", "Urdu.isl", "Bengali.islu", "Marathi.islu"):
                self.assertIn(f'MessagesFile: "{directory / filename}"', text)
            urls = {entry["file"]: entry["url"] for entry in provenance["files"]}
            self.assertNotIn("/Unofficial/", urls["Tamil.isl"])
            for filename in ("Farsi.isl", "Urdu.isl", "Bengali.islu", "Marathi.islu"):
                self.assertIn("/Unofficial/" + filename, urls[filename])
            # Unchanged upstream headers are corrected only by script options.
            self.assertIn("[LangOptions]\nmarathi.LanguageID=$044E\nmarathi.LanguageName=मराठी\n", text)
            self.assertIn("[LangOptions]\nurdu.LanguageName=اردو\nurdu.RightToLeft=yes\n", text)
            self.assertIn(b"LanguageName=<0939><093F><0902><0926><0940>", (directory / "Marathi.islu").read_bytes())
            for tag in ("bn", "mr", "ur"):
                item = next(item for item in receipt["languages"] if item["tag"] == tag)
                self.assertEqual(item["compatibility_overrides"]["authorship"], "Zone translation")
                self.assertFalse(item["compatibility_overrides"]["upstream_translation"])
            self.assertIn(f'MessagesFile: "{directory / "ChineseSimplified.isl"}"', text)
            self.assertIn(f'MessagesFile: "{directory / "ChineseTraditional.isl"}"', text)
            self.assertIn(f'MessagesFile: "{directory / "Hindi.islu"}"', text)
            self.assertIn("[Messages]\nhindi.", text)
            hindi = next(item for item in receipt["languages"] if item["tag"] == "hi")
            self.assertEqual(hindi["compatibility_overrides"]["authorship"], "Zone translation")
            self.assertFalse((root / "Languages").exists(), "Do not change the compiler installation")
            (root / "Languages").mkdir()
            (root / "Languages/ChineseSimplified.isl").write_text("synthetic compiler-local fixture")
            receipt = prepare.installer_languages(compiler, translations, ["zh-Hans"], output, vendor)
            self.assertEqual(receipt["languages"][0]["origin"], "compiler")
            self.assertIn("compiler:Languages\\ChineseSimplified.isl", output.read_text(encoding="utf-8-sig"))

    def test_vendor_fallback_rejects_changed_bytes_manifest_and_symlinks(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            vendor = root / "vendor"
            # Synthetic complete snapshot keeps tamper checks independent of
            # the parent's real vendor-file/manifest integration.
            vendor.mkdir()
            files = []
            for tag, (_, filename) in prepare.INSTALLER_LANGUAGES.items():
                if tag in prepare.PRODUCT_OWNED:
                    continue
                path = vendor / filename
                path.write_text("synthetic vendor input " + filename)
                source_path = "Unofficial/" + filename if filename in prepare.VENDOR_UNOFFICIAL else filename
                files.append({"file": filename, "bytes": path.stat().st_size, "sha256": prepare.digest(path),
                              "url": f"https://raw.githubusercontent.com/jrsoftware/issrc/{prepare.VENDOR_LANGUAGE_COMMIT}/Files/Languages/{source_path}"})
            manifest = vendor / "manifest.json"
            manifest.write_text(json.dumps({"schema": 1, "source_commit": prepare.VENDOR_LANGUAGE_COMMIT,
                                            "source_repository": "https://github.com/jrsoftware/issrc", "files": files}))
            pin = patch.object(prepare, "VENDOR_LANGUAGE_MANIFEST_SHA256", prepare.digest(manifest))
            pin.start()
            self.addCleanup(pin.stop)
            prepare.verified_vendor_languages(vendor)
            # New source locations are determined by a pinned parent lookup,
            # without changing old official/unofficial provenance contracts.
            provenance = json.loads(manifest.read_text())
            for entry in provenance["files"]:
                if entry["file"] in prepare.VENDOR_SOURCE_LOOKUP:
                    entry["url"] = entry["url"].replace("/Languages/", "/Languages/Unofficial/")
            manifest.write_text(json.dumps(provenance))
            with patch.object(prepare, "VENDOR_LANGUAGE_MANIFEST_SHA256", prepare.digest(manifest)):
                prepare.verified_vendor_languages(vendor)
                for filename in ("Greek.isl", "Romanian.isl", "Indonesian.isl", "Vietnamese.isl", "Hindi.islu"):
                    entry = next(item for item in provenance["files"] if item["file"] == filename)
                    original_url = entry["url"]
                    entry["url"] = original_url.replace("/Unofficial/", "/")
                    manifest.write_text(json.dumps(provenance))
                    with patch.object(prepare, "VENDOR_LANGUAGE_MANIFEST_SHA256", prepare.digest(manifest)):
                        with self.assertRaisesRegex(ValueError, "hash verification"):
                            prepare.verified_vendor_languages(vendor)
                    entry["url"] = original_url
            # Restore the original pin before checking file and manifest tamper.
            for entry in provenance["files"]:
                if entry["file"] in prepare.VENDOR_SOURCE_LOOKUP:
                    entry["url"] = entry["url"].replace("/Unofficial/", "/")
            manifest.write_text(json.dumps(provenance))
            changed = vendor / "Arabic.isl"
            original = changed.read_bytes()
            changed.write_bytes(original + b"modified")
            with self.assertRaisesRegex(ValueError, "hash verification"):
                prepare.verified_vendor_languages(vendor)
            changed.write_bytes(original)
            # Model a symlink without requiring Windows symlink privileges.
            with patch.object(Path, "is_symlink", lambda path: path.name == "Arabic.isl"):
                with self.assertRaisesRegex(ValueError, "hash verification"):
                    prepare.verified_vendor_languages(vendor)
            (vendor / "manifest.json").write_text("{}")
            with self.assertRaisesRegex(ValueError, "manifest"):
                prepare.verified_vendor_languages(vendor)

    def test_installer_language_include_requires_actual_files_and_complete_messages(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            compiler = root / "ISCC.exe"
            compiler.write_bytes(b"synthetic compiler; never executed")
            languages = root / "Languages"
            languages.mkdir()
            output = root / "languages.iss"
            translations = {"translations": {tag: {key: "QA supplied message" for key in prepare.INSTALLER_MESSAGES}
                                               for tag in prepare.INSTALLER_LANGUAGES}}
            for tag, (name, filename) in prepare.INSTALLER_LANGUAGES.items():
                with self.subTest(tag=tag):
                    if tag not in prepare.PRODUCT_OWNED:
                        with self.assertRaisesRegex(ValueError, "language file is missing"):
                            prepare.installer_languages(compiler, translations, [tag], output)
                        self.assertFalse(output.exists())
                    (languages / filename).write_text("synthetic vendor fixture; not a real translation")
                    receipt = prepare.installer_languages(compiler, translations, [tag], output)
                    text = output.read_text(encoding="utf-8-sig")
                    self.assertIn(f'Name: "{name}";', text)
                    if tag in prepare.PRODUCT_OWNED:
                        self.assertIn("product-languages", text)
                        self.assertEqual(receipt["languages"][0]["origin"], "product-owned")
                    else:
                        self.assertIn("compiler:Languages\\" + filename, text)
                    self.assertEqual(text.count("="), 5 + {"hi": 67, "ro": 23, "et": 66, "ms": 82, "lv": 23,
                                                            "bn": 67, "mr": 67 + 2, "ur": 23 + 2}.get(tag, 0))
                    self.assertFalse(receipt["compiled"])
                    self.assertFalse(receipt["device_accepted"])
                    selected = ROOT / "packaging/product-languages" / filename if tag in prepare.PRODUCT_OWNED else languages / filename
                    self.assertEqual(receipt["languages"][0]["sha256"], prepare.digest(selected))
                    output.unlink()
            translations["translations"]["fr"].pop("DesktopShortcut")
            with self.assertRaisesRegex(ValueError, "all five"):
                prepare.installer_languages(compiler, translations, ["fr"], output)
            translations["translations"]["fr"]["DesktopShortcut"] = "QA\n[Code]"
            with self.assertRaisesRegex(ValueError, "single-line"):
                prepare.installer_languages(compiler, translations, ["fr"], output)
            with self.assertRaisesRegex(ValueError, "Unsupported"):
                prepare.installer_languages(compiler, translations, ["zz"], output)
            with self.assertRaisesRegex(ValueError, "Duplicate"):
                prepare.installer_languages(compiler, translations, ["ar", "ar"], output)
            receipt = prepare.installer_languages(compiler, {"translations": {}}, [], output)
            self.assertEqual(receipt["languages"], [])
            self.assertNotIn("[Languages]", output.read_text(encoding="utf-8-sig"))

    def test_manifest_hashes_actual_files_and_excludes_itself(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            (root / "Zone.exe").write_bytes(b"not-a-real-exe")
            output = root / "release-manifest.json"
            first = prepare.manifest(root, output)
            second = prepare.manifest(root, output)
            self.assertEqual(first, second)
            self.assertEqual(first[0]["sha256"], prepare.digest(root / "Zone.exe"))
            self.assertEqual(first[0]["bytes"], 14)

    def test_empty_manifest_is_rejected(self):
        with tempfile.TemporaryDirectory() as temp:
            with self.assertRaises(ValueError):
                prepare.manifest(temp, Path(temp) / "manifest.json")

    def test_icon_is_deterministic_png_ico(self):
        with tempfile.TemporaryDirectory() as temp:
            first, second = Path(temp) / "a.ico", Path(temp) / "b.ico"
            prepare.icon(first)
            prepare.icon(second)
            self.assertEqual(first.read_bytes(), second.read_bytes())
            data = first.read_bytes()
            self.assertEqual(struct.unpack("<HHH", data[:6]), (0, 1, 1))
            self.assertEqual(data[22:30], b"\x89PNG\r\n\x1a\n")

    def test_romanian_missing_modern_messages_preserve_variables_and_fail_closed(self):
        messages, receipt = prepare.romanian_installer_overrides()
        self.assertEqual(len(messages), 23)
        self.assertIn("%1", messages["ErrorExtractionFailed"])
        self.assertEqual(receipt["authorship"], "Zone translation")
        with tempfile.TemporaryDirectory() as temp:
            directory = Path(temp)
            for name in ["romanian-installer-baseline.json", "romanian-installer-overrides.json"]:
                shutil.copyfile(ROOT / "packaging" / name, directory / name)
            changed = dict(messages)
            changed["ErrorExtractionFailed"] = changed["ErrorExtractionFailed"].replace("%1", "")
            (directory / "romanian-installer-overrides.json").write_text(json.dumps(changed))
            with self.assertRaisesRegex(ValueError, "invalid"):
                prepare.romanian_installer_overrides(directory)

    def test_version_and_installer_do_not_launch_or_delete_profiles(self):
        self.assertEqual(prepare.version(ROOT)["version"], "1.0.0")
        source = (ROOT / "packaging/Zone.iss").read_text(encoding="utf-8")
        actual = "\n".join(line for line in source.splitlines() if not line.lstrip().startswith(";"))
        self.assertIn("PrivilegesRequired=lowest", actual)
        self.assertNotIn("[Run]", actual)
        self.assertNotIn("[UninstallDelete]", actual)
        self.assertNotIn("{userappdata}", actual)

    def test_notices_inventory_retains_verbatim_and_flags_gaps(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            (root / "LICENSE").write_text("Original license text", encoding="utf-8")
            class FakeDist:
                metadata = {"Name": "Synthetic", "License": "MIT"}
                version = "1"
                files = [Path("LICENSE")]
                def locate_file(self, file):
                    return root / file
            destination = root / "notices"
            report = prepare.collect_notices(destination, [FakeDist()])
            self.assertEqual((destination / "Synthetic/LICENSE").read_text(), "Original license text")
            self.assertFalse(report["public_release_approved"])
            self.assertTrue(report["unresolved"])
            self.assertTrue(json.loads((destination / "inventory.json").read_text())["packages"][0]["notice_text_found"])


if __name__ == "__main__":
    unittest.main()
