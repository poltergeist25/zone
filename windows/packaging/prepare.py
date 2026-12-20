"""Offline packaging inputs and receipts. Never opens a camera or signs code."""
import argparse
import hashlib
import importlib.metadata as metadata
import importlib.util
import json
import math
from pathlib import Path
import re
import struct
import zlib


# Expected vendor filenames under the selected ISCC.exe's Languages directory.
# A name here is a candidate, never evidence that the compiler ships that file.
INSTALLER_LANGUAGES = {
    "es": ("spanish", "Spanish.isl"), "fr": ("french", "French.isl"),
    "de": ("german", "German.isl"),
    "pt-BR": ("brazilianportuguese", "BrazilianPortuguese.isl"),
    "ja": ("japanese", "Japanese.isl"), "ko": ("korean", "Korean.isl"),
    "zh-Hans": ("chinesesimplified", "ChineseSimplified.isl"),
    "ar": ("arabic", "Arabic.isl"), "he": ("hebrew", "Hebrew.isl"),
    "it": ("italian", "Italian.isl"), "zh-Hant": ("chinesetraditional", "ChineseTraditional.isl"),
    "pl": ("polish", "Polish.isl"), "id": ("indonesian", "Indonesian.isl"),
    "tr": ("turkish", "Turkish.isl"), "ru": ("russian", "Russian.isl"),
    "nl": ("dutch", "Dutch.isl"), "vi": ("vietnamese", "Vietnamese.isl"),
    "hi": ("hindi", "Hindi.islu"), "sv": ("swedish", "Swedish.isl"),
    "uk": ("ukrainian", "Ukrainian.isl"), "cs": ("czech", "Czech.isl"),
    "th": ("thai", "Thai.isl"), "ro": ("romanian", "Romanian.isl"),
    "fi": ("finnish", "Finnish.isl"), "da": ("danish", "Danish.isl"),
    "nb": ("norwegian", "Norwegian.isl"), "hu": ("hungarian", "Hungarian.isl"),
    "el": ("greek", "Greek.isl"), "pt-PT": ("portuguese", "Portuguese.isl"),
    "bg": ("bulgarian", "Bulgarian.isl"), "sk": ("slovak", "Slovak.isl"),
    "hr": ("croatian", "Croatian.isl"), "lt": ("lithuanian", "Lithuanian.isl"),
    "sr-Latn": ("serbianlatin", "SerbianLatin.isl"),
    "sr-Cyrl": ("serbiancyrillic", "SerbianCyrillic.isl"),
    "sl": ("slovenian", "Slovenian.isl"), "et": ("estonian", "Estonian.isl"),
    "ms": ("malay", "Malaysian.isl"), "lv": ("latvian", "Latvian.isl"),
    "fil": ("filipino", "Filipino.isl"),
    "bn": ("bengali", "Bengali.islu"), "ur": ("urdu", "Urdu.isl"),
    "ta": ("tamil", "Tamil.isl"), "te": ("telugu", "Telugu.isl"),
    "fa": ("farsi", "Farsi.isl"), "mr": ("marathi", "Marathi.islu"),
    "gu": ("gujarati", "Gujarati.isl"), "kn": ("kannada", "Kannada.isl"),
    "ml": ("malayalam", "Malayalam.isl"), "pa-Guru": ("punjabi", "Punjabi.isl"),
}
# No upstream file exists for these; each is a complete Zone-authored
# 281-message resource in product-languages/, never a vendor file.
PRODUCT_OWNED = {"fil", "te", "gu", "kn", "ml", "pa-Guru"}
# Separately authored modern-message overlays for unchanged upstream files.
COMPAT_OVERLAYS = {"et", "ms", "lv", "bn", "mr", "ur"}
VENDOR_UNOFFICIAL = {"Indonesian.isl", "Vietnamese.isl", "Hindi.islu", "Greek.isl", "Romanian.isl",
                     "Bengali.islu", "Urdu.isl", "Farsi.isl", "Marathi.islu"}
