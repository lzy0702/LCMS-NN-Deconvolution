#!/usr/bin/env python3
"""Checks a spikegen output against its base file: XML parses, untouched
spectra are byte-identical, arrays are sorted, no new point falls below the
local threshold, and injected species are found at the right mass and level."""
import sys, json, csv, re
from pathlib import Path
import numpy as np
from lxml import etree
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import spikegen as sg

base, out, truth_csv, cfg_path = sys.argv[1:5]
etree.parse(out, etree.XMLParser(huge_tree=True))  # well-formed
cfg = json.load(open(cfg_path))
B = {}
for k, blk in sg.iter_blocks(base):
    if k == "spectrum":
        B[int(re.search(rb'index="(\d+)"', blk).group(1))] = blk
same = changed = 0
bad_sort = bad_thr = 0
pairs = []
for k, blk in sg.iter_blocks(out):
    if k != "spectrum":
        continue
    i = int(re.search(rb'index="(\d+)"', blk).group(1))
    if blk == B[i]:
        same += 1
        continue
    changed += 1
    s0, _ = sg.parse_spectrum(B[i], True)
    s1, _ = sg.parse_spectrum(blk, True)
    if np.any(np.diff(s1.mz) <= 0):
        bad_sort += 1
    thr = sg.estimate_threshold(s0.mz, s0.inten)
    new = ~np.isin(s1.mz, s0.mz)
    bad_thr += int(np.sum(s1.inten[new] < thr(s1.mz[new]) * 0.999))
    # original points kept and never decreased
    j = np.searchsorted(s1.mz, s0.mz)
    assert np.all(s1.mz[j] == s0.mz), "original points lost"
    assert np.all(s1.inten[j] >= s0.inten - 1e-3 * np.abs(s0.inten) - 1e-6), "original intensity decreased"
    pairs.append((s0, s1))
print(f"spectra identical {same}, changed {changed}; unsorted {bad_sort}; new points below threshold {bad_thr}")

# measure injected level from difference spectra at the apex of each species
rows = [r for r in csv.DictReader(l for l in open(truth_csv) if not l.startswith("#"))]
pol = cfg.get("polarity", "negative")
main = sg.parse_formula(cfg["main"]["formula"])
mm, mp = sg.isotope_pattern(main)
for r in rows:
    f = sg.parse_formula(r["formula"])
    m, p = sg.isotope_pattern(f)
    k = int(np.argmax(p))
    num = den = 0.0
    errs = []
    for s0, s1 in pairs:
        for z in cfg["main"]["charges"]:
            c = sg.ion_mz(m[k], z, pol)
            r1 = sg.local_peak(s1.mz, s1.inten, c, c * 10e-6)
            r0 = sg.local_peak(s0.mz, s0.inten, c, c * 10e-6)
            h1 = r1[2] if r1 else 0.0
            h0 = r0[2] if (r0 and abs(r0[0] - c) / c < 5e-6) else 0.0
            cm = sg.ion_mz(mm[int(np.argmax(mp))], z, pol)
            rm = sg.local_peak(s0.mz, s0.inten, cm, cm * 10e-6)
            if rm is None:
                continue
            num += max(h1 - h0, 0) / p[k]
            den += rm[2] / mp[int(np.argmax(mp))]
            if r1 and r1[3] and h1 > 10 * max(h0, 1):
                errs.append((r1[0] - c) / c * 1e6)
    lvl = num / den if den else float("nan")
    e = f"{np.median(errs):+.2f} ppm (n={len(errs)})" if errs else "n/a"
    print(f"{r['name']}: target {float(r['level_target']):.4%}, measured from difference ≈ {lvl:.4%}, apex mass error {e}")
