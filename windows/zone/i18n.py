"""Cached, offline display strings. Importing this module never opens a camera.

English source phrases are stable catalog keys. Internal state/storage tokens
remain English and are translated only at the display boundary.
"""
from functools import lru_cache
from decimal import Decimal, InvalidOperation
import json
import locale
from pathlib import Path
import re
from string import Formatter

ROOT = Path(__file__).with_name("locales")
_startup_catalog = None

# Picker availability is independent of catalog release approval. Tags here are
# persisted verbatim; registry, metadata and filenames use canonical BCP47 tags.
LANGUAGE_CHOICES = (("en", "English"), ("es", "Español"), ("fr", "Français"),
                    ("de", "Deutsch"), ("pt-BR", "Português (Brasil)"),
                    ("ja", "日本語"), ("ko", "한국어"), ("zh-Hans", "简体中文"),
                    ("ar", "العربية"), ("he", "עברית"),
                    ("it", "Italiano"), ("zh-Hant", "繁體中文"), ("pl", "Polski"),
                    ("id", "Bahasa Indonesia"), ("tr", "Türkçe"), ("ru", "Русский"),
                    ("nl", "Nederlands"), ("vi", "Tiếng Việt"), ("hi", "हिन्दी"), ("sv", "Svenska"),
                    ("uk", "Українська"), ("cs", "Čeština"), ("th", "ไทย"),
                    ("ro", "Română"), ("fi", "Suomi"), ("da", "Dansk"),
                    ("nb", "Norsk bokmål"), ("hu", "Magyar"), ("el", "Ελληνικά"),
                    ("pt-PT", "Português (Portugal)"),
                    ("bg", "Български"), ("sk", "Slovenčina"), ("hr", "Hrvatski"),
                    ("lt", "Lietuvių"), ("sr-Latn", "Srpski (latinica)"),
                    ("sr-Cyrl", "Српски (ћирилица)"), ("sl", "Slovenščina"),
                    ("et", "Eesti"), ("ms", "Bahasa Melayu"),
                    ("lv", "Latviešu"), ("fil", "Filipino"),
                    ("bn", "বাংলা"), ("ur", "اردو"), ("ta", "தமிழ்"),
                    ("te", "తెలుగు"), ("fa", "فارسی"), ("mr", "मराठी"),
                    ("gu", "ગુજરાતી"), ("kn", "ಕನ್ನಡ"), ("ml", "മലയാളം"),
                    ("pa-Guru", "ਪੰਜਾਬੀ"))
CANONICAL_TAGS = {tag.lower(): tag for tag, _ in LANGUAGE_CHOICES}
RTL_LANGUAGES = ("ar", "he", "ur", "fa")
# Each catalog is written in one script. An explicit different script (for
# example Shahmukhi pa-Arab or ur-Latn) must not borrow it. Urdu Nastaliq
# (Aran, as maximized by Apple platforms) is the same written Arabic script.
CATALOG_SCRIPTS = {"bn": ("beng",), "ur": ("arab", "aran"), "ta": ("taml",), "te": ("telu",),
                   "fa": ("arab",), "mr": ("deva",), "gu": ("gujr",), "kn": ("knda",),
                   "ml": ("mlym",), "pa": ("guru",)}


def language_preference(value):
    """Allow exact persisted picker IDs only; never interpret a path or object."""
    return value if isinstance(value, str) and value in {"system", *(tag for tag, _ in LANGUAGE_CHOICES)} else "system"


def read_json(path):
    def unique_object(pairs):
        result = {}
        for key, value in pairs:
            if key in result:
                raise ValueError("Duplicate catalog/registry key: " + key)
            result[key] = value
        return result
    return json.loads(Path(path).read_text(encoding="utf-8"), object_pairs_hook=unique_object)


def normalize_language(value):
    if not isinstance(value, str):
        return ""
    tag = value.split(".")[0].replace("_", "-").lower()
    return tag if re.fullmatch(r"[a-z]{2,3}(?:-[a-z0-9]{1,8})*", tag) else ""