# Upstream classification of the new candidates belongs to the parent's pinned
# manifest lookup. Either upstream directory is accepted only behind that exact
# manifest hash; existing languages keep their previously verified source path.
VENDOR_SOURCE_LOOKUP = {"Bulgarian.isl", "Slovak.isl", "Croatian.isl", "Lithuanian.isl",
                        "SerbianLatin.isl", "SerbianCyrillic.isl", "Slovenian.isl",
                        "Estonian.isl", "Malaysian.isl", "Latvian.isl"}
INSTALLER_MESSAGES = {"DesktopShortcut", "ReleaseCameraFailed", "SafeUpdateFailed",
                      "OpenAfterUpdate", "CloseBeforeUninstall"}
VENDOR_LANGUAGE_COMMIT = "2527da77ff7983514f535d19391a748c5d898336"
VENDOR_LANGUAGE_MANIFEST_SHA256 = '9d3c6416eba51c566dbb462d31ee9fca0173a30c8a75f91ed1dfc5018703324a'
HINDI_INSTALLER_BASELINE_SHA256 = "3b09d04f44064198f91483d8bc16f69d97d1351de42abaf6c83608512887dd8b"
ROMANIAN_INSTALLER_BASELINE_SHA256 = '09cc3048922e40026a402305075d3e45a08bc1cdc675be183e5b6d4ee41f6fe3'

_compat_spec = importlib.util.spec_from_file_location("zone_installer_compat", Path(__file__).with_name("installer_compat.py"))
installer_compat = importlib.util.module_from_spec(_compat_spec)
_compat_spec.loader.exec_module(installer_compat)


def hindi_installer_overrides(directory=None):
    """Product-owned Inno 6 messages absent from the unchanged upstream Hindi file."""
    directory = Path(directory) if directory is not None else Path(__file__).resolve().parent
    baseline = directory / "hindi-installer-baseline.json"
    catalog = directory / "hindi-installer-overrides.json"
    if (baseline.is_symlink() or catalog.is_symlink() or not baseline.is_file() or not catalog.is_file()
            or digest(baseline) != HINDI_INSTALLER_BASELINE_SHA256):
        raise ValueError("Hindi installer compatibility resources are missing or changed")
    english = json.loads(baseline.read_text(encoding="utf-8"))["messages"]
    translated = json.loads(catalog.read_text(encoding="utf-8"))
    if (not isinstance(translated, dict) or set(translated) != set(english)):
        raise ValueError("Hindi installer compatibility catalog must contain every source message")
    # Inno messages use %1/%2/%n and [name]/[gb], not Python interpolation.
    tokens = lambda value: sorted(re.findall(r"%(?:[1-9][0-9]*|n)|\[[A-Za-z][A-Za-z0-9]*\]", value))
    for key, value in translated.items():
        original = english[key]
        if (not re.fullmatch(r"[A-Za-z][A-Za-z0-9]*", key) or not isinstance(value, str)
                or (bool(original.strip()) and not value.strip()) or any(ord(char) < 32 for char in value)
                or "{cm:" in value.lower() or "{#" in value or tokens(value) != tokens(original)):
            raise ValueError("Hindi installer compatibility message is invalid: " + key)
    return translated, {"file": str(catalog), "sha256": digest(catalog),
                        "source_baseline_sha256": digest(baseline), "authorship": "Zone translation"}


