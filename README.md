# Zone

**Stand tall.** A quiet cue when you slouch at your desk.

Zone is a camera-relative posture reminder for macOS and Windows. Set a comfortable height with a fixed camera; Zone notices when your face sits lower and shows a visual cue. Processing happens on your computer. Camera footage is not recorded or uploaded by the application.

[Website and downloads](https://zoneatwork.com/) · [How privacy works](PRIVACY.md) · [Third-party licenses](THIRD_PARTY.md)

## Source

| Platform | Implementation | Build instructions |
| --- | --- | --- |
| macOS | SwiftUI, AppKit, AVFoundation and Apple Vision | [macos/README.md](macos/README.md) |
| Windows | Python, Qt for Python and MediaPipe | [windows/README.md](windows/README.md) |
| Website and browser demo | HTML/CSS/JavaScript, stdlib Python translation generator | [website/README.md](website/README.md) |

The app implementations, synthetic tests and build/packaging sources are included. No account, cloud inference service or API key is needed to run Zone. Building the Windows app downloads dependencies and a checksum-pinned model; ordinary application use reads the model locally. The Windows single-instance/update connection is local IPC, not a camera upload service.

## Current builds

| Channel | Release | Source |
| --- | --- | --- |
| [Direct Mac download](https://downloads.zoneatwork.com/releases/1.0-b95/Zone-1.0-b95-macOS-arm64.dmg) | 1.0 build 95, Apple silicon | `macos/Sources`, `macos/Resources` |
| [Direct Windows download](https://downloads.zoneatwork.com/beta/windows-1.0.0-beta.11/Zone-1.0.0-beta.11-Windows-x64-Setup.exe) | 1.0.0-beta.11, Windows 11 x64 | `windows/zone`, `windows/packaging` |
| [Mac App Store](https://apps.apple.com/us/app/zone-stand-tall/id6834601487) | 1.0, build 96 submitted to Apple, listed under GramercyOS | Mac sources with the [Store overlay](macos/store/) and `ZONE_APP_STORE` |

The website delivers the direct builds. REM Solutions signed the direct Mac app and Apple notarized it. Gramercy Systems 212 Inc signed and timestamped both the Windows installer and Zone.exe. A browser or Windows may still warn about a new download. Keep security protections enabled.

The Windows app comes from revision `5d1ffbf62c88b08b16aa274cb8173e652be93cd8` (run 43294698997). Beta 11 packages that app with public trust signatures. Packaging used revision `6e8c9e5b3c4e5a00d2b61f9ae6dc5a587e0fbebe` and installed verification used `a6c08847c688dd4a57a71c3b82732e9c65114d71`. The Mac releases use archived source snapshots. [Release provenance](RELEASES.json) identifies each source tree and distribution artifact. [File inventory](SOURCE_MANIFEST.json) covers the public export. Development builds use local signing options and an opt-in tool acquisition step. Building from this tree does not reproduce a publisher signature or guarantee binary identity.

## Languages

Both apps, the Windows installer, the website and the browser demo support 51 locale choices. The [shared language registry](localization/LANGUAGES.json) includes en, es, fr, de, pt-BR, ja, ko, zh-Hans, ar, he, it, zh-Hant, pl, id, tr, ru, nl, vi, hi, sv, uk, cs, th, ro, fi, da, nb, hu, el, pt-PT, bg, sk, hr, lt, sr-Latn, sr-Cyrl, sl, et, ms, lv, fil, bn, ur, ta, te, fa, mr, gu, kn, ml, pa-Guru.

Find Mac strings, plurals and permission prompts in `macos/Resources/*.lproj`. Windows uses `windows/zone/locales/`, `windows/packaging/installer-translations.json` and the installer language resources beside it. See [website translation instructions](website/README.md) for browser, demo and download guide copy. Shared captions and supplemental strings live in `localization/translations/`.

Zone measures face height relative to a personal reference. It does not measure the spine or diagnose posture or medical conditions. Keep the camera fixed and recalibrate when your setup changes.

## Development

Use the platform instructions above. Tests use synthetic settings and fixtures. Optional inference/qualification tools require explicit inputs; they do not establish real webcam accuracy. Building does not install over or launch an existing app automatically.

Original application source is available under the [MIT License](LICENSE). Third-party libraries, models, SDKs and their notices retain their own terms; see [THIRD_PARTY.md](THIRD_PARTY.md). The source repository contains no Apple/Microsoft signing keys, proprietary SDKs, model binaries, installed profiles or recordings.

Support: [help@zoneatwork.com](mailto:help@zoneatwork.com). For suspected vulnerabilities, see [SECURITY.md](SECURITY.md).