def resolve_language(preferred, approved=("en",)):
    """Match only released catalogs, never an arbitrary filename or draft."""
    approved = {value.lower(): value for value in approved
                if isinstance(value, str) and value in CANONICAL_TAGS.values()}
    for value in preferred:
        tag = normalize_language(value)
        parts = tag.split("-")
        # Extensions/private-use values are not language/script/region subtags.
        # In particular, u-... values must never override an explicit script.
        end = next((index for index, part in enumerate(parts[1:], 1) if len(part) == 1), len(parts))
        parts = parts[:end]
        tag = "-".join(parts)
        if parts[0] in ("sr", "sh"):
            scripts = [part for part in parts[1:] if len(part) == 4]
            if len(scripts) > 1 or (scripts and scripts[0] not in ("latn", "cyrl")):
                continue
            tag = "sr-" + (scripts[0] if scripts else "latn" if parts[0] == "sh" else "cyrl")
        elif parts[0] == "zh":
            # An explicit script takes precedence over the region. Never reduce
            # a missing Traditional catalog to the default Simplified alias.
            scripts = [part for part in parts[1:] if len(part) == 4]
            if len(scripts) > 1 or (scripts and scripts[0] not in ("hans", "hant")):
                continue
            if scripts:
                tag = "zh-" + scripts[0]
            elif any(part in ("tw", "hk", "mo") for part in parts[1:]):
                tag = "zh-hant"
            elif tag == "zh" or any(part in ("cn", "sg") for part in parts[1:]):
                tag = "zh-hans"
            else:
                continue
        elif parts[0] in CATALOG_SCRIPTS:
            scripts = [part for part in parts[1:] if len(part) == 4]
            if len(scripts) > 1 or (scripts and scripts[0] not in CATALOG_SCRIPTS[parts[0]]):
                continue
            if parts[0] == "pa":
                # Punjabi in Pakistan is written in Shahmukhi (likely pa-Arab-PK);
                # only Gurmukhi ships, so an unscripted PK region is unsupported.
                if not scripts and "pk" in parts[1:]:
                    continue
                tag = "pa-guru"
            else:
                tag = parts[0]
        elif tag == "pt":
            tag = "pt-br"
        elif parts[0] in ("nb", "no"):
            tag = "nb"
        elif parts[0] == "tl":
            tag = "fil" + tag[2:]
        elif parts[0] == "iw":
            tag = "he" + tag[2:]
        elif parts[0] == "in":
            tag = "id" + tag[2:]
        while tag:
            if tag in approved:
                return approved[tag]
            tag = tag.rpartition("-")[0]
    return "en"


# Cardinal rules for ordinary (non-compact) counts. Decimal preserves visible
# fraction digits: English 1.0 is other, Spanish/Arabic 1.0 is one. No Qt needed.
PLURAL_RULES = {
    "en": ("one-other", {"one", "other"}),
    "de": ("one-other", {"one", "other"}),
    "es": ("one-other", {"one", "other"}),
    "fr": ("french", {"one", "many", "other"}),
    "pt-BR": ("portuguese", {"one", "many", "other"}),
    "ja": ("other", {"other"}), "ko": ("other", {"other"}),
    "zh-Hans": ("other", {"other"}),
    "ar": ("arabic", {"zero", "one", "two", "few", "many", "other"}),
    "he": ("hebrew", {"one", "two", "other"}),
    "it": ("italian", {"one", "many", "other"}),
    "zh-Hant": ("other", {"other"}),
    "pl": ("polish", {"one", "few", "many", "other"}),
    "id": ("other", {"other"}), "vi": ("other", {"other"}),
    "tr": ("one-number", {"one", "other"}),
    "ru": ("russian", {"one", "few", "many", "other"}),
    "nl": ("one-other", {"one", "other"}),
    "hi": ("hindi", {"one", "other"}), "sv": ("one-other", {"one", "other"}),
    "uk": ("russian", {"one", "few", "many", "other"}),
    "cs": ("czech", {"one", "few", "many", "other"}),
    "th": ("other", {"other"}),
    "ro": ("romanian", {"one", "few", "other"}),
    "fi": ("one-other", {"one", "other"}),
    "da": ("danish", {"one", "other"}),
    "nb": ("one-number", {"one", "other"}),
    "hu": ("one-number", {"one", "other"}),
    "el": ("one-number", {"one", "other"}),
    "pt-PT": ("portuguese-european", {"one", "many", "other"}),
    "bg": ("one-number", {"one", "other"}),
    "sk": ("czech", {"one", "few", "many", "other"}),
    "hr": ("serbo-croatian", {"one", "few", "other"}),
    "sr-Latn": ("serbo-croatian", {"one", "few", "other"}),
    "sr-Cyrl": ("serbo-croatian", {"one", "few", "other"}),
    "lt": ("lithuanian", {"one", "few", "many", "other"}),
    "sl": ("slovenian", {"one", "two", "few", "other"}),
    "et": ("one-other", {"one", "other"}),
    "ms": ("other", {"other"}),
    "lv": ("latvian", {"zero", "one", "other"}),
    "fil": ("filipino", {"one", "other"}),
    "bn": ("hindi", {"one", "other"}), "ur": ("one-other", {"one", "other"}),
    "ta": ("one-number", {"one", "other"}), "te": ("one-number", {"one", "other"}),
    "fa": ("hindi", {"one", "other"}), "mr": ("one-number", {"one", "other"}),
    "gu": ("hindi", {"one", "other"}), "kn": ("hindi", {"one", "other"}),
    "ml": ("one-number", {"one", "other"}), "pa-Guru": ("punjabi", {"one", "other"}),
}