def romanian_installer_overrides(directory=None):
    """Product-owned modern messages absent from the unchanged Romanian original."""
    directory = Path(directory) if directory is not None else Path(__file__).resolve().parent
    baseline = directory / "romanian-installer-baseline.json"
    catalog = directory / "romanian-installer-overrides.json"
    if (baseline.is_symlink() or catalog.is_symlink() or not baseline.is_file() or not catalog.is_file()
            or digest(baseline) != ROMANIAN_INSTALLER_BASELINE_SHA256):
        raise ValueError("Romanian installer compatibility resources are missing or changed")
    english = json.loads(baseline.read_text(encoding="utf-8"))["messages"]
    translated = json.loads(catalog.read_text(encoding="utf-8"))
    if not isinstance(translated, dict) or set(translated) != set(english):
        raise ValueError("Romanian installer compatibility catalog must contain every source message")
    tokens = lambda value: sorted(re.findall(r"%(?:[1-9][0-9]*|n)|\[[A-Za-z][A-Za-z0-9]*\]", value))
    for key, value in translated.items():
        original = english[key]
        if (not re.fullmatch(r"[A-Za-z][A-Za-z0-9]*", key) or not isinstance(value, str)
                or (bool(original.strip()) and not value.strip()) or any(ord(char) < 32 for char in value)
                or "{cm:" in value.lower() or "{#" in value or tokens(value) != tokens(original)):
            raise ValueError("Romanian installer compatibility message is invalid: " + key)
    return translated, {"file": str(catalog), "sha256": digest(catalog),
                        "source_baseline_sha256": digest(baseline), "authorship": "Zone translation"}


def verified_vendor_languages(directory):
    """Verify the immutable official-source snapshot without network access."""
    directory = Path(directory)
    if directory.is_symlink() or not directory.is_dir():
        raise ValueError("Vendor language directory is missing or symlinked")
    directory = directory.resolve()
    manifest = directory / "manifest.json"
    if manifest.is_symlink() or not manifest.is_file() or digest(manifest) != VENDOR_LANGUAGE_MANIFEST_SHA256:
        raise ValueError("Vendor language manifest does not match the pinned official snapshot")
    provenance = json.loads(manifest.read_text(encoding="utf-8"))
    # Product-owned resources are separately validated Zone files, not upstream.
    expected = {filename for tag, (_, filename) in INSTALLER_LANGUAGES.items() if tag not in PRODUCT_OWNED}
    if (provenance.get("schema") != 1 or provenance.get("source_commit") != VENDOR_LANGUAGE_COMMIT or
            provenance.get("source_repository") != "https://github.com/jrsoftware/issrc" or
            {entry.get("file") for entry in provenance.get("files", [])} != expected or
            len(provenance.get("files", [])) != len(expected)):
        raise ValueError("Vendor language provenance is incomplete or unexpected")
    for entry in provenance["files"]:
        name = entry["file"]
        path = directory / name
        source_path = "Unofficial/" + name if name in VENDOR_UNOFFICIAL else name
        url = f"https://raw.githubusercontent.com/jrsoftware/issrc/{VENDOR_LANGUAGE_COMMIT}/Files/Languages/{source_path}"
        urls = {url}
        if name in VENDOR_SOURCE_LOOKUP or name == "Malaysian.isl":
            urls.add(f"https://raw.githubusercontent.com/jrsoftware/issrc/{VENDOR_LANGUAGE_COMMIT}/Files/Languages/Unofficial/{name}")
        if (entry.get("url") not in urls or path.is_symlink() or not path.is_file() or
                path.stat().st_size != entry.get("bytes") or digest(path) != entry.get("sha256")):
            raise ValueError("Vendor language file failed pinned hash verification: " + name)
    return directory, provenance


