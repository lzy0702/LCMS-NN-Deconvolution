"""capsum.py: the real-envelope table of recipe4/eval_gpu5/tools/bars8.py (same sets, same
weighting: intensity-weighted share read right, each envelope the same) from out/cap/real_env.json,
for the plain estimators and the rule estimators of caprun.py; beside the share read right, the
share with no vote and the share with a wrong vote (from the tool's "cat" sums). And the lone
envelopes of out/cap/blindspot.md (15 cases: 4512.8 Da z = 2-6 and 1884.5 Da z = 2-4, lone and
with z+1 at 0.25), as bars8 counts them.

    python -I -B capsum.py
"""
import json
import re
from pathlib import Path

import numpy as np

SP = Path("$SP")
D = SP / "sw086/pre014"
CATS = ("right", "z1", "harmonic", "neighbour", "higher", "lower", "none")
vis = {(r["run"], r["species"], r["z"]): r["vis"] for r in json.load(open(SP / "nnwin/out/fovvar_rows.json"))}
d = json.load(open(D / "out/cap/real_env.json"))
envs = [e for e in d["envelopes"] if not e.get("no_region") and e.get("home") and e["kind"] in ("paper", "si")]
z2 = [e for e in envs if e["z"] >= 2 and e["w_int"] > 0]
z1 = [e for e in envs if e["z"] == 1 and e["w_int"] > 0]
V = lambda e: vis.get((e["run"], e["species"], e["z"]), {"V0": float("nan"), "V4": float("nan")})  # noqa: E731
sets = {"all z>=2": z2, "rung S/N>=100": [e for e in z2 if V(e)["V0"] >= 100],
        "IPRPLC_GalNAc z>=2": [e for e in z2 if e["run"] == "IPRPLC_GalNAc"],
        "IPHILIC_GalNAc z>=2": [e for e in z2 if e["run"] == "IPHILIC_GalNAc"],
        "z=1": z1, "V0-rungless": [e for e in z2 if V(e)["V0"] == 0],
        "rungless everywhere": [e for e in z2 if V(e)["V4"] == 0],
        "species >= 5 kDa z>=2": [e for e in z2 if e.get("mass", 0) >= 5000]}
missing = sum(1 for e in z2 if (e["run"], e["species"], e["z"]) not in vis)
print(f"envelopes: {len(envs)} scored (z>=2 {len(z2)}, z=1 {len(z1)}); without a rung record {missing}")
out = {}
for what, fn in (("right", lambda e, est: e[f"acc_int:{est}"] / e["w_int"]),
                 ("no vote", lambda e, est: e[f"cat:{est}"][CATS.index("none")] / e["w_int"]),
                 ("wrong vote", lambda e, est: (e["w_int"] - e[f"acc_int:{est}"] - e[f"cat:{est}"][CATS.index("none")]) / e["w_int"])):
    print(f"\n{what} (intensity-weighted share, each envelope the same):")
    print("| estimator | " + " | ".join(f"{k} ({len(v)})" for k, v in sets.items()) + " |")
    print("| --- |" + " --- |" * len(sets))
    for est in d["estimators"]:
        vals = {k: (float(np.mean([fn(e, est) for e in v])) if v else None) for k, v in sets.items()}
        out.setdefault(est, {})[what] = vals
        print(f"| {est} | " + " | ".join("-" if x is None else f"{x:.2f}" for x in vals.values()) + " |")
bl = D / "out/cap/blindspot.md"
if bl.exists():
    lines = [ln for ln in bl.read_text().splitlines() if ln.startswith("|")]
    head = [c.strip() for c in lines[0].strip("|").split("|")]
    lone, extra = {}, {}
    for ln in lines[2:]:
        c = [x.strip() for x in ln.strip("|").split("|")]
        m = re.match(r"z=(\d+)", c[1])
        if not m:
            continue
        want, mass = int(m.group(1)), c[0]
        for name, cell in zip(head[2:], c[2:]):
            got = int(cell.split()[0]) if cell and cell.split()[0].lstrip("-").isdigit() else None
            tgt = lone if mass.startswith(("4512", "1884")) else extra.setdefault(mass, {})
            r = tgt.setdefault(name, [0, 0, []])
            r[0] += int(got == want)
            r[1] += 1
            if "+" not in c[1]:
                r[2].append(got)
    print("\nlone envelopes (right / cases; the answers for the lone states in order):")
    for name, (k, n, seq) in lone.items():
        print(f"  {name}: {k}/{n}; {seq}")
        out.setdefault(name, {})["lone"] = [k, n]
    for mass, dd in extra.items():
        print(f"  {mass} Da: " + "; ".join(f"{name} {r[2]} {r[0]}/{r[1]}" for name, r in dd.items()))
(D / "out/cap/capsum.json").write_text(json.dumps(out, indent=1))
