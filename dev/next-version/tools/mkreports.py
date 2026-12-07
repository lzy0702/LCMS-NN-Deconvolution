"""mkreports.py: the reports not confirmed of out/pub/{RUN}_{gw5,gc5}.json (every configuration,
zero-signal rule off) as measure-stage records for dx-class/tools/evid.py: out/class/reports.json.
Method names are NET.CONFIG (gw5.base, gw5.A, gw5.Abg50, gw5.h, ...); i is the report's index.

    python -I -B mkreports.py
"""
import json
from pathlib import Path

D = Path("$SP/sw086/pre014")
reps = []
for run in ("HNC", "RNC", "RGA", "HGA"):
    for net in ("gw5", "gc5"):
        p = D / f"out/pub/{run}_{net}.json"
        if not p.exists():
            print("missing", p.name)
            continue
        d = json.loads(p.read_text())
        for cfg, rec in d["configs"].items():
            for i, q in enumerate(rec["off"]["reports"]):
                reps.append({"run": run, "method": f"{net}.{cfg}", "i": i, "mass": q["mass"], "rt": q["rt"],
                             "share_pct": q["pct"], "charges": q["charges"], "counted": True,
                             "classification": {"primary": q["primary"], "main_trace": q.get("main_trace") or {}},
                             "eic": None, "network_only": q["network_only"], "nosig": q.get("nosig")})
(D / "out/class").mkdir(parents=True, exist_ok=True)
(D / "out/class/reports.json").write_text(json.dumps({"reports": reps}))
print(len(reps), "records")
