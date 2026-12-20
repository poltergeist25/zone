#!/usr/bin/env python3
"""Export/check native translation keys without evaluating Swift or accessing a profile."""
from pathlib import Path
import argparse
import json
import plistlib
import re
import shutil
import subprocess

ROOT = Path(__file__).resolve().parents[1]
# These stable raw values also form persisted update/page IDs. Localize only at
# presentation with localizedLabel; never change the protocol values themselves.
DISPLAY_LABELS = ["Posture", "Progress", "Settings", "Green", "Yellow", "Red"]


def literal(source, start):
    cursor = start + 1
    segment = cursor
    pieces, arguments = [], []
    while cursor < len(source):
        if source[cursor] == "\\":
            if source[cursor + 1:cursor + 2] == "(":
                pieces.append(source[segment:cursor])
                cursor += 2
                depth = 1
                while depth:
                    if source[cursor] == '"':
                        cursor = literal(source, cursor)[0]
                    elif source[cursor] == "(":
                        depth += 1
                        cursor += 1
                    elif source[cursor] == ")":
                        depth -= 1
                        cursor += 1
                    else:
                        cursor += 1
                pieces.append("{" + str(len(arguments)) + "}")
                arguments.append(True)
                segment = cursor
            else:
                cursor += 2
        elif source[cursor] == '"':
            pieces.append(source[segment:cursor])
            return cursor + 1, json.loads('"' + "".join(pieces) + '"')
        else:
            cursor += 1
    raise ValueError("Unterminated Swift string")


def entries():
    found = {key: ["Persisted display enum; translate label only"] for key in DISPLAY_LABELS}
    for source in sorted((ROOT / "Sources").glob("*.swift")):
        text = source.read_text()
        for match in re.finditer(r'\b(?:L|LF|LM)\(\s*(")', text):
            key = literal(text, match.start(1))[1]
            found.setdefault(key, []).append(source.name + ":" + str(text.count("\n", 0, match.start()) + 1))
    return found


# Engineering support for these tags exists; a tag ships only after it is added
# to the reviewed Resources/Localizations.json registry with complete resources.
SUPPORTED = ["en", "es", "fr", "de", "pt-BR", "ja", "ko", "zh-Hans", "ar", "he", "it", "zh-Hant", "pl", "id", "tr", "ru", "nl", "vi", "hi", "sv", "uk", "cs", "th", "ro", "fi", "da", "nb", "hu", "el", "pt-PT", "bg", "sk", "hr", "lt", "sr-Latn", "sr-Cyrl", "sl", "et", "ms", "lv", "fil", "bn", "ur", "ta", "te", "fa", "mr", "gu", "kn", "ml", "pa-Guru"]
# CLDR cardinal categories each locale's resources must provide / may provide.
# "zero" is always allowed: Foundation applies an explicit zero entry to 0.
PLURALS_REQUIRED = {"en": {"one", "other"}, "de": {"one", "other"}, "es": {"one", "other"}, "fr": {"one", "other"},
                    "pt-BR": {"one", "other"}, "ja": {"other"}, "ko": {"other"}, "zh-Hans": {"other"},
                    "ar": {"zero", "one", "two", "few", "many", "other"}, "he": {"one", "two", "other"}}
PLURALS_ALLOWED = {"en": {"one", "other"}, "de": {"one", "other"}, "es": {"one", "many", "other"},
                   "fr": {"one", "many", "other"}, "pt-BR": {"one", "many", "other"}, "ja": {"other"}, "ko": {"other"},
                   "zh-Hans": {"other"}, "ar": {"zero", "one", "two", "few", "many", "other"}, "he": {"one", "two", "many", "other"}}
for _tag, _categories in {
    "it": {"one", "many", "other"}, "zh-Hant": {"other"},
    "pl": {"one", "few", "many", "other"}, "id": {"other"},
    "tr": {"one", "other"}, "ru": {"one", "few", "many", "other"},
    "nl": {"one", "other"}, "vi": {"other"}, "hi": {"one", "other"}, "sv": {"one", "other"},
    "uk": {"one", "few", "many", "other"}, "cs": {"one", "few", "many", "other"},
    "th": {"other"}, "ro": {"one", "few", "other"},
    "fi": {"one", "other"}, "da": {"one", "other"}, "nb": {"one", "other"},
    "hu": {"one", "other"}, "el": {"one", "other"}, "pt-PT": {"one", "many", "other"},
    "bg": {"one", "other"}, "sk": {"one", "few", "many", "other"},
    "hr": {"one", "few", "other"}, "sr-Latn": {"one", "few", "other"},
    "sr-Cyrl": {"one", "few", "other"}, "lt": {"one", "few", "many", "other"},
    "sl": {"one", "two", "few", "other"}, "et": {"one", "other"},
    "ms": {"other"}, "lv": {"zero", "one", "other"}, "fil": {"one", "other"},
    **{tag: {"one", "other"} for tag in ("bn", "ur", "ta", "te", "fa", "mr", "gu", "kn", "ml", "pa-Guru")},
}.items():
    PLURALS_REQUIRED[_tag] = _categories
    PLURALS_ALLOWED[_tag] = _categories
