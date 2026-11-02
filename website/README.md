# Zone website and browser demo source

`site/` is the source of the public site at https://zoneatwork.com/, including the in-browser camera demo (`site/demo/`), the dashboard viewer and generated translations. `localization/` holds the translation catalogs and the stdlib generator that renders them.

## Translations

`localization/locales.json` enables 41 locale choices (forty languages): en, es, fr, de, pt-BR, ja, ko, zh-Hans, ar, he, it, zh-Hant, pl, id, tr, ru, nl, vi, hi, sv, uk, cs, th, ro, fi, da, nb, hu, el, pt-PT, bg, sk, hr, lt, sr-Latn, sr-Cyrl, sl, et, ms, lv, fil. Each `localization/<locale>.json` contains 390 values for static copy, metadata, accessibility, browser-demo guidance/recovery/playback and download help. `en.json` is the English source and fallback; `context.json` describes each key; `slots.json`, `templates/` and `host-templates/` keep markup and links outside translated values. Language-picker labels, media notes and film captions come from the shared per-locale extras in `../localization/translations/<locale>-extras.json`; autonyms come from `../localization/LANGUAGES.json`. Follow `../localization/GLOSSARY.md`. Serbian ships in Latin (`sr-Latn`) and Cyrillic (`sr-Cyrl`).

`site/i18n/runtime.mjs` provides synchronous lookup, locale resolution, English fallback and Intl plural/number formatting; strings enter the page through textContent/setAttribute only. `localization/language-routing.js` is inlined on each page: an explicit locale URL always wins, a root visit uses a saved choice, then `navigator.languages`, then English. The demo never requests the camera during language detection.

## Regenerate and test (from the repository root)

```sh
python3 website/localization/build.py                 # rewrites website/site pages, captions, i18n/catalogs.mjs, sitemap.xml
python3 website/localization/build.py --host-output /tmp/zone-host   # optional: download-page beta.html + beta-page.mjs
python3 -m unittest discover -s website/localization -p 'test_*.py' -v
node --test website/localization/runtime.test.mjs website/localization/language-routing.test.mjs
```

The generator rejects key mismatches, empty values, changed named placeholders and missing plural fallbacks, and escapes HTML/attributes/structured data. Running it on this tree reproduces the committed `site/` files byte-for-byte.

## Publishing scope

`PUBLIC-ALLOWLIST.json` lists the files that make up the public site (home and 404 per locale plus shared assets). A full generation also rewrites the retained secondary templates (`alternatives`, `audiences`, `getting-started`), which are listed separately and are not part of the public deployment. This repository is source; it does not deploy the site.

Recorded videos, posters, images, the MediaPipe browser bundle/WASM and the face-landmark model are **not** included. See [ASSETS.md](ASSETS.md) to obtain them for local runs.
