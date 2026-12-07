"""prun.py: decoder rules on one public Thermo run (task pre014; after dx-decoder/tools/dxrun.py).

    python -I -B prun.py RAW --est comb|MODEL.onnx --label LABEL --targets T.json --out OUTDIR
                         --configs CONFIGS.json [--only NAME,NAME] [--comb-ref RUN_comb.json]
                         [--src SRC] [--threads 2] [--no-cache]

As dxrun.py (method orbitrap_iprp_neg_oligo, single_charge False, no analysis window; species of
1000-10000 Da scored by validate_oligo_runs.score with joint_eic_peak, merged scoring), with the
private src of pre014 (dx-decoder's options plus vote_iso_override / vote_top1_only = dx-net's
mode h, and the zero-signal prototype process.no_signal_species). Every configuration runs with
deconvolution.drop_no_signal on; because the rule is a filter after everything else, the run is
scored twice from one process_run: "off" = kept + dropped species, "on" = kept only.

The output holds no file name of the raw file (run key only).
"""
from __future__ import annotations

import argparse
import collections
import hashlib
import json
import sys
import time
from pathlib import Path

import numpy as np

SP = Path("$SP")
D = SP / "sw086/pre014"
E0 = SP / "sw086/eval_cc41c38"
MTOOLS = SP / "sw086/measure/tools"
ABBR = {"IPRPLC_NC": "RNC", "IPHILIC_NC": "HNC", "IPRPLC_GalNAc": "RGA", "IPHILIC_GalNAc": "HGA"}

CTX: dict = {"region": None, "capture": False, "first": None}
CACHE: dict = {}
STAT = collections.Counter()