RESOURCE_FILES = {"Localizable.strings", "InfoPlist.strings", "Localizable.stringsdict"}
TOKEN = re.compile(r"\{\d+\}")
PRINTF = re.compile(r"%(?:\d+\$)?[-+ #0]*\d*(?:\.\d+)?(?:hh|h|ll|l|q|z|t|j)?[a-zA-Z@]")


class CatalogError(Exception):
    pass


def require(condition, message):
    if not condition:
        raise CatalogError(message)


def plist(path):
    require(path.is_file(), "missing " + str(path.parent.name) + "/" + path.name)
    try:
        return json.loads(subprocess.check_output(["/usr/bin/plutil", "-convert", "json", "-o", "-", str(path)], stderr=subprocess.DEVNULL))
    except subprocess.CalledProcessError:
        raise CatalogError("malformed " + path.parent.name + "/" + path.name)


def signature(text):
    """Movable {n} tokens and printf conversions. Stray braces/percent signs are malformed."""
    stripped = text.replace("%%", "")
    conversions = PRINTF.findall(stripped)
    tokens = TOKEN.findall(text)
    bare = TOKEN.sub("", text)
    return (sorted(tokens), sorted(conversions), bare.count("{"), bare.count("}"), stripped.count("%") - len(conversions))


def check_plurals(language, path, catalog, english_keys):
    rules = plist(path)
    require(isinstance(rules, dict) and set(rules) == set(english_keys), language + ": plural keys differ from English")
    for key, entry in rules.items():
        require(key in catalog, language + ": plural rule for uncataloged key " + key)
        require(isinstance(entry, dict) and isinstance(entry.get("NSStringLocalizedFormatKey"), str), language + ": malformed plural " + key)
        variables = [name for name in entry if name != "NSStringLocalizedFormatKey"]
        require(len(variables) == 1 and entry["NSStringLocalizedFormatKey"] == "%#@" + variables[0] + "@", language + ": plural format key " + key)
        rule = entry[variables[0]]
        require(isinstance(rule, dict) and rule.get("NSStringFormatSpecTypeKey") == "NSStringPluralRuleType", language + ": plural rule type " + key)
        key_signature = signature(key)
        require(not key_signature[0] and len(key_signature[1]) == 1 and key_signature[1][0][-1] == str(rule.get("NSStringFormatValueTypeKey")), language + ": plural value type " + key)
        variants = {name: value for name, value in rule.items() if name not in ("NSStringFormatSpecTypeKey", "NSStringFormatValueTypeKey")}
        allowed = PLURALS_ALLOWED[language] | {"zero"}
        require(PLURALS_REQUIRED[language] <= set(variants) <= allowed,
                language + ": plural categories " + str(sorted(variants)) + " for " + key + "; required " + str(sorted(PLURALS_REQUIRED[language])))
        for name, value in variants.items():
            require(isinstance(value, str) and value.strip() and signature(value) == key_signature, language + ": plural placeholder mismatch " + key + " [" + name + "]")
            if language == "en":
                require(value == catalog[key], "en: plural copy must equal the English catalog value for " + key)


