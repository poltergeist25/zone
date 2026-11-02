Inno Setup repository language files, retained byte-for-byte with original headers.

Source: https://github.com/jrsoftware/issrc/tree/2527da77ff7983514f535d19391a748c5d898336/Files/Languages

Official translation index: https://jrsoftware.org/files/istrans/

manifest.json pins the upstream commit, URLs, byte lengths and SHA-256 digests.
The offline installer generator uses these only when the selected compiler lacks
a requested language file; it never downloads files or alters the compiler.

Nineteen non-English languages are included. Indonesian, Vietnamese and Hindi
come from the same repository's `Unofficial/` subtree; the manifest retains that
status and exact URL rather than claiming official translation review. The
upstream Hindi file targets Inno 5.5.3 and remains unchanged. Zone adds its own
separate Hindi compatibility messages for newer Inno dialogs, with source text
and provenance in `../hindi-installer-baseline.json`. Those are product-authored
translations, not modifications represented as upstream vendor content.
