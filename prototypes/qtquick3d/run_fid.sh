#!/bin/zsh
# CPU / RSS / frame stats for the fidelity build and the cost of each feature (no screen recording)
cd "$(dirname $0)/../.."
PY=.venv/bin/python
export BENCH_NOREC=1 BENCH_TRIES=6
$PY prototypes/qtquick3d/bench.py proto fid_full                                              # neutral tonemap + halo + glass + ink + metals
BENCH_DRAG=ldrag $PY prototypes/qtquick3d/bench.py proto fid_full_lightdrag
$PY prototypes/qtquick3d/bench.py proto fid_linear_nohalo --prop tonemap=linear --prop glowOn=false   # ~ the first report's pipeline + the new materials
$PY prototypes/qtquick3d/bench.py proto fid_neutral_nohalo --prop glowOn=false                       # + Neutral tonemap Effect
$PY prototypes/qtquick3d/bench.py proto fid_bloom --prop tonemap=bloom                               # ExtendedSceneEnvironment glow instead of Neutral
$PY prototypes/qtquick3d/bench.py proto fid_full_noshadow --no-shadow