def check(root):
    expected = entries_for(root)
    resources = root / "Resources"
    catalog = plist(resources / "en.lproj/Localizable.strings")
    require(set(catalog) == set(expected), str({"missing": sorted(set(expected) - set(catalog)), "obsolete": sorted(set(catalog) - set(expected))}))
    require(all(key == value for key, value in catalog.items()), "English catalog must preserve exact source copy")
    try:
        approved = json.loads((resources / "Localizations.json").read_text())
    except ValueError:
        raise CatalogError("malformed Localizations.json")
    require(isinstance(approved, list) and approved and approved[0] == "en" and len(set(approved)) == len(approved), "Localizations.json must list unique tags starting with en")
    require(all(isinstance(value, str) and re.fullmatch(r"[a-z]{2,3}(?:-[A-Za-z0-9]{2,8})*", value) for value in approved), "Invalid locale identifier")
    unsupported = [value for value in approved if value not in SUPPORTED]
    require(not unsupported, "Unsupported locale (not in engineering target list): " + ", ".join(map(str, unsupported)))
    shipped = {path.stem for path in resources.glob("*.lproj")}
    require(shipped == set(approved), "Keep unreviewed draft locale directories outside Resources until approved: " + ", ".join(sorted(shipped ^ set(approved))))
    info_plist = plistlib.loads((root / "Info.plist").read_bytes())
    require(info_plist.get("CFBundleDevelopmentRegion") == "en", "Info.plist development region must be en")
    english_info = plist(resources / "en.lproj/InfoPlist.strings")
    require(english_info.get("NSCameraUsageDescription") == info_plist.get("NSCameraUsageDescription"), "en: camera prompt must match Info.plist exactly")
    english_plurals = resources / "en.lproj/Localizable.stringsdict"
    english_plural_keys = plist(english_plurals).keys() if english_plurals.exists() else []
    for language in approved:
        directory = resources / (language + ".lproj")
        extra = {path.name for path in directory.iterdir()} - RESOURCE_FILES
        require(not extra, language + ": unexpected resources " + ", ".join(sorted(extra)))
        translated = plist(directory / "Localizable.strings")
        require(isinstance(translated, dict) and set(translated) == set(expected), language + ": missing or obsolete messages")
        for key, value in translated.items():
            require(isinstance(value, str) and value.strip(), language + ": empty message " + key)
            require(signature(key) == signature(value), language + ": placeholder mismatch in " + json.dumps(key))
        info = plist(directory / "InfoPlist.strings")
        require(set(info) == set(english_info), language + ": InfoPlist keys differ from English")
        require(isinstance(info.get("NSCameraUsageDescription"), str) and info["NSCameraUsageDescription"].strip(), language + ": missing camera prompt")
        require(signature(info["NSCameraUsageDescription"]) == signature(english_info["NSCameraUsageDescription"]), language + ": camera prompt placeholder mismatch")
        if english_plural_keys:
            check_plurals(language, directory / "Localizable.stringsdict", catalog, english_plural_keys)
        else:
            require(not (directory / "Localizable.stringsdict").exists(), language + ": plural resources without English rules")
    return catalog, approved


def stage(root, approved, destination):
    destination = destination.resolve()
    require(destination.name == "Resources" and destination.parent.name == "Contents" and destination.parent.parent.suffix == ".app", "Stage only into an explicit generated .app/Contents/Resources")
    # Validate bundle metadata before changing any generated resources.
    info_path = destination.parent / "Info.plist"
    info = plistlib.loads(info_path.read_bytes())
    info["CFBundleDevelopmentRegion"] = "en"
    info["CFBundleLocalizations"] = approved
    destination.mkdir(parents=True, exist_ok=True)
    for old in destination.glob("*.lproj"):
        require(old.is_dir() and not old.is_symlink(), "unexpected staged " + old.name)
        shutil.rmtree(old)
    for language in approved:
        shutil.copytree(root / "Resources" / (language + ".lproj"), destination / (language + ".lproj"))
    shutil.copy2(root / "Resources/Localizations.json", destination / "Localizations.json")
    info_path.write_bytes(plistlib.dumps(info, sort_keys=False))
    # Regression guard: every source resource (including plural rules) staged byte-for-byte.
    for language in approved:
        for source in (root / "Resources" / (language + ".lproj")).iterdir():
            require((destination / (language + ".lproj") / source.name).read_bytes() == source.read_bytes(), "staged mismatch " + language + "/" + source.name)
    require({path.stem for path in destination.glob("*.lproj")} == set(approved), "staged locales differ from registry")


def entries_for(root):
    global ROOT
    previous, ROOT = ROOT, root
    try:
        return entries()
    finally:
        ROOT = previous


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--emit", action="store_true", help="Print a complete English .strings catalog; does not write files")
    parser.add_argument("--stage", type=Path, help="Copy only validated approved locales to a generated app Resources directory")
    parser.add_argument("--root", type=Path, default=ROOT, help="Source root (synthetic test trees only)")
    args = parser.parse_args()
    root = args.root.resolve()
    if args.emit:
        print("/* English source keys. Preserve {0}, {1}, ... and printf specifiers exactly.")
        print("   Move placeholders as grammar requires; never translate device/brand names. */")
        for key, references in sorted(entries_for(root).items()):
            print("/* " + ", ".join(references) + " */")
            value = json.dumps(key, ensure_ascii=False)
            print(value + " = " + value + ";")
        return
    try:
        catalog, approved = check(root)
        if args.stage:
            stage(root, approved, args.stage)
    except CatalogError as error:
        raise SystemExit("localization check failed: " + str(error))
    plurals = root / "Resources/en.lproj/Localizable.stringsdict"
    print(json.dumps({"status": "passed", "messages": len(catalog), "plural_rules": len(plist(plurals)) if plurals.exists() else 0,
                      "approved_languages": approved, "source_files": len(list((root / "Sources").glob("*.swift")))}))


if __name__ == "__main__":
    main()
