"""Colourway completeness audit: does the native viewer apply EVERY key of EVERY colourway JSON the master applies?

    uv run python prototypes/qtquick3d/audit.py [--md OUT.md]        exit 1 on any FAIL / unknown key / member-count mismatch

1. enumerates every (group, key) of web/colourways/*.json independently of the viewer (known-key whitelist: an unknown key = FAIL);
2. computes the master's group membership from the GLB + the GROUPS table parsed out of colourway.js (nearest named ancestor x material name)
   and compares the per-group mesh counts with the viewer's (no member left at its glTF default because it was not claimed);
3. launches the viewer, applies each colourway and READS BACK every material property (viewer.qml audit()): colours, map, roughness, metalness,
   clearcoat(+roughness), opacity/blend, metal_map, ink / ink_by_node, logo pieces, symbol_tint, lightbar emissive. Slots still holding the glTF
   material are failures.
"""
from __future__ import annotations
import json, os, re, struct, subprocess, sys, time
from pathlib import Path

HERE = Path(__file__).resolve().parent
REPO = HERE.parent.parent
CW = REPO / "src/dualsense_health/ui/view3d/web/colourways"
JS = REPO / "src/dualsense_health/ui/view3d/web/js/colourway.js"
GLB = REPO / "src/dualsense_health/ui/assets/model/dualsense.glb"
WORK = Path("/tmp/dsq3d")
KNOWN = {"color", "texture", "roughness", "metalness", "clearcoat", "clearcoat_roughness", "opacity", "metal_map", "ink", "ink_by_node", "logo", "_target"}
TOP = {"name", "label", "_doc", "symbol_tint", "groups"}


def master_groups():
    src = JS.read_text()
    body = src[src.index("export const GROUPS = {"):]
    body = body[:body.index("\n};")]
    consts = {"FACE": ["btn_cross", "btn_circle", "btn_square", "btn_triangle"], "DPAD": ["dpad_up", "dpad_down", "dpad_left", "dpad_right"]}
    out = {}
    for m in re.finditer(r"^\s*(\w+): \[(.*?)\],?\s*(?://.*)?$", body, re.M):
        g, rest = m.group(1), m.group(2)
        lists = re.findall(r"(\[[^\]]*\]|FACE|DPAD)", rest)
        def parse(x):
            return consts[x] if x in consts else re.findall(r'"([^"]+)"', x)
        if len(lists) == 2:
            out[g] = (parse(lists[0]), parse(lists[1]))
    return out


def master_counts(groups):
    f = GLB.read_bytes(); l = struct.unpack("<I", f[12:16])[0]; j = json.loads(f[20:20 + l])
    nodes = j["nodes"]; parent = {}
    for i, n in enumerate(nodes):
        for c in n.get("children", []):
            parent[c] = i
    node_set = {x for nl, _ in groups.values() for x in nl}
    counts = {g: 0 for g in groups}
    for i, n in enumerate(nodes):
        if "mesh" not in n:
            continue
        a = i
        while a is not None and nodes[a]["name"] not in node_set:
            a = parent.get(a)
        if a is None:
            continue
        for pr in j["meshes"][n["mesh"]]["primitives"]:
            mat = j["materials"][pr["material"]]["name"]
            for g, (nl, ml) in groups.items():
                if nodes[a]["name"] in nl and mat in ml:
                    counts[g] += 1
                    break
    return counts


def run_viewer():
    WORK.mkdir(exist_ok=True)
    for f in ("cmd", "audit.json"):
        (WORK / f).unlink(missing_ok=True)
    env = dict(os.environ, Q3D_POS="1500,100")
    p = subprocess.Popen([sys.executable, str(HERE / "viewer.py"), "--bench", "--host", "window", "--pos", "1500,100"], env=env,
                         stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    try:
        time.sleep(8)
        (WORK / "cmd").write_text("audit")
        for _ in range(60):
            time.sleep(0.5)
            if (WORK / "audit.json").exists() and (WORK / "audit.json").stat().st_size > 10:
                time.sleep(0.3)
                return json.loads((WORK / "audit.json").read_text())
        raise SystemExit("viewer produced no audit.json")
    finally:
        (WORK / "cmd").write_text("quit")
        time.sleep(0.5)
        p.kill()


def main():
    md = sys.argv[sys.argv.index("--md") + 1] if "--md" in sys.argv else None
    problems = []
    # 1. keys per colourway, independently
    src = {}
    for f in sorted(CW.glob("*.json")):
        d = json.loads(f.read_text())
        for k in d:
            if k not in TOP:
                problems.append(f"{d['name']}: unknown top-level key {k}")
        for g, spec in d["groups"].items():
            for k in spec:
                if k not in KNOWN:
                    problems.append(f"{d['name']}: {g}.{k} unknown key")
        src[d["name"]] = d
    # 2. membership
    mg = master_groups()
    mc = master_counts(mg)
    res = run_viewer()
    by = {r["name"]: r for r in res}
    vc = res[0]["counts"]
    member_rows = []
    for g in mg:
        used = any(g in d["groups"] for d in src.values())
        ok = mc[g] == vc.get(g, 0)
        member_rows.append((g, mc[g], vc.get(g, 0), ok, used))
        if used and not ok:
            problems.append(f"membership {g}: master {mc[g]} meshes, viewer {vc.get(g, 0)}")
    # 3. per colourway
    lines = ["| colourway | keys applied / total | n/a (doc / no mesh / null) | FAIL |", "|---|---|---|---|"]
    detail = []
    for name in src:
        ks = by[name]["keys"]
        ok = sum(k["s"] == "ok" for k in ks)
        fail = [k for k in ks if k["s"] == "FAIL"]
        na = sum(k["s"] in ("doc", "nomember", "nullkey") for k in ks)
        total = ok + len(fail)
        lines.append(f"| {name} | {ok} / {total} | {na} | {len(fail)} |")
        for k in fail:
            detail.append(f"{name}: {k['g']}.{k['k']}: {k['m']}")
        problems += [f"{name}: {k['g']}.{k['k']}: {k['m']}" for k in fail]
    out = ["# Colourway completeness audit", "", *lines, "", "Group membership (master from GLB + colourway.js vs viewer):", "",
           "| group | master meshes | viewer meshes | |", "|---|---|---|---|"]
    out += [f"| {g} | {a} | {b} | {'ok' if ok else 'MISMATCH'}{'' if used else ' (unused by every JSON)'} |" for g, a, b, ok, used in member_rows]
    if problems:
        out += ["", "PROBLEMS:", *[f"- {p}" for p in problems]]
    else:
        out += ["", "No problems: every key of every colourway is applied."]
    text = "\n".join(out)
    print(text)
    if md:
        Path(md).write_text(text + "\n")
    sys.exit(1 if problems else 0)


main()
