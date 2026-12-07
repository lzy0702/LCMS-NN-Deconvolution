"""timesum.py: item 6 table from out/time/time_*.json (ptime.py).   python -I -B timesum.py"""
import json
import statistics
from pathlib import Path

D = Path("$SP/sw086/pre014")
print("| run | net | base: seconds (3 runs), median | rule A: seconds, median | mode h: seconds, median | A / base | h / base | "
      "species 1000-10000 Da base / A / h | comb warm-up s |")
print("| --- | --- | --- | --- | --- | --- | --- | --- | --- |")
for p in sorted((D / "out/time").glob("time_*.json")):
    d = json.loads(p.read_text())
    by = {c: [m for m in d["measurements"] if m["config"] == c] for c in ("base", "A", "h")}
    if not all(len(v) >= 1 for v in by.values()):
        continue
    med = {c: statistics.median(m["seconds"] for m in v) for c, v in by.items()}
    cell = lambda c: f"{', '.join(format(m['seconds'], '.1f') for m in by[c])}; **{med[c]:.1f}**"  # noqa: E731
    ns = " / ".join("/".join(sorted({str(m["n_species"]) for m in by[c]})) for c in ("base", "A", "h"))
    print(f"| {d['key']} | {d['label'].upper()} | {cell('base')} | {cell('A')} | {cell('h')} | {med['A'] / med['base']:.2f} | "
          f"{med['h'] / med['base']:.2f} | {ns} | {d['warmup_comb_s']} |")
