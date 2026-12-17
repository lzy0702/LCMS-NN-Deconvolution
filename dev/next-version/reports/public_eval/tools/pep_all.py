"""pep_all.py RESDIR TRUTH.json PEPLOG SMIPEPLOG OUTDIR: score every peptide run in RESDIR with
pepscore.py and write OUTDIR/pep_table.tsv (one row per run) plus per-run JSON."""
import json, os, re, subprocess, sys, statistics
resdir, truthp, peplog, smilog, outdir = sys.argv[1:6]
PEPSCORE = os.path.join(os.path.dirname(os.path.abspath(__file__)), "pepscore.py")
truth = json.load(open(truthp))
cost = {}
for f in (smilog, peplog):
    for l in open(f):
        m = re.search(r' done pep/def/(\S+) rc=(\d+) wall=([\d.]+)s rss=([\d.]+)GB species=(\d+)', l)
        if m:
            cost[m.group(1)] = (int(m.group(2)), float(m.group(3)), float(m.group(4)), int(m.group(5)))
os.makedirs(outdir, exist_ok=True)
rows = []
for run in sorted(os.listdir(resdir)):
    num = re.search(r'(\d{3})_MS', run).group(1)
    fam = run.split('__')[0]
    res = None
    for dp, dn, fn in os.walk(os.path.join(resdir, run)):
        if 'results.json' in fn:
            res = os.path.join(dp, 'results.json')
    rc, wall, rss, nsp = cost.get(run, (None, None, None, None))
    r = {"num": num, "family": fam, "rc": rc, "wall_s": wall, "rss_gb": rss, "n_species_log": nsp}
    if res and num in truth:
        o = os.path.join(outdir, num + '.json')
        subprocess.run([sys.executable, '-I', PEPSCORE, res, truthp, num, o], check=True,
                       capture_output=True)
        j = json.load(open(o))
        t = j["target"] or {}
        r.update(n_species=j["n_species"], target_found=j["target_found"], target_rank=j["target_rank"],
                 target_by=t.get("by"), target_err=t.get("error"), target_pct=t.get("pct_of_top"),
                 explained=j["explained"], explained_mono=j["explained_with_mono"],
                 with_mono=j["with_mono"], chance=round(j["chance_matches"], 2),
                 n_cand=j["n_candidates"], seq_len=len(j["sequence"].replace("!", "")),
                 target_mono=round(j["target_mono"], 4))
    elif res:
        n = len(json.load(open(res))["species"])
        r.update(n_species=n, note="no sequence in the peptide table")
    else:
        r.update(note="no results.json")
    rows.append(r)
keys = ["num", "family", "seq_len", "target_mono", "n_species", "target_found", "target_rank",
        "target_by", "target_err", "target_pct", "explained", "explained_mono", "with_mono", "chance",
        "n_cand", "wall_s", "rss_gb", "rc", "n_species_log", "note"]
with open(os.path.join(outdir, 'pep_table.tsv'), 'w') as f:
    f.write('\t'.join(keys) + '\n')
    for r in rows:
        f.write('\t'.join('' if r.get(k) is None else str(r.get(k)) for k in keys) + '\n')
print(len(rows), 'runs scored')
