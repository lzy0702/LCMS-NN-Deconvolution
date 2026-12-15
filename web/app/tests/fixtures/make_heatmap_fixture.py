"""Write heatmap_fixture.js, the test data of the 2D map page (heatmap_harness.html), from a small
synthetic run processed by ``lcmsdeconv.web.api.Session``.

    python -I web/app/tests/fixtures/make_heatmap_fixture.py [WORK_DIR] [--out web/app/tests/fixtures/heatmap_fixture.js]

The page tests make the file themselves when it is missing (fixtures/ensure_fixtures.mjs).
WORK_DIR is any scratch folder outside the repository (default: a temporary folder, removed
afterwards). The run is made there with

    lcmsdeconv synth --preset protein --peaks 3 --minutes 3 --rate 1 --seed 3 --out WORK_DIR/protein

then opened and processed with the bundled method rplc_pos_protein (no overrides), as
``lcmsdeconv process run.mzML --method rplc_pos_protein`` does; the view store is taken after
processing. This takes about a quarter of a minute. The output is byte-for-byte the same on every
run (no timing fields). The package is imported from this working tree's src/ (also when another
copy is installed), with at most two threads for numpy and the network.

To keep the file small (under 1.5 MB) the scans are thinned: the points above a fraction of the
run's highest point, and their direct neighbours, are kept (a thresholded profile, as many
instruments write). m/z go in as float32, intensities as float32, both base64 encoded.
The result bundle keeps what the map reads: the run's facts, the method text and, per species, its
name, masses, times, percent, charge states (m/z and status) and the comb's isotope span.
"""

from __future__ import annotations

import argparse
import base64
import json
import os
import subprocess
import sys
import tempfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
REPO = HERE.parents[3]
THREADS = "2"
for _k in ("OMP_NUM_THREADS", "OPENBLAS_NUM_THREADS", "MKL_NUM_THREADS", "NUMEXPR_NUM_THREADS"):
    os.environ.setdefault(_k, THREADS)
if (REPO / "src" / "lcmsdeconv").is_dir() and str(REPO / "src") not in sys.path:
    sys.path.insert(0, str(REPO / "src"))   # this working tree's package, not another installed one
# the synthetic run is made by the package's command line, in a child process of this Python
SYNTH_CODE = ("import sys; sys.path.insert(0, {src!r}); from lcmsdeconv.cli import main; main()"
              .format(src=str(REPO / "src")))

import numpy as np  # noqa: E402  (after the thread limits)

SYNTH_ARGS = ("--peaks", "3", "--minutes", "3", "--rate", "1", "--seed", "3")
KEEP_FRACTION = 0.006   # points above this share of the run's highest point are kept


def b64(arr: np.ndarray) -> str:
    return base64.b64encode(np.ascontiguousarray(arr).tobytes()).decode("ascii")


def thin(store: dict) -> dict:
    rt = np.asarray(store["rt"], dtype=np.float64)
    pol = np.asarray(store["pol"], dtype=np.int8)
    off = np.asarray(store["off"], dtype=np.int64)
    mz = np.asarray(store["mz"], dtype=np.float64)
    inten = np.asarray(store["inten"], dtype=np.float32)
    keep_mz, keep_y, new_off = [], [], [0]
    level = KEEP_FRACTION * float(inten.max()) if inten.size else 0.0
    for i in range(rt.size):
        a, b = int(off[i]), int(off[i + 1])
        y = inten[a:b]
        if y.size == 0:
            new_off.append(new_off[-1])
            continue
        k = y > level
        k = k | np.roll(k, 1) | np.roll(k, -1)   # and the direct neighbours
        keep_mz.append(mz[a:b][k])
        keep_y.append(y[k])
        new_off.append(new_off[-1] + int(k.sum()))
    mzk = np.concatenate(keep_mz) if keep_mz else np.zeros(0)
    yk = np.concatenate(keep_y) if keep_y else np.zeros(0, dtype=np.float32)
    return {
        "n_scans": int(rt.size), "n_points": int(mzk.size), "n_points_full": int(mz.size),
        "kind": store.get("kind", "profile"),
        "rt": b64(rt.astype(np.float64)), "pol": b64(pol.astype(np.int8)),
        "off": b64(np.asarray(new_off, dtype=np.uint32)),
        "mz": b64(mzk.astype(np.float32)), "inten": b64(yk.astype(np.float32)),
    }


