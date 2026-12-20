# Optional website assets (not bundled)

These files are referenced by `site/` but are not in this repository. Without them the pages still render: videos and posters fail to load, and the browser demo reports that it is unavailable.

## Recorded media and images (already published on zoneatwork.com)

They are the copyrighted Zone marketing media. They are not covered by the MIT licence; download them only for local development. Fetch each from the same path on the public site into the same path under `website/site/`, for example:

```sh
cd website/site
for p in \
  assets/mateo-morning.webp \
  c1/assets/hero-c1-3504.webp \
  assets/mateo-morning-good-pixels.webp \
  sprint-20261026/mateo/slouch-demo-v1/mateo-measured-dashboard-loop-v5.mp4 \
  sprint-20261026/mateo/slouch-demo-v1/mateo-measured-dashboard-loop-v5-poster.jpg \
  sprint-20261026/stand-tall-site-v4/stand-tall-site-v4.mp4 \
  sprint-20261026/stand-tall-site-v4/stand-tall-site-v4-poster.jpg; do
  mkdir -p "$(dirname "$p")" && curl -fsSLo "$p" "https://zoneatwork.com/$p"; done
```

The site also uses Fraunces and Manrope. For matching typography, fetch `c1/assets/Fraunces.ttf` and `c1/assets/Manrope.ttf` from the same site into the corresponding local paths. The SIL Open Font License texts are included in `site/c1/assets/`.

## Browser demo vendor files (`site/demo/vendor/`)

`site/demo/face-worker.js` loads `./vendor/vision_bundle.mjs`, `./vendor/wasm/` and `./vendor/face_landmarker.task`.

- `vision_bundle.mjs` and `wasm/`: from the npm package `@mediapipe/tasks-vision` (`npm pack @mediapipe/tasks-vision@0.10.32`, then copy `package/vision_bundle.mjs` and `package/wasm/`). Use the release matching MediaPipe 0.10.32, which the Windows app pins in `windows/requirements.txt`. Licence: Apache-2.0 (see `windows/packaging/modelnotices/mediapipe-LICENSE.txt`, `Apache-2.0.txt` and `NOTICE.txt`).
- `face_landmarker.task`: https://storage.googleapis.com/mediapipe-models/face_landmarker/face_landmarker/float16/1/face_landmarker.task. Its pinned digest, model cards and licence records are in `windows/packaging/modelnotices/components.json`; verify with `shasum -a 256`. Licence: Apache-2.0.

`.gitignore` excludes these locations so that downloaded assets are not committed.

The browser runtime and model notices are retained in [notices/](notices/).
