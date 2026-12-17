"""pepscore.py RESULTS.json TRUTH.json NUMBER [OUT.json]: a crude synthetic peptide's run against
its sequence. The target (C-terminal amide) must be reported; every other species is compared with
what the synthesis of that sequence can leave behind: deletions, truncations (the chain grows from
the C-terminus, so a truncated chain is a C-terminal piece), double incorporations, and the usual
modifications of each. Monoisotopic masses are compared within PPM (and 0.01 Da); a species with
only an average mass is compared within AVG_DA and only with the unmodified candidates, since the
candidate list is dense. Chains that lack three or four residues, and N-terminal pieces less
ammonia (the neutral reading of a b ion made in the source) are compared unmodified. Nothing here
is the deposit's own assignment: it has none. The share of matches that chance alone gives is
estimated by moving every candidate by DECOYS (Da) and matching again."""
import itertools
import json
import sys

DECOYS = (7.3113, -9.4127, 11.5391, -13.2719, 19.6143, -21.4337, 25.3871, -27.5123)

PPM, AVG_DA = 15.0, 0.30
MONO = {"C": 12.0, "H": 1.00782503207, "N": 14.0030740048, "O": 15.99491461956, "S": 31.97207100,
        "F": 18.99840322, "Na": 22.9897692809, "K": 38.96370668}
AVG = {"C": 12.0107, "H": 1.00794, "N": 14.0067, "O": 15.9994, "S": 32.065, "F": 18.9984032,
       "Na": 22.98976928, "K": 39.0983}
RES = {"G": "C2H3NO", "A": "C3H5NO", "S": "C3H5NO2", "P": "C5H7NO", "V": "C5H9NO", "T": "C4H7NO2",
       "C": "C3H5NOS", "L": "C6H11NO", "I": "C6H11NO", "N": "C4H6N2O2", "D": "C4H5NO3",
       "Q": "C5H8N2O2", "K": "C6H12N2O", "E": "C5H7NO3", "M": "C5H9NOS", "H": "C6H7N3O",
       "F": "C9H9NO", "R": "C6H12N4O", "Y": "C9H9NO2", "W": "C11H10N2O"}
# name: (formula gained, formula lost)
MODS = {"+O": ("O", ""), "+2O": ("O2", ""), "-H2O": ("", "H2O"), "-NH3": ("", "NH3"),
        "+tBu": ("C4H8", ""), "+Na-H": ("Na", "H"), "+K-H": ("K", "H"), "+TFA": ("C2HF3O2", ""),
        "+trifluoroacetyl": ("C2F3O", "H"), "+Pbf": ("C13H16O3S", ""), "+Trt": ("C19H14", ""),
        "+Fmoc": ("C15H10O2", ""), "+piperidide": ("C5H11N", "H2O"), "+formyl": ("CO", ""),
        "+acetyl": ("C2H2O", ""), "+CO2": ("CO2", ""), "-2H": ("", "H2")}


def parse(f):
    out, i = {}, 0
    while i < len(f):
        el = f[i]; i += 1
        if i < len(f) and f[i].islower():
            el += f[i]; i += 1
        n = ""
        while i < len(f) and f[i].isdigit():
            n += f[i]; i += 1
        out[el] = out.get(el, 0) + int(n or 1)
    return out


def mass2(f, sign=1.0):
    c = parse(f)
    return (sign * sum(n * MONO[e] for e, n in c.items()), sign * sum(n * AVG[e] for e, n in c.items()))


def add(a, b):
    return (a[0] + b[0], a[1] + b[1])


def peptide(seq):
    m = mass2("H3N")  # amide: H at the N-terminus, NH2 at the C-terminus
    for a in seq:
        m = add(m, mass2(RES[a]))
    return m


def candidates(seq):
    """(label, class, (mono, avg), modified) of everything the synthesis can leave."""
    seq = seq.replace("!", "")
    full = peptide(seq)
    base = [("target", "target", full)]
    for a in sorted(set(seq)):
        base.append((f"des-{a}", "deletion", add(full, mass2(RES[a], -1.0))))
        base.append((f"+{a}", "double incorporation", add(full, mass2(RES[a]))))
    letters = sorted(set(seq))
    for i, a in enumerate(letters):
        for b in letters[i:]:
            if a != b or seq.count(a) > 1:
                base.append((f"des-{a},{b}", "double deletion",
                             add(add(full, mass2(RES[a], -1.0)), mass2(RES[b], -1.0))))
    for k in range(1, len(seq) - 1):
        piece = peptide(seq[k:])
        base.append((f"truncated [{k + 1}-{len(seq)}]", "truncation", piece))
        base.append((f"Ac-truncated [{k + 1}-{len(seq)}]", "capped truncation", add(piece, mass2("C2H2O"))))
    many = []
    for n, name in ((3, "triple deletion"), (4, "quadruple deletion")):
        if len(seq) - n >= 4:
            for combo in sorted(set(itertools.combinations(sorted(seq), n))):
                m = full
                for a in combo:
                    m = add(m, mass2(RES[a], -1.0))
                many.append((f"des-{','.join(combo)}", name, m))
    for k in range(2, len(seq)):
        m = add(peptide(seq[:k]), mass2("NH3", -1.0))
        many.append((f"b{k} (source fragment)", "source fragment", m))
    base.append(("dimer", "multimer", (2 * full[0], 2 * full[1])))
    base.append(("disulfide dimer", "multimer", add((2 * full[0], 2 * full[1]), mass2("H2", -1.0))))
    out = [(lab, cls, m, False) for lab, cls, m in base]
    for lab, cls, m in base:
        if cls in ("multimer",):
            continue
        for name, (gain, loss) in MODS.items():
            mm = add(add(m, mass2(gain) if gain else (0.0, 0.0)), mass2(loss, -1.0) if loss else (0.0, 0.0))
            out.append((f"{lab} {name}" if lab != "target" else f"target {name}",
                        "modified target" if cls == "target" else f"modified {cls}", mm, True))
    return out + [(lab, cls, m, False) for lab, cls, m in many]


