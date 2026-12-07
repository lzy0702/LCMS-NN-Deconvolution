"""rdarows.py NAME ROOT SLOT: as rdascore.py, but keeps for every run (by index) the scorer's full
row records: rows of the reviewed table found (with the matched report) and not found, and the
reports not in the table. Row and run names are dropped; a row is identified by its mass and
retention time in the reviewed table. -> out/rda_rows/NAME.json     python -I -B rdarows.py gw5_A out/rda/gw5_A gw5"""
import json
import re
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
tmp = Path(tempfile.mkdtemp(prefix="rows_", dir=D / "out"))
try:
    rc = subprocess.run([PY, "-I", "-B", str(SP / "sw013/tools/score_vs_smi.py"), "--results", str(root), "--slot", slot,
                         "--out", str(tmp)], capture_output=True, text=True)
    if rc.returncode:
        sys.exit("scorer failed")
    files = {p.name: json.loads(p.read_text()) for p in tmp.glob("*.json")}
finally:
    shutil.rmtree(tmp, ignore_errors=True)


def clean(x):
    """Numbers and short neutral strings only; anything that could carry a run or sample name is dropped."""
    if isinstance(x, dict):
        return {k: clean(v) for k, v in x.items() if k not in ("label", "run", "file", "name", "sample")}
    if isinstance(x, list):
        return [clean(v) for v in x]
    if isinstance(x, str):
        for lab in labels:
            x = x.replace(lab, f"run {idx[lab]}")
        return re.sub(r"\d{6,}", "#", x)
    return x


out = {"name": name, "files": sorted(files), "keys": {n: sorted(d) if isinstance(d, dict) else type(d).__name__ for n, d in files.items()}}
s = files["summary.json"]
out["per_run"] = {}
for lab in s["per_run"]:
    k = idx[lab]
    out["per_run"][k] = {"counts": clean(s["per_run"][lab]), "T_not_found": clean(s["T_not_found"][lab]),
                         "unmatched_reports": clean(s["unmatched_reports"][lab])}
    for extra in ("matches", "pairs", "T_found", "found"):
        if extra in s and lab in s[extra]:
            out["per_run"][k][extra] = clean(s[extra][lab])
dst = D / "out/rda_rows"
dst.mkdir(parents=True, exist_ok=True)
(dst / f"{name}.json").write_text(json.dumps(out, indent=1, ensure_ascii=False))
print(name, "files", out["files"], "summary keys", out["keys"].get("summary.json"))
