# Installer translation handoff

English stays the default and only unconditional language in Zone.iss. This
source delivery supplies no foreign strings or vendor .isl files, executes no
compiler and makes no installer-language acceptance claim. Existing directives
target Inno Setup 6. The five CustomMessages below are the translation boundary;
compatibility with an Inno Setup 5 compiler is not established.

The parent supplies UTF-8 JSON with exactly one top-level `translations` object.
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

Shape: `{"translations": {"fr": { ...five keys... }}}` (schema sketch, not a usable
catalog). Newlines, control characters, inline ISPP expressions and recursive
custom-message references are rejected. Legal/license text stays authoritative
unless a separately reviewed translation is supplied.

| Input tag | Inno name | Candidate in compiler Languages directory |
| --- | --- | --- |
| es | spanish | Spanish.isl |
| fr | french | French.isl |
| de | german | German.isl |
| pt-BR | brazilianportuguese | BrazilianPortuguese.isl |
| ja | japanese | Japanese.isl |
| ko | korean | Korean.isl |
| zh-Hans | chinesesimplified | ChineseSimplified.isl |
| ar | arabic | Arabic.isl |
| he | hebrew | Hebrew.isl |

These are candidate filenames, not assertions that the vendor supplies them.
Some official distributions omit requested languages. Parent must establish
compiler/vendor-file provenance; filesystem presence and hashes alone do not
prove authenticity. Never fabricate a substitute .isl or offer English under
a requested-language name. A missing requested file or incomplete CustomMessages
fails generation/build; parent may explicitly omit it and report unavailable.

Offline preparation against an already installed verified compiler:

```powershell
python packaging/prepare.py --installer-languages packaging/installer-languages.iss --compiler 'C:\Program Files (x86)\Inno Setup 6\ISCC.exe' --installer-translations reviewed-installer.json --requested-languages es fr de pt-BR ja ko zh-Hans ar he
```

All requested locales must pass before the include is written. It references
`compiler:Languages\...` and supplies language-prefixed CustomMessages. A sibling
JSON receipt records actual compiler/file paths, SHA-256 hashes and selected tags,
with `compiled: false` and `device_accepted: false`. Generation executes no
compiler or installer. Unit tests use synthetic compiler/language fixtures only.

Zone.iss includes this file only with the ISPP `ZoneInstallerLanguages` define.
Future authorized Windows builds can supply `build.ps1 -Installer
-InstallerLanguages @('es','fr') -InstallerTranslations reviewed-installer.json`
and the build's existing required runtime arguments. The build uses its existing
Inno Setup 6 path, generates against that compiler, stops on errors and passes
the absolute include through `/DZoneInstallerLanguages=...`. Without requested
languages no define is set, so a stale include cannot add language support.
English stays first. App approval and installer availability are independent.

Parent gates: integrate reviewed strings; establish official compiler and vendor
provenance; check actual local availability; compile; inspect the language picker,
every page and all five CustomMessages in each enabled language including RTL;
verify English default and installed/upgrade/uninstall flows. Missing compiler,
catalog or device checks are gaps, never passes. This Main Mac has no established
Inno compiler; no vendor files were fetched or created.
