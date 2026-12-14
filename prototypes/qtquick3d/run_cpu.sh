#!/bin/zsh
# CPU / RSS / in-process frame stats only (no screen recording: it shares the GPU/WindowServer with other workers' runs)
cd "$(dirname $0)/../.."
PY=.venv/bin/python
export BENCH_NOREC=1 BENCH_TRIES=6
$PY prototypes/qtquick3d/bench.py proto cpu_proto_default
BENCH_DRAG=ldrag $PY prototypes/qtquick3d/bench.py proto cpu_proto_lightdrag
$PY prototypes/qtquick3d/bench.py proto cpu_proto_noshadow --no-shadow
$PY prototypes/qtquick3d/bench.py proto cpu_proto_msaa0_noshadow --msaa 0 --no-shadow
$PY prototypes/qtquick3d/bench.py proto cpu_proto_qquickview --host window
BENCH_WARM=35 $PY prototypes/qtquick3d/bench.py app cpu_app