def installer_languages(compiler, translations, requested, output, vendor_languages=None):
    """Offline availability gate; never download, invent, or copy vendor files.

    Parent supplies reviewed strings. Hashes record the selected toolchain
    inputs; they are provenance evidence, not an authenticity/review verdict.
    Missing requested language files fail closed unless an explicit verified
    official snapshot supplies them. No compiler or installer is executed.
    """
    compiler, output = Path(compiler).resolve(), Path(output)
    if compiler.name.lower() != "iscc.exe" or not compiler.is_file():
        raise ValueError("Select an existing official ISCC.exe compiler")
    if not isinstance(translations, dict) or set(translations) != {"translations"} or not isinstance(translations["translations"], dict):
        raise ValueError("Installer input needs a translations object")
    if len(requested) != len(set(requested)):
        raise ValueError("Duplicate requested installer language")
    lines, evidence = ["; Generated from verified local compiler/vendor language files."], []
    vendor = None
    for tag in requested:
        if tag not in INSTALLER_LANGUAGES:
            raise ValueError("Unsupported installer language: " + str(tag))
        name, filename = INSTALLER_LANGUAGES[tag]
        if tag in PRODUCT_OWNED:
            source, _ = installer_compat.product_language(tag)
            origin, messages_file = "product-owned", str(source.resolve())
        else:
            source = compiler.parent / "Languages" / filename
            origin, messages_file = "compiler", "compiler:Languages\\" + filename
        if source.is_symlink():
            raise ValueError("Requested compiler language file is symlinked: " + filename)
        if not source.is_file():
            if vendor_languages is None:
                raise ValueError("Requested compiler language file is missing: " + filename)
            if vendor is None:
                vendor = verified_vendor_languages(vendor_languages)
            source = vendor[0] / filename
            origin, messages_file = "pinned-vendor", str(source)
            if any(char in messages_file for char in ('"', '\r', '\n')):
                raise ValueError("Vendor language path cannot be quoted safely")
        messages = translations["translations"].get(tag)
        if not isinstance(messages, dict) or set(messages) != INSTALLER_MESSAGES:
            raise ValueError("Supply all five reviewed CustomMessages for " + tag)
        for value in messages.values():
            if (not isinstance(value, str) or not value.strip()
                    or any(ord(char) < 32 for char in value)
                    or "{cm:" in value.lower() or "{#" in value):
                raise ValueError("CustomMessages must be nonempty single-line strings")
        lines.extend(["[Languages]", f'Name: "{name}"; MessagesFile: "{messages_file}"', "[CustomMessages]"])
        lines.extend(f"{name}.{key}={messages[key]}" for key in sorted(messages))
        options = installer_compat.lang_options(tag)
        if options:
            lines.append("[LangOptions]")
            lines.extend(f"{name}.{key}={options[key]}" for key in sorted(options))
        compatibility = None
        if tag == "hi":
            overrides, compatibility = hindi_installer_overrides()
            lines.append("[Messages]")
            lines.extend(f"{name}.{key}={overrides[key]}" for key in sorted(overrides))
        elif tag == "ro":
            overrides, compatibility = romanian_installer_overrides()
            lines.append("[Messages]")
            lines.extend(f"{name}.{key}={overrides[key]}" for key in sorted(overrides))
        elif tag in COMPAT_OVERLAYS:
            overrides, compatibility = installer_compat.messages(tag)
            lines.append("[Messages]")
            lines.extend(f"{name}.{key}={overrides[key]}" for key in sorted(overrides))
        elif tag in PRODUCT_OWNED:
            _, compatibility = installer_compat.product_language(tag)
        if options:
            compatibility = {**(compatibility or {}), "lang_options": options}
        evidence.append({"tag": tag, "inno_name": name, "file": str(source), "sha256": digest(source),
                         "origin": origin, "source_commit": VENDOR_LANGUAGE_COMMIT if origin == "pinned-vendor" else None,
                         "compatibility_overrides": compatibility})
    # Only write after every requested locale passed; stale/partial support is
    # never compiled by build.ps1 when validation exits unsuccessfully.
    output.write_text("\n".join(lines) + "\n", encoding="utf-8-sig")
    receipt = {"compiler": str(compiler), "compiler_sha256": digest(compiler),
               "languages": evidence, "english_default": True,
               "compiled": False, "device_accepted": False}
    write_json(output.with_suffix(".json"), receipt)
    return receipt


def digest(path):
    h = hashlib.sha256()
    with Path(path).open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            h.update(chunk)
    return h.hexdigest()


def write_json(path, value):
    Path(path).write_text(json.dumps(value, indent=2, sort_keys=True) + "\n", encoding="utf-8")


def version(root):
    value = json.loads((Path(root) / "packaging/version.json").read_text(encoding="utf-8"))
    if not re.fullmatch(r"[0-9]+\.[0-9]+\.[0-9]+", value["version"]):
        raise ValueError("Version must be a three-component numeric version")
    return value