def approved_languages(registry):
    approved = registry.get("approved") if isinstance(registry, dict) else None
    if (not isinstance(approved, list) or "en" not in approved
            or not all(isinstance(tag, str) and tag in PLURAL_RULES for tag in approved)
            or len(set(approved)) != len(approved)):
        raise ValueError("Released languages need supported canonical tags, one English default and no duplicates")
    return approved


def plural_category(language, count):
    try:
        n = Decimal(str(count)).copy_abs()
        if not n.is_finite():
            return "other"
        i, v = int(n), max(0, -n.as_tuple().exponent)
    except (InvalidOperation, ValueError, TypeError):
        return "other"
    # Negotiate aliases into canonical rule IDs, never lowercase resource names.
    language = resolve_language([language], CANONICAL_TAGS.values())
    # f includes trailing zeros (2.10 -> 10), unlike t used by Danish.
    fraction_digits = n.as_tuple().digits[-v:] if v else ()
    f = 0
    for digit in fraction_digits:
        f = f * 10 + digit
    rule = PLURAL_RULES[language][0]
    if rule == "arabic":
        if n == 0:
            return "zero"
        if n == 1:
            return "one"
        if n == 2:
            return "two"
        if n == i and 3 <= i % 100 <= 10:
            return "few"
        if n == i and 11 <= i % 100 <= 99:
            return "many"
    elif rule == "hebrew":
        if (i == 1 and v == 0) or (i == 0 and v != 0):
            return "one"
        if i == 2 and v == 0:
            return "two"
    elif rule in ("french", "portuguese"):
        if i in (0, 1):
            return "one"
        if v == 0 and i != 0 and i % 1_000_000 == 0:
            return "many"
    elif rule in ("italian", "portuguese-european"):
        if i == 1 and v == 0:
            return "one"
        if v == 0 and i != 0 and i % 1_000_000 == 0:
            return "many"
    elif rule in ("polish", "russian") and v == 0:
        if (i == 1 if rule == "polish" else i % 10 == 1 and i % 100 != 11):
            return "one"
        if 2 <= i % 10 <= 4 and not 12 <= i % 100 <= 14:
            return "few"
        return "many"
    elif rule == "czech":
        if v != 0:
            return "many"
        if i == 1:
            return "one"
        if 2 <= i <= 4:
            return "few"
    elif rule == "serbo-croatian":
        if (v == 0 and i % 10 == 1 and i % 100 != 11) or (f % 10 == 1 and f % 100 != 11):
            return "one"
        if (v == 0 and 2 <= i % 10 <= 4 and not 12 <= i % 100 <= 14) or (2 <= f % 10 <= 4 and not 12 <= f % 100 <= 14):
            return "few"
    elif rule == "lithuanian":
        # CLDR '=' ranges contain integers only; 2.1 is many, not few.
        if n == i and i % 10 == 1 and not 11 <= i % 100 <= 19:
            return "one"
        if n == i and 2 <= i % 10 <= 9 and not 11 <= i % 100 <= 19:
            return "few"
        if f != 0:
            return "many"
    elif rule == "slovenian":
        if v != 0 or 3 <= i % 100 <= 4:
            return "few"
        if i % 100 == 1:
            return "one"
        if i % 100 == 2:
            return "two"
    elif rule == "latvian":
        if (n == i and (i % 10 == 0 or 11 <= i % 100 <= 19)) or (v == 2 and 11 <= f % 100 <= 19):
            return "zero"
        if (n == i and i % 10 == 1 and i % 100 != 11) or (v == 2 and f % 10 == 1 and f % 100 != 11) or (v != 2 and f % 10 == 1):
            return "one"
    elif rule == "filipino":
        if (v == 0 and (i in (1, 2, 3) or i % 10 not in (4, 6, 9))) or (v != 0 and f % 10 not in (4, 6, 9)):
            return "one"
    elif rule == "romanian":
        if i == 1 and v == 0:
            return "one"
        if v != 0 or n == 0 or (n != 1 and 1 <= n % 100 <= 19):
            return "few"
    elif rule == "danish":
        # CLDR t != 0 exactly when the fractional part is nonzero, even
        # with trailing zeroes. Compare directly to avoid context rounding.
        if n == 1 or (n != i and i in (0, 1)):
            return "one"
    elif rule == "hindi" and (i == 0 or n == 1):
        return "one"
    elif rule == "punjabi" and n in (0, 1):
        # CLDR n = 0..1: integer-valued 0/1 (including 1.0), never 0.5.
        return "one"
    elif rule == "one-number" and n == 1:
        return "one"
    elif rule == "one-other" and (n == 1 if language == "es" else i == 1 and v == 0):
        return "one"
    return "other"


