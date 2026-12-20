# Installer languages

English is the default in `Zone.iss`. The Beta 11 build passes the other 50 locale tags to `prepare.py` using Inno Setup 6. See [packaging instructions](RELEASE.md). The generator combines compiler files, [pinned upstream translations](vendor-languages/), product languages and compatibility overlays. It emits the include used by `ZoneInstallerLanguages`. Keep upstream files unchanged.

`installer-translations.json` supplies UTF-8 JSON with exactly one top-level `translations` object.
Input tags use the frozen canonical BCP47 spelling (pt-BR and zh-Hans, never
pt-br or zh-hans), identical to app registry/metadata/filenames. Installer language
names below are Inno identifiers only, not alternate app tags. App resolver
aliases do not enable installer languages.
Each requested picker tag maps to exactly these five keys, containing reviewed,
nonempty single-line translations of their English values in Zone.iss:

```
DesktopShortcut
ReleaseCameraFailed
SafeUpdateFailed
OpenAfterUpdate
CloseBeforeUninstall
```

Use the spelling in the app registry. Run the Windows tests after changing any strings. Verify a compiled installer on Windows, including right-to-left layouts and the update and uninstall paths. License text retains its original terms.
