"""Product-owned installer translations, distinct from immutable upstream files."""
import hashlib
import json
from pathlib import Path
import re


BASELINES = {
    "et": ("estonian", "e542ce5682f581800172e304b71a8ced0b15754ce3d8b662146e218c7eb1ade4"),
    "ms": ("malay", "5b1a1467b09b4cb7e84793b452932f1edd310835f46bbb866970d0606a689149"),
    "lv": ("latvian", "60d836919c19f902cb475efd5d0d5619e3bf1188131cf3245af92fc6e75562b3"),
    "fil": ("filipino", "9a631c21e69322a48b4d4e5496df4d94fae6f06d085da63e02a70d65a0b2a466"),
    "bn": ("bengali", "4cdc747f7dd2045010cc141e93c016b10561ff280ddbe4a10c5f220314f2b80e"),
    "mr": ("marathi", "85b7f10dc18594d748bdd1e5f642d1bdb5b0aed0c52d5cf8b2aa0f8d0ea133fe"),
    "ur": ("urdu", "b945a356c9cf200cf9abe86e9a392c5573e457f874c296e876a299bf60cd1f87"),
    "te": ("telugu", "4df1778e12968c05fa91a6b53a391b6b2a00c44e9b8f524dfc7cc885b8935041"),
    "gu": ("gujarati", "5cbebc892b0edfebdd837b278807182636daec99d5cd29029f2a5fda2f65631a"),
    "kn": ("kannada", "1ba1c6af33caf8de51d15d4045498fb990bb06535c3699d9b173497b4c148cc2"),
    "ml": ("malayalam", "c2255df4d818f89af4cc8c6158cda815f3a22f42b8fe4e1f6bc23485a6e91710"),
    "pa-Guru": ("punjabi", "701876c31b27860ebfe4d6eb997516b5cff7ab62ebe8776f6cee8104c4b1bb0c"),
}
# Complete product-owned resources for languages with no pinned upstream file:
# tag: (resource filename, English name, LanguageName, LanguageID, LanguageCodePage).
PRODUCT_LANGUAGES = {
    "fil": ("Filipino.isl", "Filipino", "Filipino", "$0464", 1252),
    "te": ("Telugu.isl", "Telugu", "తెలుగు", "$044A", 0),
    "gu": ("Gujarati.isl", "Gujarati", "ગુજરાતી", "$0447", 0),
    "kn": ("Kannada.isl", "Kannada", "ಕನ್ನಡ", "$044B", 0),
    "ml": ("Malayalam.isl", "Malayalam", "മലയാളം", "$044C", 0),
    "pa-Guru": ("Punjabi.isl", "Punjabi (Gurmukhi)", "ਪੰਜਾਬੀ", "$0446", 0),
}
# Script-level [LangOptions] corrections for unchanged upstream headers. The
# pinned Marathi.islu names itself Hindi ($0439); Urdu.isl uses the English
# name and omits right-to-left layout. Upstream bytes are never edited.
LANG_OPTIONS = {
    "mr": {"LanguageName": "मराठी", "LanguageID": "$044E"},
    "ur": {"LanguageName": "اردو", "RightToLeft": "yes"},
}


def sha256(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def inno_tokens(value):
    return sorted(re.findall(r"%(?:[1-9][0-9]*|n)|\[[^\]\r\n]+\]", value))


def messages(tag, directory=None):
    """Validate every translated message and the frozen English baseline."""
    directory = Path(directory) if directory is not None else Path(__file__).resolve().parent
    name, expected = BASELINES[tag]
    baseline = directory / (name + "-installer-baseline.json")
    translated = directory / (name + "-installer-overrides.json")
    for path in (baseline, translated):
        if path.is_symlink() or not path.is_file():
            raise ValueError("Missing product-owned installer resource: " + str(path))
    if sha256(baseline) != expected:
        raise ValueError("Changed installer source baseline: " + tag)
    source = json.loads(baseline.read_text(encoding="utf-8"))["messages"]
    values = json.loads(translated.read_text(encoding="utf-8"))
    if not isinstance(values, dict) or set(values) != set(source):
        raise ValueError("Incomplete product-owned installer translation: " + tag)
    for key, value in values.items():
        if (not re.fullmatch(r"[A-Za-z][A-Za-z0-9]*", key)
                or not isinstance(value, str)
                or (bool(source[key].strip()) and not value.strip())
                or any(ord(char) < 32 for char in value)
                or "{cm:" in value.lower() or "{#" in value
                or inno_tokens(value) != inno_tokens(source[key])):
            raise ValueError("Invalid product-owned installer message: " + tag + "/" + key)
    return values, {"file": str(translated), "sha256": sha256(translated),
                    "source_baseline_sha256": sha256(baseline),
                    "authorship": "Zone translation", "upstream_translation": False}


def product_bytes(tag, values):
    """A complete product-owned resource; never represented as an upstream translation."""
    _, english, name, language_id, code_page = PRODUCT_LANGUAGES[tag]
    lines = [f"; Zone-authored {english} installer translation; not an Inno upstream file.",
             "[LangOptions]", "LanguageName=" + name, "LanguageID=" + language_id,
             f"LanguageCodePage={code_page}", "[Messages]"]
    lines.extend(key + "=" + value for key, value in values.items())
    return ("\n".join(lines) + "\n").encode("utf-8-sig")


def product_language(tag, directory=None):
    directory = Path(directory) if directory is not None else Path(__file__).resolve().parent
    values, evidence = messages(tag, directory)
    if len(values) != 281:
        raise ValueError("Product-owned installer resource must cover all 281 compiler messages: " + tag)
    folder = directory / "product-languages"
    source = folder / PRODUCT_LANGUAGES[tag][0]
    if (folder.is_symlink() or source.is_symlink() or not source.is_file()
            or source.read_bytes() != product_bytes(tag, values)):
        raise ValueError("Product-owned installer resource differs from its authored catalog: " + tag)
    return source, evidence


def filipino_bytes(values):
    return product_bytes("fil", values)


def filipino_language(directory=None):
    return product_language("fil", directory)


def lang_options(tag):
    """Validated per-language [LangOptions] script overrides (possibly empty)."""
    options = LANG_OPTIONS.get(tag, {})
    for key, value in options.items():
        if (key not in ("LanguageName", "LanguageID", "RightToLeft") or not isinstance(value, str)
                or not value.strip() or any(ord(char) < 32 for char in value)
                or "{cm:" in value.lower() or "{#" in value
                or (key == "LanguageID" and not re.fullmatch(r"\$[0-9A-F]{4}", value))
                or (key == "RightToLeft" and value not in ("yes", "no"))):
            raise ValueError("Invalid installer language option: " + tag + "/" + key)
    return dict(options)
