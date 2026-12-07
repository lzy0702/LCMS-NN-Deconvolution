"""rdacmp.py: is this directory's base rerun of an RDa run (out/rda/EST_base/runK, private src at
cc41c38 + options off) the same result as the 0.1.3 validation's (out/rda_ref/EST/runK, made from
e8871ac)? Compares the species lists (mass, rt, percent, charges).   python -I -B rdacmp.py"""
import json
import os
from pathlib import Path

D = Path("$SP/sw086/pre014")
for est in ("gw5", "gc5"):
    for k in range(1, 12):
        a, b = D / f"out/rda/{est}_base/run{k}/results.json", D / f"out/rda_ref/{est}/run{k}/results.json"
        if not a.exists():
            continue
        A, B = json.load(open(a)), json.load(open(b))
        key = lambda s: (round(s["mass"], 3), round(s.get("rt", s.get("rt_apex", 0)), 3))  # noqa: E731
        sa, sb = {key(s): s for s in A["species"]}, {key(s): s for s in B["species"]}
        same = set(sa) & set(sb)
        diff = [k2 for k2 in same if json.dumps(sa[k2], sort_keys=True) != json.dumps(sb[k2], sort_keys=True)]
        print(f"{est} run {k}: mine {len(sa)} species, validation {len(sb)}; same mass and rt {len(same)}; "
              f"of them records differing {len(diff)}; only mine {len(set(sa) - set(sb))}; only validation {len(set(sb) - set(sa))}")
        if diff:
            x, y = sa[diff[0]], sb[diff[0]]
            print("   first difference:", {q: (x.get(q), y.get(q)) for q in x if x.get(q) != y.get(q)}.__repr__()[:300])
