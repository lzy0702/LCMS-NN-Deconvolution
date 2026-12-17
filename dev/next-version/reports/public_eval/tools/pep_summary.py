"""pep_summary.py pep_table.tsv: aggregate numbers for the report's peptide section."""
import csv, sys, statistics, collections
rows = list(csv.DictReader(open(sys.argv[1]), delimiter='\t'))
sc = [r for r in rows if r['target_found']]
print('runs', len(rows), 'scored', len(sc), 'unscored', [(r['num'], r['note']) for r in rows if not r['target_found']])
print('target found', sum(r['target_found'] == 'True' for r in sc), 'rank1', sum(r['target_rank'] == '1' for r in sc),
      'other ranks', [(r['num'], r['family'], r['target_rank'], r['target_pct'][:5]) for r in sc if r['target_rank'] != '1'])
mono = [float(r['target_err']) for r in sc if r['target_by'] == 'mono']
print('target by mono', len(mono), 'median %+.2f min %+.2f max %+.2f' % (statistics.median(mono), min(mono), max(mono)),
      'by avg', [(r['num'], r['target_err'][:6]) for r in sc if r['target_by'] == 'average'])
fam = collections.defaultdict(list)
for r in sc:
    fam[(r['family'], r['seq_len'])].append(r)
print('family runs len species(med) explained/species with_mono/species chance explained-chance wall(med) rss(max)')
T = collections.Counter()
for (f, L), rs in sorted(fam.items(), key=lambda kv: int(kv[0][1])):
    n = sum(int(r['n_species']) for r in rs); e = sum(int(r['explained']) for r in rs)
    m = sum(int(r['with_mono']) for r in rs); c = sum(float(r['chance']) for r in rs)
    em = sum(int(r['explained_mono']) for r in rs)
    T['n'] += n; T['e'] += e; T['m'] += m; T['c'] += c; T['em'] += em; T['runs'] += len(rs)
    print(f, len(rs), L, statistics.median(int(r['n_species']) for r in rs), '%d/%d (%.0f%%)' % (e, n, 100 * e / n),
          '%d/%d (%.0f%%)' % (m, n, 100 * m / n), '%.1f' % c, '%.0f%%' % (100 * (e - c) / n),
          statistics.median(float(r['wall_s']) for r in rs), max(float(r['rss_gb']) for r in rs))
print('total', dict(T), 'explained %.0f%%' % (100 * T['e'] / T['n']), 'mono %.0f%%' % (100 * T['m'] / T['n']),
      'chance %.0f%%' % (100 * T['c'] / T['n']))
w = [float(r['wall_s']) for r in rows if r['wall_s']]; s = [float(r['rss_gb']) for r in rows if r['rss_gb']]
print('wall n', len(w), 'sum %.2f h' % (sum(w) / 3600), 'median', statistics.median(w), 'min', min(w), 'max', max(w),
      'rss min %.2f max %.2f median %.2f' % (min(s), max(s), statistics.median(s)))