@lru_cache(maxsize=1024)
def placeholders(text):
    fields = set()
    for _, field, spec, conversion in Formatter().parse(text):
        if field is not None:
            if not field.isidentifier() or conversion or spec:
                raise ValueError("Catalog placeholders must be plain named fields")
            fields.add(field)
    return fields


def validate_catalog(catalog, english=None, *, complete=False, language=None):
    if not isinstance(catalog, dict) or not isinstance(catalog.get("messages"), dict) or not catalog["messages"]:
        raise ValueError("Invalid translation catalog")
    if language is not None and catalog.get("language") != language:
        raise ValueError("Catalog language metadata does not match its filename")
    if complete and english is not None and set(catalog["messages"]) != set(english["messages"]):
        raise ValueError("Released catalogs must include every English key exactly once")
    language = language or catalog.get("language", "en")
    rules = PLURAL_RULES.get(language)
    label = catalog.get("plural_rule")
    if label == "english" and language in ("en", "es", "de"):
        label = "one-other"
    if rules is None or label != rules[0]:
        raise ValueError("Catalog needs an implemented and tested plural-rule family")
    if catalog.get("direction") != ("rtl" if language in RTL_LANGUAGES else "ltr"):
        raise ValueError("Catalog direction must match its language")
    for key, entry in catalog["messages"].items():
        if not isinstance(key, str) or not isinstance(entry, dict) or not isinstance(entry.get("context"), str) or not entry["context"].strip():
            raise ValueError("Every message needs translator context")
        if ("text" in entry) == ("forms" in entry):
            raise ValueError("Messages need exactly one of text or forms")
        values = entry.get("forms", {"other": entry.get("text")})
        if not isinstance(values, dict) or not values or "other" not in values:
            raise ValueError("Messages need text or plural forms including other")
        for text in values.values():
            if not isinstance(text, str) or placeholders(text) != placeholders(key):
                raise ValueError("Translation changes named placeholders: " + key)
        if english is not None and key not in english["messages"]:
            raise ValueError("Unknown translation key: " + key)
        if english is not None and ("forms" in entry) != ("forms" in english["messages"][key]):
            raise ValueError("Translation changes count-message structure")
        if "forms" in entry:
            if set(values) != rules[1]:
                raise ValueError("Released plural entries need every supported category")
    return catalog


class Catalog:
    def __init__(self, language="en", root=ROOT):
        self.root = Path(root)
        english_valid = True
        try:
            self.english = validate_catalog(read_json(self.root/"en.json"), complete=True, language="en")
        except (OSError, ValueError, TypeError):
            # Source phrases remain readable English even if a damaged install
            # loses its catalog. Packaging checks still reject missing resources.
            self.english = {"messages": {}}
            english_valid = False
        try:
            registry = read_json(self.root/"languages.json")
            approved = approved_languages(registry)
        except (OSError, ValueError, TypeError, KeyError):
            approved = ["en"]
        self.language = resolve_language([language], approved) if english_valid else "en"
        self.messages = self.english["messages"]
        if self.language != "en":
            try:
                translated = validate_catalog(read_json(self.root/(self.language+".json")), self.english, complete=True, language=self.language)
                self.messages = {**self.messages, **translated["messages"]}
            except (OSError, ValueError, TypeError):
                self.language = "en"
        self.direction = "rtl" if self.language in RTL_LANGUAGES else "ltr"

    def text(self, key, *, count=None, **values):
        entry = self.messages.get(key, {"text": key})
        if "forms" in entry:
            form = plural_category(self.language, count)
            text = entry["forms"].get(form, entry["forms"]["other"])
        else:
            text = entry["text"]
        if count is not None:
            values.setdefault("count", count)
        required = placeholders(text)
        if not required <= values.keys():
            raise ValueError("Missing translation arguments: " + ", ".join(sorted(required-values.keys())))
        return text.format(**values)


