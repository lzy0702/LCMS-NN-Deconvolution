"""sw_only.py SMI.TSV RESULTS.json PEPSCORE.json RATIO: software species the analyst did not
write down (same matching as smi_vs_software --forms, 15 ppm, 0.5 Da, 0.3 min), with the
pepscore class of each and its RT distance from the target."""
import csv, json, sys
rows = []
for r in csv.DictReader(open(sys.argv[1]), delimiter="\t"):
    try:
        m = float(r["M_mono"])
    except ValueError:
        continue
    rts = [float(x) for x in r["rt_window"].split("-") if x.strip()]
    rows.append((m, m * (1 + float(sys.argv[4])), rts))
sp = json.load(open(sys.argv[2]))["species"]
ps = json.load(open(sys.argv[3]))
cls = {(round(x["mass_average"] or 0, 3), round(x["rt"] or 0, 4)): x["class"] for x in ps["rows"]}
trt = ps["target"]["rt"]
OFF = [0.0, 21.981944, 37.955882, 43.963888, 59.937826]
hit = set()
for m, a, rts in rows:
    for i, s in enumerate(sp):
        if rts and s.get("rt_apex") is not None and min(abs(x - s["rt_apex"]) for x in rts) > 0.3:
            continue
        if any((s.get("mass_mono") and abs(m - d - s["mass_mono"]) / s["mass_mono"] * 1e6 <= 15)
               or (s.get("mass_average") and abs(a - d - s["mass_average"]) <= 0.5) for d in OFF):
            hit.add(i); break
only = [s for i, s in enumerate(sp) if i not in hit]
from collections import Counter
c = Counter(cls.get((round(s.get("mass_average") or s.get("mass") or 0, 3), round(s.get("rt_apex") or 0, 4)), "?") for s in only)
far = sum(abs((s.get("rt_apex") or trt) - trt) > 0.3 for s in only)
print(len(only), "software-only;", dict(c), "; >0.3 min from target:", far)
wins = sorted({tuple(rts) for _, _, rts in rows if len(rts) == 2})
inside = [s for s in only if s.get("rt_apex") is not None and any(a <= s["rt_apex"] <= b for a, b in wins)]
ci = Counter(cls.get((round(s.get("mass_average") or s.get("mass") or 0, 3), round(s.get("rt_apex") or 0, 4)), "?") for s in inside)
print("   inside an analyst window:", len(inside), dict(ci), "windows", wins)
