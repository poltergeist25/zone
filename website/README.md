# Website and browser demo

The 51 locales in `localization/locales.json` share the [language registry](../localization/LANGUAGES.json). Each locale JSON file contains page copy, metadata, accessibility labels and browser-demo messages. English provides fallback strings. Edit `c1.open_source` for the line below the download buttons and `c1.github` for the link label. The GitHub destination stays in `home.html`. `downloads.json` supplies both sets of direct download links.

The homepage uses the browser language on a root visit and respects explicit locale URLs. `language-routing.js` handles script and region matching. Demo initialization and language choice do not request camera access. The demo uses `site/i18n/runtime.mjs` and the generated catalogs. Captions and media descriptions use the [shared extras](../localization/translations/).

## Build from the repository root

```sh
python3 website/localization/build.py
python3 website/localization/build.py --host-output /tmp/zone-host
python3 -m unittest discover -s website/localization -p 'test_*.py' -v
node --test website/localization/*.test.mjs
python3 -m http.server --directory website/site 8000
```

The first command regenerates localized home and 404 pages, captions, runtime catalogs and sitemap. The second also renders the download host guide from `localization/download-help.json`. Privacy pages are included as localized HTML. The tests check generated output against the source tree, routing, translated demo controls and permission recovery. Open localhost on port 8000 for a local preview.

[Production paths](PUBLIC-ALLOWLIST.json) include optional assets. See [ASSETS.md](ASSETS.md) for missing media, fonts and inference dependencies. Deployment and download binaries are managed separately.
