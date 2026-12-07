
Reading of the main table: "not confirmed" is the number the earlier stages call unconfirmed reports
(merged scoring, 1000-10000 Da); network-only means no comb unconfirmed report within 1 Da and
0.35 min (comb = `measure/out/RUN_comb.json`); the singly-charged-background column uses the measure
stage's class (`mrun.classify_report`). Paper, SI and traced species are the same under every network
configuration (20/20, 28/29, 7/8; the one miss, 3206.4 Da in IPHILIC_NC, is missed by base too).
**Rule A applied to the comb is harmful**: 58 -> 72 not confirmed and the comb loses 3206.4 Da
(SI 29/29 -> 28/29, traced 8/8 -> 7/8). A, h and bg50 are for network predictors only.

### The same reports under dx-class's classifier (`dx-class/tools/classify.py`)

classify.py does not run on dx-net's or dx-decoder's stored outputs (it needs the report records with
charge shares and the raw evidence of `evid.py`), so the reports of every configuration were written
as records (`tools/mkreports.py`), the evidence extracted once per run (`evid.py`, unchanged) and the
classifier imported unchanged (`tools/pclass.py`). The base columns reproduce dx-class's own summary
exactly (network-only GW5 15/2/2/13/10/1 = 43, GC5 11/2/1/13/8/0 = 35).