def icon(path):
    """Same forest tile and twelve radial strokes as the existing Qt app icon.

    Pure stdlib PNG-in-ICO avoids Qt startup, font/graphics dependencies and
    importing the sensor in the packaging process. Four samples per dimension
    anti-alias the 256px image; Windows scales this PNG ICO entry as needed.
    """
    size, samples = 256, 4
    strokes = []
    for index in range(12):
        angle = index * math.tau / 12 - math.pi / 2
        strokes.append(((64 + 33 * math.cos(angle), 64 + 33 * math.sin(angle)),
                        (64 + 45 * math.cos(angle), 64 + 45 * math.sin(angle))))
    rows = bytearray()
    for y in range(size):
        rows.append(0)
        for x in range(size):
            sums = [0, 0, 0, 0]
            for sy in range(samples):
                for sx in range(samples):
                    px, py = (x + (sx + .5) / samples) / 2, (y + (sy + .5) / samples) / 2
                    # Rounded forest tile: the incumbent inset and corner radius.
                    dx, dy = max(36 - px, 0, px - 92), max(36 - py, 0, py - 92)
                    inside = dx * dx + dy * dy <= 24 * 24
                    if not inside:
                        continue
                    color = (32, 63, 50, 255)
                    for (ax, ay), (bx, by) in strokes:
                        vx, vy = bx - ax, by - ay
                        t = max(0, min(1, ((px - ax) * vx + (py - ay) * vy) / (vx * vx + vy * vy)))
                        if (px - ax - t * vx) ** 2 + (py - ay - t * vy) ** 2 <= 16:
                            color = (246, 244, 235, 255)
                            break
                    for i, v in enumerate(color):
                        sums[i] += v
            count = samples * samples
            alpha = sums[3] // count
            rows.extend((round(sums[0] * 255 / sums[3]) if sums[3] else 0,
                         round(sums[1] * 255 / sums[3]) if sums[3] else 0,
                         round(sums[2] * 255 / sums[3]) if sums[3] else 0, alpha))
    def chunk(kind, data):
        return struct.pack(">I", len(data)) + kind + data + struct.pack(">I", zlib.crc32(kind + data))
    png = (b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", size, size, 8, 6, 0, 0, 0))
           + chunk(b"IDAT", zlib.compress(bytes(rows), 9)) + chunk(b"IEND", b""))
    Path(path).write_bytes(struct.pack("<HHH", 0, 1, 1)
                          + struct.pack("<BBBBHHII", 0, 0, 0, 0, 1, 32, len(png), 22) + png)


def collect_notices(destination, distributions=None):
    """Retain verbatim notices from the actual build environment, not guessed text.

    This is an environment inventory, not proof that every entry is shipped or
    that every license obligation is complete. Missing texts remain visible.
    """
    destination = Path(destination)
    destination.mkdir(parents=True, exist_ok=True)
    inventory = []
    for dist in sorted(distributions or metadata.distributions(), key=lambda d: d.metadata.get("Name", "")):
        name = dist.metadata.get("Name", "unknown")
        slug = re.sub(r"[^A-Za-z0-9._-]", "_", name)
        texts = []
        for file in dist.files or []:
            posix = str(file).replace("\\", "/")
            parts = Path(posix).parts
            if ".." in parts or Path(posix).is_absolute():
                continue
            leaf = Path(posix).name.lower()
            if not (any(part.lower() == "licenses" for part in parts)
                    or leaf.startswith(("license", "licence", "copying", "notice", "copyright"))):
                continue
            source = Path(dist.locate_file(file))
            if not source.is_file() or source.stat().st_size > 5_000_000:
                continue
            target = destination / slug / posix
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_bytes(source.read_bytes())
            texts.append({"path": target.relative_to(destination).as_posix(), "sha256": digest(target)})
        inventory.append({"name": name, "version": dist.version,
                          "declared_license": dist.metadata.get("License-Expression") or dist.metadata.get("License", ""),
                          "notice_files": texts, "notice_text_found": bool(texts)})
    report = {"schema": 1, "kind": "build-environment-notice-inventory", "packages": inventory,
              "public_release_approved": False,
              "unresolved": ["Reconcile the separate Community acquisition and exact runtime-provenance receipts before publishing.",
                             "Distribute the matching Qt/PySide/Shiboken source companion and replacement instructions beside the final binary.",
                             "Review any packages without retained notice text and reconcile this environment inventory against bundled runtime files."]}
    write_json(destination / "inventory.json", report)
    return report


