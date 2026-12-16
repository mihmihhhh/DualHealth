# High-detail textures (optional 4K model)

The app ships `dualsense.glb` with 2K textures (10 MB, ~106 MB decoded). The original 4K model
(`assets/model-hd/dualsense_4k.glb`, 17.2 MB, ~219 MB decoded) is an optional download: Settings > This app >
"High-detail textures". Off by default; switching it on downloads the file once into the app's data folder
(`<data dir>/models/dualsense_4k.glb`), checks its SHA-256 and reloads the 3D view with it. Switching it off removes the
file and goes back to the bundled model. Code: `src/dualsense_health/ui/view3d/hdmodel.py`; the viewer picks the file in
`widget.model_file()` (used by `resolve()`).

## Publishing the asset (the owner does this; the app never uploads anything)

The URL in code (`hdmodel.HD_URL`) is a GitHub release asset:

    https://github.com/mihmihhhh/DualHealth/releases/download/hd-textures-v1/dualsense_4k.glb

1. The repo must be public (checked 2026-12-14: it is PRIVATE, so today the URL answers 404 to everyone, and the row would say "aren't published yet"). The app downloads without credentials; for a private repo host the file elsewhere (any HTTPS URL) and change `HD_URL`.
2. Create a release tagged `hd-textures-v1` and attach `assets/model-hd/dualsense_4k.glb` under that exact file name, e.g.
   `gh release create hd-textures-v1 assets/model-hd/dualsense_4k.glb --title "High-detail textures v1" --notes "4K textures for DualHealth"`.
3. `shasum -a 256 assets/model-hd/dualsense_4k.glb` must equal `hdmodel.HD_SHA256` (a test holds the repo file and the
   constant together). If the model changes, publish a new tag (`hd-textures-v2`), update `HD_URL`, `HD_SHA256`, `HD_BYTES`.
4. Until then the row answers "The sharper textures aren't published yet. The standard textures stay on."

## Development / tests

`DSH_HD_URL` (any URL, `file://` included) and `DSH_HD_SHA256` replace the address and checksum for that run only. Without
`DSH_HD_URL` the shipped constants apply and the address must be `https://`.

## Privacy

This is one of two places the app contacts the network, and only after the person switches the row on. (The other is
"Check for updates", `update_check.py`: one request for the latest release, when its button is pressed, or at most once a day if the person switched on "Tell me when a new version is out", `update_notice.py`.) The request
carries no account, id or settings (a generic user agent, "DualHealth"). `tests/test_about.py` allow-lists exactly these two
files. The welcome notice, PRIVACY.md and README name both: "two optional network actions, both only when you press them;
nothing about you is sent".