def _system_language():
    # No process-global locale mutation. On Windows, LC_CTYPE may otherwise be
    # the executable's C locale rather than the user's selected language.
    import sys
    if sys.platform == "win32":
        try:
            import ctypes
            buffer = ctypes.create_unicode_buffer(85)
            if ctypes.windll.kernel32.GetUserDefaultLocaleName(buffer, len(buffer)):
                return buffer.value
        except (OSError, AttributeError):
            pass
    try:
        return locale.getlocale()[0] or "en"
    except (ValueError, TypeError):
        return "en"


@lru_cache(maxsize=1)
def _system_catalog():
    return Catalog(_system_language())


def current_catalog():
    # Read the published reference on every lookup. Caching this accessor could
    # let a sensor-thread miss repopulate an old catalog during a UI swap.
    return _startup_catalog if _startup_catalog is not None else _system_catalog()


# Preserve the existing test/bootstrap cache-reset contract for lazy startup.
current_catalog.cache_clear = _system_catalog.cache_clear


def configure_language(preference="system", *, system_language=None, root=ROOT):
    """Atomically replace the cached display catalog, at startup or on demand.

    Catalog construction/validation completes before publication. Lookups in the
    sensor thread therefore see one complete old or new catalog, never a partial
    resource set. Only an explicit language change does filesystem work.
    """
    preference = language_preference(preference)
    requested = (system_language if system_language is not None else _system_language()) if preference == "system" else preference
    catalog = Catalog(requested, root)
    # Keep the public lookup cached, including its zero-argument call contract.
    global _startup_catalog
    _startup_catalog = catalog
    current_catalog.cache_clear()
    return catalog


def bind_text(obj, key, setter="setText"):
    """Attach a static display key to an existing native object, not its state.

    Explicit keys avoid reverse-translating text or touching device names and
    editable values. This helper is Qt-independent until a tree is refreshed.
    """
    bindings = getattr(obj, "_zone_text_bindings", None)
    if bindings is None:
        bindings = obj._zone_text_bindings = {}
    bindings[setter] = key
    getattr(obj, setter)(t(key))
    return obj


def retranslate_tree(root):
    """Redraw bound strings in place; retain widgets, signals and user values."""
    from PySide6.QtCore import QObject
    for obj in (root, *root.findChildren(QObject)):
        for setter, key in getattr(obj, "_zone_text_bindings", {}).items():
            getattr(obj, setter)(t(key))


def configure_from_settings(path):
    """Read only the preference; unreadable settings stay for Store to preserve."""
    try:
        data = json.loads(Path(path).read_text(encoding="utf-8"))
        preference = data.get("language", "system") if isinstance(data, dict) else "system"
    except (OSError, ValueError, TypeError):
        preference = "system"
    return configure_language(preference)


def t(key, *, count=None, **values):
    return current_catalog().text(key, count=count, **values)


def number(value, decimals=0):
    language = current_catalog().language
    if language == "en":
        return f"{value:.{decimals}f}"
    from PySide6.QtCore import QLocale
    return QLocale(language).toString(float(value), "f", decimals)


def date_text(value, pattern):
    from PySide6.QtCore import QDate, QLocale
    return QLocale(current_catalog().language).toString(QDate(value.year, value.month, value.day), t(pattern))


def check_released_catalogs(root=ROOT):
    """Strict release gate; runtime fallback deliberately remains forgiving."""
    root = Path(root)
    english = validate_catalog(read_json(root/"en.json"), complete=True, language="en")
    registry = read_json(root/"languages.json")
    approved = approved_languages(registry)
    for language in approved:
        if not isinstance(language, str) or language not in CANONICAL_TAGS.values():
            raise ValueError("Use canonical BCP47 catalog filenames")
        if language != "en":
            validate_catalog(read_json(root/(language+".json")), english, complete=True, language=language)
    return len(approved), len(english["messages"])


if __name__ == "__main__":
    import argparse
    parser = argparse.ArgumentParser(description="Validate released Zone translations without camera or Qt.")
    parser.add_argument("--check", action="store_true", required=True)
    parser.parse_args()
    languages, messages = check_released_catalogs()
    print(f"Validated {languages} released language(s), {messages} messages each.")
