Inno Setup repository language files, retained byte-for-byte with original headers.

Source: https://github.com/jrsoftware/issrc/tree/2527da77ff7983514f535d19391a748c5d898336/Files/Languages

Official translation index: https://jrsoftware.org/files/istrans/

manifest.json pins the upstream commit, URLs, byte lengths and SHA-256 digests.
The offline installer generator uses these only when the selected compiler lacks
a requested language file; it never downloads files or alters the compiler.

The manifest covers 44 upstream files across the releases. Indonesian, Vietnamese and Hindi
come from the same repository's `Unofficial/` subtree; the manifest retains that
status and exact URL rather than claiming official translation review. The
upstream Hindi file targets Inno 5.5.3 and remains unchanged. Zone adds its own
separate Hindi compatibility messages for newer Inno dialogs, with source text
and provenance in `../hindi-installer-baseline.json`. Those are product-authored
translations, not modifications represented as upstream vendor content.

The fifty-language batch adds five more unchanged files from the same commit:
official `Tamil.isl` (complete, 281/281 messages) and `Unofficial/` `Farsi.isl`
(complete), `Urdu.isl` (23 modern messages missing), `Bengali.islu` and
`Marathi.islu` (Inno 5.5.3; 67 missing each). Missing messages are supplied by
separately authored Zone overlays (`../bengali-`, `../marathi-`,
`../urdu-installer-overrides.json`), bound to the pinned English `Default.isl`.
The upstream Marathi header names itself Hindi (`हिंदी`, `$0439`) and the Urdu
header uses the English name without right-to-left layout; Zone corrects only
those `[LangOptions]` values through language-prefixed script entries in the
generated include. No byte of an upstream file is changed. Telugu, Gujarati,
Kannada, Malayalam and Punjabi (Gurmukhi) have no upstream file; complete
281-message Zone-authored resources live in `../product-languages/`.
