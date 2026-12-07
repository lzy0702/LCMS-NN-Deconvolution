"""udiff.py NAME_A NAME_B [--md LABEL]: every report (the scorer's: out/rda_rows/NAME.json, matched pairs that are
reports and unmatched reports) that one configuration has and the other has not, by run index (same report:
within 1.5 Da and 0.15 min), with what the scorer makes of it.
    python -I -B udiff.py gw5_base gw5_base@u123"""
import json
import sys
from pathlib import Path

D = Path("$SP/sw086/pre014/out/rda_rows")
na, nb = sys.argv[1:3]
md = sys.argv[4] if len(sys.argv) > 4 and sys.argv[3] == "--md" else None
a, b = (json.loads((D / f"{n}.json").read_text())["per_run"] for n in (na, nb))


def reports(r):
    out = []
    for p in r["pairs"]:
        if p.get("sw_mass") is not None and p.get("sw_is_report"):
            out.append({"mass": p["sw_mass"], "rt": p["sw_rt"], "percent": p["sw_percent"],
                        "what": f"reviewed row {p['smi_row']} ({p['category']}, {p['smi_mass']:.2f} Da, {p['smi_rt']} min, {p['smi_pct']} %)"
                                + ("" if p.get("found") else " [pair not counted as found]")})
    for u in r["unmatched_reports"]:
        le = u.get("lenient") or {}
        out.append({"mass": u["mass"], "rt": u["rt"], "percent": u["percent"],
                    "what": f"not in the table: {le.get('class') or 'unexplained'}" + (f" ({str(le.get('text'))[:80]})" if le.get("text") and le.get("class") else "")})
    return out


same = lambda x, y: abs(x["mass"] - y["mass"]) <= 1.5 and abs(x["rt"] - y["rt"]) <= 0.15  # noqa: E731
n = 0
for k in sorted(a, key=int):
    ra, rb = reports(a[k]), reports(b[k])
    for side, x_, y_ in ((na, ra, rb), (nb, rb, ra)):
        for u in x_:
            if not any(same(u, v) for v in y_):
                n += 1
                if md:
                    print(f"| {md} | {k} | {'added' if side == nb else 'gone'} | {u['mass']:.2f} | {u['rt']:.2f} | {u['percent']:.2f} | {u['what']} |")
                else:
                    print(f"run {k}: only {side}: {u['mass']:.2f} Da, {u['rt']:.2f} min, {u['percent']:.2f} %: {u['what']}")
if not n and md:
    print(f"| {md} | - | none | | | | |")
