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


def filipino_bytes(values):
    """A complete Filipino resource; never represented as an upstream translation."""
    lines = ["; Zone-authored Filipino installer translation; not an Inno upstream file.",
             "[LangOptions]", "LanguageName=Filipino", "LanguageID=$0464",
             "LanguageCodePage=1252", "[Messages]"]
    lines.extend(key + "=" + value for key, value in values.items())
    return ("\n".join(lines) + "\n").encode("utf-8-sig")


def filipino_language(directory=None):
    directory = Path(directory) if directory is not None else Path(__file__).resolve().parent
    values, evidence = messages("fil", directory)
    folder = directory / "product-languages"
    source = folder / "Filipino.isl"
    if (folder.is_symlink() or source.is_symlink() or not source.is_file()
            or source.read_bytes() != filipino_bytes(values)):
        raise ValueError("Filipino installer resource differs from its authored catalog")
    return source, evidence
