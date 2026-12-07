"""rdascore.py NAME ROOT SLOT: score RDa results ROOT/run<k>/results.json (保密项目1, runs by index)
against the reviewed table with the 0.1.3 validation's scorer (sw013/tools/score_vs_smi.py, merged
basis primary: an adduct form the software identifies counts into its parent), over the runs
present in ROOT. The scorer's own output (which names the runs) goes to a temporary folder that is
removed; what is kept, out/rda_score/NAME.json, names runs by index only.

    python -I -B rdascore.py gw5_A out/rda/gw5_A gw5
"""
import json
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

SP = Path("$SP")
D = SP / "sw086/pre014"
PY = "/home/user/LCMS-NN-Deconvolution/.venv/bin/python"
name, root, slot = sys.argv[1], Path(sys.argv[2]), sys.argv[3]
labels = json.loads((SP / "compare_mi/inputs/software.json").read_text())["runs"]
idx = {lab: k for k, lab in enumerate(labels, 1)}
tmp = Path(tempfile.mkdtemp(prefix="score_", dir=D / "out"))
try:
    rc = subprocess.run([PY, "-I", "-B", str(SP / "sw013/tools/score_vs_smi.py"), "--results", str(root), "--slot", slot,
                         "--out", str(tmp)], capture_output=True, text=True)
    if rc.returncode:
        sys.exit("scorer failed (its message is not copied: it may name runs)")
    s = json.loads((tmp / "summary.json").read_text())
finally:
    shutil.rmtree(tmp, ignore_errors=True)


def slim(b):
    per = {}
    for lab, c in b["per_run"].items():
        k = idx[lab]
        per[k] = {"T": c["T"], "found": c["found"], "reports": c["reports"], "matched_reports": c["matched_reports"],
                  "not_in_table": c["reports"] - c["matched_reports"], "duplicate": c["duplicate_reports"],
                  "adduct": c["adduct_reports"], "unexplained": c["unexplained_reports"],
                  "missed_rows": [{kk: x.get(kk) for kk in ("row", "match_mass", "mass", "rt", "pct", "smi_pct") if kk in x}
                                  if isinstance(x, dict) else x for x in b["T_not_found"][lab]],
                  "unmatched": [{kk: x.get(kk) for kk in ("mass", "rt", "percent", "class", "kind", "why") if kk in x}
                                if isinstance(x, dict) else x for x in b["unmatched_reports"][lab]]}
    t = b["totals"]
    return {"strict": b["strict"], "lenient": b["lenient"],
            "totals": {**t, "not_in_table": t["reports"] - t["matched_reports"]}, "per_run": per}


out = {"name": name, "slot": slot, "runs": s["runs"], "merged": slim(s), "base_basis": slim(s["other_basis"])}
dst = D / "out/rda_score"
dst.mkdir(parents=True, exist_ok=True)
(dst / f"{name}.json").write_text(json.dumps(out, indent=1, ensure_ascii=False))
t = out["merged"]["totals"]
print(f"{name}: runs {out['runs']}; found {t['found']}/{t['T']}; reports {t['reports']}, not in the table "
      f"{t['not_in_table']} (adduct {t['adduct_reports']}, duplicate {t['duplicate_reports']}, unexplained "
      f"{t['unexplained_reports']}); strict F1 {out['merged']['strict']['F1']:.3f}")