SPECIES_KEYS = ("id", "name", "mass", "mass_type", "mass_mono", "mass_average", "polarity",
                "rt_apex", "rt_start", "rt_end", "area", "percent", "percent_base", "in_table",
                "charges_listed", "charges_unconfirmed", "adducts", "adduct_form_of", "adduct_form",
                "compound_class")


def without_timings(d: dict) -> dict:
    """The dict without its timing fields (read_s and the like), so that the file is the same on
    every run of this script."""
    return {k: v for k, v in d.items()
            if not (k.endswith("_s") or k.endswith("_ms") or k in ("timing", "timings", "elapsed"))}


def slim_bundle(bundle: dict) -> dict:
    species = {}
    for sid, sp in bundle["species"].items():
        out = {k: sp.get(k) for k in SPECIES_KEYS}
        view = sp.get("view") or {}
        out["view"] = {
            "rt_window": view.get("rt_window"),
            "states": [{k: st.get(k) for k in ("z", "mz", "mz_lo", "mz_hi", "status")}
                       for st in view.get("states") or []],
            "comb": [{"z": c.get("z"), "mz": c.get("mz"),
                      "isotopes": [min(c["isotopes"]), max(c["isotopes"])] if c.get("isotopes") else []}
                     for c in view.get("comb") or []],
        }
        species[sid] = out
    run = without_timings(bundle["run"])
    run["file"] = "run.mzML"
    run.pop("fingerprint", None)
    return {"schema": bundle.get("schema"), "run": run,
            "method": {"name": bundle["method"]["name"], "yaml": bundle["method"]["yaml"]},
            "species": species, "species_order": bundle.get("species_order") or [],
            "merged": bundle.get("merged", False)}


def limit_threads() -> None:
    """At most THREADS threads in onnxruntime too (its sessions take no environment variable)."""
    try:
        import onnxruntime as ort
    except ImportError:
        return
    if getattr(ort.InferenceSession, "_fixture_limited", False):
        return
    base = ort.InferenceSession

    class Limited(base):
        _fixture_limited = True

        def __init__(self, path_or_bytes, sess_options=None, *args, **kwargs):
            if sess_options is None:
                sess_options = ort.SessionOptions()
                sess_options.intra_op_num_threads = int(THREADS)
                sess_options.inter_op_num_threads = 1
            super().__init__(path_or_bytes, sess_options, *args, **kwargs)

    ort.InferenceSession = Limited


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("work_dir", type=Path, nargs="?", default=None,
                    help="scratch folder for the synthetic run (default: a temporary folder)")
    ap.add_argument("--out", type=Path, default=HERE / "heatmap_fixture.js")
    args = ap.parse_args()
    if args.work_dir is None:
        with tempfile.TemporaryDirectory(prefix="lcms-heatmap-") as tmp:
            return write(Path(tmp), args.out)
    return write(args.work_dir.resolve(), args.out)


def write(work: Path, out: Path) -> int:
    run_dir = work / "protein"
    mzml = run_dir / "run.mzML"
    if not mzml.exists():
        subprocess.run([sys.executable, "-I", "-c", SYNTH_CODE, "synth", "--preset", "protein",
                        *SYNTH_ARGS, "--out", str(run_dir)], check=True)

    from lcmsdeconv.web.api import Session

    limit_threads()
    s = Session()
    s.open_run(str(mzml))
    method = next(m for m in s.methods() if m["name"] == "rplc_pos_protein")
    bundle = s.process(method["yaml"])
    store = s.viewstore()
    data = {"run_info": slim_bundle(bundle)["run"], "bundle": slim_bundle(bundle), "store": thin(store)}
    data["run_info"]["name"] = data["bundle"]["run"]["name"] = "synthetic_protein"
    text = ("// Test data of heatmap_harness.html, written by make_heatmap_fixture.py from a synthetic run\n"
            "// (lcmsdeconv synth --preset protein " + " ".join(SYNTH_ARGS) + ", method rplc_pos_protein).\n"
            "window.HEATMAP_FIXTURE = " + json.dumps(data, ensure_ascii=False, separators=(",", ":")) + ";\n")
    out.write_text(text, encoding="utf-8")
    st = data["store"]
    print(f"wrote {out.name}: {len(text.encode('utf-8')) / 1e6:.2f} MB, {st['n_scans']} scans, "
          f"{st['n_points']} of {st['n_points_full']} points, {len(data['bundle']['species'])} species")
    return 0


if __name__ == "__main__":
    sys.exit(main())
