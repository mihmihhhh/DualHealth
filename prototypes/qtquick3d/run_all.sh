#!/bin/zsh
# sequential same-method runs; each waits for other workers' windows to be gone (bench.wait_clear) and records contamination
cd "$(dirname $0)/../.."
PY=.venv/bin/python
$PY prototypes/qtquick3d/bench.py proto proto_default
BENCH_DRAG=ldrag $PY prototypes/qtquick3d/bench.py proto proto_lightdrag
$PY prototypes/qtquick3d/bench.py proto proto_msaa0_noshadow --msaa 0 --no-shadow
$PY prototypes/qtquick3d/bench.py proto proto_qquickview --host window
BENCH_WARM=35 $PY prototypes/qtquick3d/bench.py app app_run2