def manifest(directory, output):
    directory, output = Path(directory).resolve(), Path(output).resolve()
    files = []
    for path in sorted(directory.rglob("*")):
        if path == output:
            continue
        if path.is_symlink():
            raise ValueError("Symlinks are not accepted in a Windows release tree")
        if path.is_file():
            files.append({"path": path.relative_to(directory).as_posix(), "bytes": path.stat().st_size,
                          "sha256": digest(path)})
    if not files:
        raise ValueError("Cannot issue a manifest for an empty release tree")
    write_json(output, {"schema": 1, "files": files})
    return files


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--root", type=Path, default=Path(__file__).resolve().parents[1])
    parser.add_argument("--prepare", action="store_true")
    parser.add_argument("--notices", type=Path)
    parser.add_argument("--manifest", type=Path)
    parser.add_argument("--installer-languages", type=Path, help="Generated optional Inno include")
    parser.add_argument("--compiler", type=Path)
    parser.add_argument("--installer-translations", type=Path)
    parser.add_argument("--requested-languages", nargs="*", default=[])
    parser.add_argument("--vendor-languages", type=Path, help="Explicit pinned official-source fallback directory")
    args = parser.parse_args()
    if args.installer_languages:
        if not args.compiler or not args.installer_translations:
            parser.error("--installer-languages requires --compiler and --installer-translations")
        installer_languages(args.compiler, json.loads(args.installer_translations.read_text(encoding="utf-8-sig")),
                            args.requested_languages, args.installer_languages, args.vendor_languages)
        return
    info = version(args.root)
    if args.prepare:
        icon(args.root / "packaging/zone.ico")
        runtime_terms = (args.root / "packaging/runtime-notices/Microsoft-Visual-C-Runtime-2015-2022.txt").read_text(encoding="utf-8")
        (args.root / "packaging/installer-license.txt").write_text(
            "ZONE FOR WINDOWS - FREE BETA\n\n"
            "Zone is free to download and use in this beta. No payment or account is required.\n\n"
            "The Microsoft terms below apply only to the unmodified Microsoft Visual C++ runtime libraries bundled with Zone. "
            "They do not apply to Zone itself, Qt, PySide, Shiboken or other third-party components. "
            "Those components retain their own licenses. The accompanying licenses folder and matching dependency source download "
            "explain your rights, including replacement and debugging of LGPL libraries.\n\n"
            "MICROSOFT RUNTIME TERMS\n\n" + runtime_terms, encoding="utf-8-sig")
        (args.root / "packaging/version.iss").write_text(f'#define ZoneVersion "{info["version"]}"\n', encoding="utf-8")
        (args.root / "packaging/version_info.txt").write_text(
            "VSVersionInfo(ffi=FixedFileInfo(filevers=(" + info["version"].replace(".", ",") + ",0), "
            "prodvers=(" + info["version"].replace(".", ",") + ",0), mask=0x3f, flags=0, OS=0x40004, fileType=1, subtype=0, date=(0,0)), "
            "kids=[StringFileInfo([StringTable('040904B0', [StringStruct('CompanyName', 'Gramercy Systems 212 Inc'), "
            "StringStruct('FileDescription', 'Zone'), StringStruct('FileVersion', '" + info["version"] + "'), "
            "StringStruct('ProductName', 'Zone'), StringStruct('ProductVersion', '" + info["version"] + "'), "
            "StringStruct('OriginalFilename', 'Zone.exe'), StringStruct('LegalCopyright', 'Copyright 2026 Gramercy Systems 212 Inc')])]), "
            "VarFileInfo([VarStruct('Translation', [1033, 1200])])])\n", encoding="utf-8")
    if args.notices:
        collect_notices(args.notices)
    if args.manifest:
        manifest(args.manifest, args.manifest / "release-manifest.json")


if __name__ == "__main__":
    main()