#: how many changes to the chain a class of candidate takes: where several candidates lie within
#: the tolerance of a species, the one with the fewest is taken (the candidate list is dense: a
#: chain short of two residues with a protecting group left on can lie nearer to the target's
#: mass than the reading's own error), and among equals the nearest
STEPS = {"target": 0, "deletion": 1, "double incorporation": 1, "truncation": 1, "multimer": 1,
         "modified target": 1, "source fragment": 1, "capped truncation": 2, "double deletion": 2,
         "modified deletion": 2, "modified double incorporation": 2, "modified truncation": 2,
         "modified capped truncation": 3, "modified double deletion": 3, "triple deletion": 3,
         "quadruple deletion": 4}


def match(mono, avg, cands, shift=0.0):
    """The simplest candidate within the tolerance of a species, the nearest among equals:
    (label, class, error, |error| in Da, by) or None."""
    best = key = None
    for lab, cls, (cm, ca), modified in cands:
        cm, ca = cm + shift, ca + shift
        if mono is not None:
            err = abs(mono - cm)
            if err <= max(PPM * 1e-6 * cm, 0.01) and (best is None or (STEPS[cls], err) < key):
                best, key = (lab, cls, (mono - cm) / cm * 1e6, err, "mono"), (STEPS[cls], err)
        elif not modified:
            err = abs(avg - ca)
            if err <= AVG_DA and (best is None or (STEPS[cls], err) < key):
                best, key = (lab, cls, avg - ca, err, "average"), (STEPS[cls], err)
    return best


def main():
    res = json.load(open(sys.argv[1]))
    truth = json.load(open(sys.argv[2]))[sys.argv[3]]
    seq = truth["sequence"]
    cands = candidates(seq)
    tmono, tavg = peptide(seq.replace("!", ""))
    species = [s for s in res["species"]]
    top = max((s.get("base_intensity") or 0.0 for s in species), default=1.0) or 1.0
    rows = []
    for s in sorted(species, key=lambda s: -(s.get("base_intensity") or 0.0)):
        mono, avg = s.get("mass_mono"), s.get("mass_average") or s.get("mass")
        best = match(mono, avg, cands)
        form = s.get("adduct_form_of")
        rows.append({"mass_average": avg, "mass_mono": mono, "rt": s.get("rt_apex"),
                     "pct_of_top": 100.0 * (s.get("base_intensity") or 0.0) / top,
                     "charges": sorted(int(z) for z in (s.get("charges") or {})),
                     "adduct_form_of": form, "match": best[0] if best else None,
                     "class": ("adduct form listed apart" if form is not None and not best else
                               best[1] if best else "unexplained"),
                     "error": best[2] if best else None, "by": best[4] if best else None,
                     "decoy_matches": sum(match(mono, avg, cands, d) is not None for d in DECOYS)})
    target = [r for r in rows if r["class"] == "target"]
    counts = {}
    for r in rows:
        counts[r["class"]] = counts.get(r["class"], 0) + 1
    out = {"number": sys.argv[3], "sequence": seq, "target_mono": tmono, "target_average": tavg,
           "n_species": len(rows), "target_found": bool(target),
           "target_rank": (rows.index(target[0]) + 1) if target else None,
           "target": target[0] if target else None, "classes": counts, "rows": rows,
           "n_candidates": len(cands),
           "explained": sum(r["match"] is not None for r in rows),
           "explained_with_mono": sum(r["match"] is not None and r["by"] == "mono" for r in rows),
           "with_mono": sum(r["mass_mono"] is not None for r in rows),
           # matches chance alone gives: the mean number of species a shifted list matches
           "chance_matches": sum(r["decoy_matches"] for r in rows) / len(DECOYS),
           "chance_matches_mono": sum(r["decoy_matches"] for r in rows
                                      if r["mass_mono"] is not None) / len(DECOYS)}
    if len(sys.argv) > 4:
        json.dump(out, open(sys.argv[4], "w"), indent=1)
    print("%s %s (%d aa) target mono %.4f avg %.3f: %s; %d species" % (
        sys.argv[3], truth.get("family", ""), len(seq.replace("!", "")), tmono, tavg,
        ("found, rank %d, %.2f min, %s error %+.2f%s, charges %s" % (
            out["target_rank"], target[0]["rt"], target[0]["by"], target[0]["error"],
            " ppm" if target[0]["by"] == "mono" else " Da", target[0]["charges"]))
        if target else "TARGET NOT FOUND", len(rows)))
    print("   " + ", ".join(f"{k} {v}" for k, v in sorted(counts.items(), key=lambda kv: -kv[1])))
    print("   explained %d of %d (%d by monoisotopic mass of %d that have one); chance alone "
          "explains %.1f (%.1f by monoisotopic mass); %d candidates" % (
              out["explained"], len(rows), out["explained_with_mono"], out["with_mono"],
              out["chance_matches"], out["chance_matches_mono"], len(cands)))
    if "-v" in sys.argv:
        for r in rows:
            print("   %9.3f %s  %6.2f min %7.3f %%  z %-12s %s%s" % (
                r["mass_average"], ("%10.4f" % r["mass_mono"]) if r["mass_mono"] else "      -   ",
                r["rt"], r["pct_of_top"], ",".join(map(str, r["charges"])),
                r["match"] or r["class"],
                (" (%+.1f %s)" % (r["error"], "ppm" if r["by"] == "mono" else "Da")) if r["match"] else ""))


if __name__ == "__main__":
    main()