def r_(x, d=3):
    if x is None:
        return None
    x = float(x)
    return None if not np.isfinite(x) else round(x, d)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("raw", type=Path)
    ap.add_argument("--est", required=True)
    ap.add_argument("--label", required=True)
    ap.add_argument("--targets", required=True, type=Path)
    ap.add_argument("--out", required=True, type=Path)
    ap.add_argument("--configs", required=True, type=Path)
    ap.add_argument("--only", default=None)
    ap.add_argument("--comb-ref", type=Path, default=None)
    ap.add_argument("--src", type=Path, default=D / "src")
    ap.add_argument("--threads", type=int, default=2)
    ap.add_argument("--no-cache", action="store_true", help="no prediction cache (timing)")
    args = ap.parse_args()

    sys.path.insert(0, str(MTOOLS))
    import mrun  # the measure stage's tool: set-up, classification (read only)

    lcmsdeconv = mrun.setup(args.src, E0 / "scripts", args.threads)
    import lcmsdeconv.process as PR
    from lcmsdeconv.core.method import Method
    from lcmsdeconv.deconv.classical import make_predictor
    from lcmsdeconv.features import regions as RG
    from lcmsdeconv.io.thermo import read_thermo_raw
    from lcmsdeconv.nn.infer import ChargePredictor
    from lcmsdeconv.process import _deconv_params, _isotope_mode, process_run
    import validate_oligo_runs as v

    configs = json.loads(args.configs.read_text())
    if args.only:
        configs = {k: configs[k] for k in args.only.split(",")}
    t0 = time.perf_counter()
    run = read_thermo_raw(args.raw)
    key = v.run_key(args.raw)
    rk = ABBR[key]
    method0 = Method.load("orbitrap_iprp_neg_oligo")
    instrument = method0.instrument
    zmax = min(int(method0.deconvolution.charge_range[1]), 60)
    is_net = args.est not in ("comb", "none", "classical")
    if is_net:
        pred = ChargePredictor(args.est, instrument=instrument)
    else:
        pred = make_predictor("comb", z_max=zmax, instrument=instrument if _isotope_mode(method0) else None)

    orig_pg = pred.predict_grid

    def predict_grid(grid, intensity, noise_sigma):
        a = np.ascontiguousarray(intensity)
        hit = None
        if not args.no_cache:
            k = (grid.mz_min, grid.mz_max, grid.step, grid.polarity, float(noise_sigma), a.dtype.str,
                 a.size, hashlib.sha1(a.view(np.uint8)).hexdigest())
            hit = CACHE.get(k)
        if hit is None:
            hit = orig_pg(grid, intensity, noise_sigma)
            if not args.no_cache:
                CACHE[k] = hit
            STAT["predict_calls"] += 1
        else:
            STAT["cache_hits"] += 1
        if CTX["capture"] and CTX["first"] is None:
            CTX["first"] = (np.array(intensity, dtype=np.float64, copy=True), hit)
        return hit

    pred.predict_grid = predict_grid

    orig_summed = RG.Region.summed

    def summed(self, run_):
        CTX["region"] = (int(self.polarity), int(self.id), float(self.start), float(self.end))
        return orig_summed(self, run_)

    RG.Region.summed = summed
    orig_dec = PR.deconvolve_spectrum
    CAP: dict = {}

    def dec(spectrum, predictor_, params, instrument=None, trace=None, keep=None):
        CTX["first"] = None
        fr = orig_dec(spectrum, predictor_, params, instrument, trace=trace, keep=keep)
        reg = CTX["region"]
        if CTX["capture"] and CTX["first"] is not None and reg is not None:
            I, p = CTX["first"]
            sigma = float(fr.noise_sigma)
            act = np.flatnonzero(I > params.snr * sigma)
            CAP[(reg[0], reg[1])] = {
                "start": reg[2], "end": reg[3], "sigma": sigma, "grid": fr.meta.get("grid"),
                "gate": {}, "trace": None,
                "passes": {0: {"idx": act.astype(np.int32), "I": I[act].astype(np.float32),
                               "z1": np.asarray(p.top1_z)[act].astype(np.int16),
                               "p1": np.asarray(p.top1_p)[act].astype(np.float32),
                               "z2": np.asarray(p.top2_z)[act].astype(np.int16),
                               "p2": np.asarray(p.top2_p)[act].astype(np.float32),
                               "apex": np.asarray(p.apex)[act].astype(np.float32)}}}
        CTX["first"] = None
        return fr

    PR.deconvolve_spectrum = dec

    comb = json.loads(args.comb_ref.read_text()) if args.comb_ref else None
    comb_sp = ([{"mass": q["mass"], "rt": q["rt"], "pct": q["pct"]} for q in comb["species"]
                if q["adduct_form_of"] is None] if comb else None)
    comb_unc = ([(o["mass"], o["rt"]) for o in comb["merged"]["others"] if o["why"] == "unconfirmed"]
                if comb else None)
    targets = json.loads(args.targets.read_text())
    conf_cache: dict = {}

    def conf(m, t):
        k = (round(m, 6), round(t, 6))
        if k not in conf_cache:
            conf_cache[k] = v.joint_eic_peak(run, m, t)
        return conf_cache[k]

    fn = args.out / f"{rk}_{args.label}.json"
    out = {"key": key, "run": rk, "label": args.label,
           "est": "comb" if not is_net else Path(args.est).name,
           "lcmsdeconv": lcmsdeconv.__version__, "src": str(args.src), "load_s": round(time.perf_counter() - t0, 1),
           "configs": {}}
    args.out.mkdir(parents=True, exist_ok=True)
    if fn.exists():
        out["configs"].update(json.loads(fn.read_text()).get("configs", {}))
    summed_cache: dict = {}
    for name, sets in configs.items():
        method = Method.load("orbitrap_iprp_neg_oligo")
        method.deconvolution.single_charge = False
        for k_, val in sets.items():
            setattr(method.deconvolution, k_, val)
        method.deconvolution.drop_no_signal = True
        params = _deconv_params(method)
        CTX["capture"] = not CAP and not args.no_cache
        st0 = dict(STAT)
        t1 = time.perf_counter()
        result = process_run(run, method, predictor=pred, trace=None, provenance=False)
        t_run = time.perf_counter() - t1
        kept = list(result.species)
        dropped = list(getattr(result, "no_signal_dropped", []))
        dropped_ids = {id(s) for s in dropped}
        pairs = list(getattr(result, "no_signal_pairs", [(s, {}) for s in kept]))
        allsp = [s for s, _f in pairs]  # the run's species in process_run's own order, rule off
        assert len(allsp) == len(kept) + len(dropped)
        nsrec = {id(s): f for s, f in pairs}
        rec = {"sets": sets, "run_s": round(t_run, 1), "total_s": r_(result.timings.get("total_s"), 1),
               "predict_calls": STAT["predict_calls"] - st0.get("predict_calls", 0),
               "cache_hits": STAT["cache_hits"] - st0.get("cache_hits", 0),
               "n_species_all_masses": len(allsp), "n_dropped_all_masses": len(dropped)}
        sel = [i for i, s in enumerate(allsp) if 1000.0 <= s.mass <= 10000.0]
        merged = [i for i in sel if allsp[i].adduct_form_of is None]
        base0 = max((allsp[i].base_intensity for i in merged), default=1.0) or 1.0

        def score_list(idxs, full):
            species = [allsp[i] for i in idxs]
            pos = {id(s): i for i, s in zip(idxs, species)}
            sc = v.score(key, species, conf)
            rows = [{"name": n, "kind": k, "found": None if s is None else [r_(v._avg(s), 3), r_(s.rt_apex, 3)],
                     "nosig": None if s is None else bool(id(s) in dropped_ids)}
                    for n, m, r, k, s in sc["rows"]]
            unc = [(s, pos[id(s)]) for s, why in sc["others"] if why == "unconfirmed"]
            ent = {"n_reported": len(species),
                   "paper": [sum(r["found"] is not None for r in rows if r["kind"] == "paper"),
                             sum(r["kind"] == "paper" for r in rows)],
                   "si": [sum(r["found"] is not None for r in rows if r["kind"] == "si"),
                          sum(r["kind"] == "si" for r in rows)],
                   "unconfirmed": len(unc),
                   "targets": {t["name"]: next((r["found"] for r in rows if r["name"] == t["name"]), None)
                               for t in targets},
                   "missed": [r["name"] for r in rows if r["found"] is None and r["kind"] in ("paper", "si")],
                   "others_why": dict(collections.Counter(
                       ("EIC-confirmed" if w == "EIC-confirmed" else "unconfirmed" if w == "unconfirmed"
                        else w.split(" ")[0]) for _s, w in sc["others"]))}
            if not full:
                return ent, sc
            ent["truth_nosig"] = [r["name"] for r in rows if r["nosig"]]
            sp_merged = [{"mass": float(allsp[i].mass), "rt": float(allsp[i].rt_apex),
                          "pct": 100.0 * allsp[i].base_intensity / base0} for i in idxs]
            own_comb = sp_merged if not is_net else (comb_sp or [])
            mrun.CAP.clear()
            mrun.CAP.update(CAP)
            R = mrun.Run(run, result, method, params, v)
            R._summed = summed_cache
            reps = []
            for s, i in unc:
                M, T = float(v._avg(s)), float(s.rt_apex)
                tot = sum(x for x in s.charges.values() if x > 0) or 1.0
                try:
                    cl = mrun.classify_report(R, v, key, s, sp_merged, own_comb)
                    prim, flags = cl.get("primary"), cl.get("flags")
                    mt = cl.get("main_trace")
                except Exception as e:  # diagnostics only
                    prim, flags, mt = f"error: {type(e).__name__}: {e}", None, None
                    STAT["classify_errors"] += 1
                net_only = (None if comb_unc is None or not is_net else
                            not any(abs(m - M) <= v.MASS_TOL and abs(t - T) <= v.RT_TOL for m, t in comb_unc))
                f = nsrec.get(id(s)) or {}
                reps.append({"mass": r_(M, 3), "rt": r_(T, 3), "pct": r_(100.0 * s.base_intensity / base0, 4),
                             "charges": {str(z): r_(x / tot, 3) for z, x in sorted(s.charges.items()) if x > 0},
                             "primary": prim, "flags": flags, "network_only": net_only,
                             "main_trace": mt, "nosig": bool(id(s) in dropped_ids),
                             "ns": [f.get("z"), f.get("n_signal"), f.get("n_scans")]})
            ent["reports"] = reps
            ent["sc_bkg_netonly"] = sum(1 for q in reps if q["network_only"] and q["primary"] == "singly charged background")
            ent["sc_bkg_all"] = sum(1 for q in reps if q["primary"] == "singly charged background")
            ent["net_only"] = sum(1 for q in reps if q["network_only"])
            why = {id(s): w for s, w in sc["others"]}
            trow = {id(s): n for n, m, r, k, s in sc["rows"] if s is not None}
            ent["species"] = [[r_(v._avg(allsp[i]), 3), r_(allsp[i].rt_apex, 3),
                               r_(100.0 * allsp[i].base_intensity / base0, 4)] for i in idxs]
            ent["dropped"] = [{"mass": r_(v._avg(allsp[i]), 3), "rt": r_(allsp[i].rt_apex, 3),
                               "pct": r_(100.0 * allsp[i].base_intensity / base0, 4),
                               "truth": trow.get(id(allsp[i])),
                               "why": why.get(id(allsp[i])),
                               "ns": [(nsrec.get(id(allsp[i])) or {}).get(k_) for k_ in ("z", "n_signal", "n_scans")]}
                              for i in idxs if id(allsp[i]) in dropped_ids]
            return ent, sc

        rec["off"], _ = score_list(merged, True)
        rec["on"], _ = score_list([i for i in merged if id(allsp[i]) not in dropped_ids], False)
        rec["separate_off_unconfirmed"] = score_list(sel, False)[0]["unconfirmed"]
        # every species of 1000-10000 Da, adduct forms included (the measure stage's "species" list:
        # average mass, apex, share of the largest merged species, is a form, first and last scan time)
        rec["species_sel"] = [[r_(v._avg(allsp[i]), 3), r_(allsp[i].rt_apex, 3),
                               r_(100.0 * allsp[i].base_intensity / base0, 4),
                               allsp[i].adduct_form_of is not None,
                               r_(float(np.min(allsp[i].time)), 3) if len(allsp[i].time) else None,
                               r_(float(np.max(allsp[i].time)), 3) if len(allsp[i].time) else None,
                               bool(id(allsp[i]) in dropped_ids)] for i in sel]
        out["configs"][name] = rec
        out["stat"] = dict(STAT)
        fn.write_text(json.dumps(out, separators=(",", ":")))
        m, o = rec["off"], rec["on"]
        print(f"{rk} {args.label} {name}: paper {m['paper']} SI {m['si']} reported {m['n_reported']} "
              f"unconfirmed {m['unconfirmed']} net-only {m['net_only']} sc-bkg {m['sc_bkg_netonly']} "
              f"missed {m['missed']} targets missed {[n for n, f in m['targets'].items() if f is None]}; "
              f"zero-signal rule: -{len(m['dropped'])} reports, unconfirmed {o['unconfirmed']}, paper {o['paper']} "
              f"SI {o['si']} truth dropped {m['truth_nosig']}; run {t_run:.0f}s calls {rec['predict_calls']} "
              f"hits {rec['cache_hits']}", flush=True)
    print(f"{rk} {args.label}: done; {dict(STAT)}; {fn.stat().st_size >> 10} KiB", flush=True)


if __name__ == "__main__":
    main()
