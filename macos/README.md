# Build Zone for Mac

Requirements: an Apple Silicon Mac, macOS 14 or later, and Xcode Command Line Tools with the macOS SDK.

```sh
cd macos
./build.sh
```

The script runs synthetic engine checks, compiles the app and ad-hoc signs the development bundle. Output defaults to `macos/build/Zone.app`; it does not install, launch, open a camera or replace an existing app. Override `POSTURE_BUILD_ROOT` to use another build directory. Set `POSTURE_SIGN_IDENTITY` to your own valid signing identity if needed. Public Developer ID distribution additionally requires your Apple authorization, notarization and packaging; an ad-hoc build is a local development build.

For a separate, synthetic update-helper regression suite:

```sh
python3 -m unittest discover -s Tests -p 'test_*.py'
```

All application Swift sources are in `Sources/`; additional synthetic and explicit-input development checks are in `Tests/`. `tools/UpdateHost.swift` and `install-update.py` retain the local update-handoff implementation. The latter's publication CLI intentionally requires the maintainer's external ownership/admission adapter, which is not part of the application or this public checkout. It is not needed to build Zone and is not a standalone public installer.

To try a development build, first quit any existing Zone instance normally, then open your separately built app. Opening Zone starts with camera off. Explicitly select a camera, turn it on and set your comfortable height; no private profile is included in this repository.

See the repository [privacy guide](../PRIVACY.md) for source pointers and local-storage behavior.

## Localization

`Resources/Localizations.json` lists the 51 approved locale choices. Each `Resources/<locale>.lproj` holds `Localizable.strings`, `Localizable.stringsdict` (plurals) and `InfoPlist.strings` (camera permission text). English is the source and fallback. Serbian ships in both Latin (`sr-Latn`) and Cyrillic (`sr-Cyrl`); bare `sr` resolves to Cyrillic and an explicit script always wins. `build.sh` validates the catalogs with `tools/localization_catalog.py` and `Tests/test_localization_catalog.py` (which reads the shared plural fixtures in `../windows/tests/fixtures/`) before staging them into the app.

## Direct and Store packaging

The direct app is 1.0 build 95. To package a local disk image from the default output, run `hdiutil create -srcfolder build/Zone.app -format UDZO -volname Zone build/Zone-local.dmg`. Only use this for development. Public distribution requires a Developer ID build, a secure timestamp, notarization and a validated staple.

Run `./store/build.sh` from `macos/` to compile a separate, unsigned preview of 1.0 build 96. It overlays three Swift files from `store/Sources/`, checks the Store channel, compiles with `-DZONE_APP_STORE`, stages the shared resources and privacy manifest, and prints a temporary bundle path. The direct updater handoff and QA diagnostics are disabled for this channel. The entitlement template uses placeholders. A Store submission requires your own registered bundle identifier, team, sandbox entitlements, provisioning, signing and Apple distribution workflow. The preview neither signs nor uploads a package.
