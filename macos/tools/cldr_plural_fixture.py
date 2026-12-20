#!/usr/bin/env python3
"""Independent CLDR cardinal oracle for native plural checks.

Parses official CLDR rule strings (not the Swift switch), verifies every official
@integer/@decimal sample with visible-decimal operands, then writes numeric
expectations. Swift's LF arguments are C doubles with no written precision, so
numeric 1.0 has the operands of 1; visible "1.0" is recorded separately."""
from decimal import Decimal
from pathlib import Path
import argparse
import hashlib
import json
import re

ROOT = Path(__file__).resolve().parents[1]
FIXTURE = ROOT / "Tests/fixtures/CLDR49-CARDINALS-LANGUAGES50.json"
SOURCE = "https://raw.githubusercontent.com/unicode-org/cldr-json/main/cldr-json/cldr-core/supplemental/plurals.json"
SOURCE_SHA256 = "166cc4c4d7f45a3888c781e4e48974aab40f50bd42e592eacdcc79419f280353"
# Native tag -> CLDR rule locale. Gurmukhi Punjabi uses CLDR "pa".
LANGUAGES50 = {"bn": "bn", "ur": "ur", "ta": "ta", "te": "te", "fa": "fa", "mr": "mr", "gu": "gu", "kn": "kn", "ml": "ml", "pa-Guru": "pa"}
NUMERIC_BOUNDARIES = [0, 0.1, 0.5, 0.9, 1, 1.0, 1.1, 1.5, 2, 2.5, 3, 4.9, 5, 10, 11, 21, 100, 101, 1000000]


def operands(text):
    text = text.lstrip("-")
    integer, _, fraction = text.partition(".")
    n = abs(Decimal(text))
    return {"n": n, "i": int(integer), "v": len(fraction), "w": len(fraction.rstrip("0")),
            "f": int(fraction or "0"), "t": int(fraction.rstrip("0") or "0"), "e": 0, "c": 0}


def numeric_text(value):
    """Shortest decimal for a C double: 1.0 -> '1', 2.10 -> '2.1'."""
    text = repr(float(abs(value)))
    return text[:-2] if text.endswith(".0") else text


def holds(condition, ops):
    if not condition.strip():
        return True
    for alternative in condition.split(" or "):
        if all(relation(part, ops) for part in alternative.split(" and ")):
            return True
    return False


def relation(text, ops):
    match = re.fullmatch(r"\s*([nivwftec])(?:\s*%\s*(\d+))?\s*(!=|=)\s*([\d.,\s]+?)\s*", text)
    if not match:
        raise ValueError("unsupported relation " + repr(text))
    value = ops[match.group(1)]
    if match.group(2):
        value = value % int(match.group(2))
    inside = False
    for item in match.group(4).split(","):
        low, _, high = item.strip().partition("..")
        low, high = Decimal(low), Decimal(high or low)
        if value == int(value) and low <= value <= high:
            inside = True
    return inside if match.group(3) == "=" else not inside


def category(rules, text):
    ops = operands(text)
    for key, rule in rules.items():
        name = key.removeprefix("pluralRule-count-")
        if name != "other" and holds(rule.split("@")[0], ops):
            return name
    return "other"


def samples(rule):
    result = []
    for kind in ("integer", "decimal"):
        match = re.search("@" + kind + r"([^@]*)", rule)
        for item in (match.group(1).split(",") if match else []):
            item = item.strip()
            if not item or item == "…":
                continue
            low, _, high = item.partition("~")
            if not high:
                result.append(low); continue
            places = len(low.partition(".")[2])
            step, cursor = Decimal(1).scaleb(-places), Decimal(low)
            while cursor <= Decimal(high):
                result.append(f"{cursor:.{places}f}"); cursor += step
    return result


def build(plurals_path):
    data = plurals_path.read_bytes()
    if hashlib.sha256(data).hexdigest() != SOURCE_SHA256:
        raise SystemExit("official CLDR plurals.json digest differs from the frozen CLDR 49 source")
    document = json.loads(data)["supplemental"]
    cardinal = document["plurals-type-cardinal"]
    out = {"source": SOURCE, "sha256": SOURCE_SHA256, "version": document["version"],
           "numeric_semantics": "C double arguments: operands from the shortest decimal; 1 and 1.0 are identical",
           "languages": {}}
    for tag, locale in LANGUAGES50.items():
        rules = cardinal[locale]
        visible = {}
        for key, rule in rules.items():
            expected = key.removeprefix("pluralRule-count-")
            for sample in samples(rule):
                actual = category(rules, sample)
                if actual != expected:
                    raise SystemExit(f"oracle disagrees with official sample {tag} {sample}: {actual} != {expected}")
                visible[sample] = expected
        out["languages"][tag] = {
            "cldr_locale": locale, "rules": rules,
            "categories": sorted(key.removeprefix("pluralRule-count-") for key in rules),
            "official_samples_visible": visible,
            "numeric": [[value, category(rules, numeric_text(value))] for value in NUMERIC_BOUNDARIES],
            "numeric_official_decimals": [[float(sample), category(rules, numeric_text(float(sample)))] for sample in visible if "." in sample],
            "visible_one_decimal_display": {f"{value:.1f}": category(rules, f"{value:.1f}") for value in (0, 1, 2)},
        }
    return out


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("plurals", type=Path, help="Downloaded official CLDR 49 plurals.json")
    parser.add_argument("--check", action="store_true", help="Compare with the committed fixture instead of writing")
    args = parser.parse_args()
    text = json.dumps(build(args.plurals), ensure_ascii=False, indent=1, sort_keys=True) + "\n"
    if args.check:
        raise SystemExit(0 if FIXTURE.read_text() == text else "fixture differs from the official-source derivation")
    FIXTURE.parent.mkdir(exist_ok=True)
    FIXTURE.write_text(text)
    print(json.dumps({tag: value["categories"] for tag, value in json.loads(text)["languages"].items()}))


if __name__ == "__main__":
    main()
