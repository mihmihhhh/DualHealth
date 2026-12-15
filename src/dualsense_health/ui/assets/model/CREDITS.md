# 3D model credits

`dualsense.glb`

This work is based on "Playstation 5 Dualsense" (https://sketchfab.com/3d-models/playstation-5-dualsense-878c1f882808477ab81c2fe86d5a3936) by AHarmlessPotato (https://sketchfab.com/AHarmlessPotato) licensed under CC-BY-4.0 (http://creativecommons.org/licenses/by/4.0/)

Modified: split into moving parts, rigged pivots, new materials, emissive lights, back label.

Build: `tools/model3d/blender/build.py` + `export.py` (Blender 5.2.3, headless). Licence text of the download:
`~/side-projects/dualsense-3d-src/sketchfab_878c1f/license.txt` (outside the repo).

The earlier code-only SDF model (`dualsense_sdf_v0.glb`, no third-party content) and the Blender backups v1-v9c are
not shipped; they live in `~/side-projects/dualsense-3d-src/archive/model_backups/` (README there).

Trademarks: the SONY / PlayStation logos and the regulatory back label are reproduced for this personal app only.
Remove or replace them before any public release (docs/PROJECT_NOTES.md §20.4).

Textures: the shipped `dualsense.glb` has 2K textures (made from the 4K original by `tools/model3d/shrink_textures.py`;
geometry and materials are identical). The 4K original (`assets/model-hd/dualsense_4k.glb`, not in the app bundle) is the
optional "High-detail textures" download in Settings and carries the same credit and licence.
