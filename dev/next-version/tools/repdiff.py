"""repdiff.py NAME_A NAME_B: reports not in the reviewed table (out/rda_rows/NAME.json: unmatched_reports) that
one configuration has and the other has not, by run index (matched within 1.5 Da and 0.15 min).
    python -I -B repdiff.py gw5_A gw5_A@r90"""
import json
import sys
from pathlib import Path

D = Path("$SP/sw086/pre014/out/rda_rows")
a, b = (json.loads((D / f"{n}.json").read_text())["per_run"] for n in sys.argv[1:3])


def desc(u):
    le = u.get("lenient") or {}
    return f"{u['mass']:.2f} Da, {u['rt']:.2f} min, {u['percent']:.2f} % ({le.get('class', 'unexplained')}: {str(le.get('text', ''))[:90]})"


for k in sorted(a, key=int):
    ua, ub = a[k]["unmatched_reports"], b[k]["unmatched_reports"]
    same = lambda x, y: abs(x["mass"] - y["mass"]) <= 1.5 and abs(x["rt"] - y["rt"]) <= 0.15  # noqa: E731
    for u in ua:
        if not any(same(u, v) for v in ub):
            print(f"run {k}: only {sys.argv[1]}: {desc(u)}")
    for v in ub:
        if not any(same(u, v) for u in ua):
            print(f"run {k}: only {sys.argv[2]}: {desc(v)}")
