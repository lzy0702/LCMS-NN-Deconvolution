#!/usr/bin/env python3
"""Synthetic Orbitrap-like profile MS1 run for testing spikegen.

Known truth: q (height per charge), resolution law, grid law, threshold,
calibration offset and two native impurities.  Writes an indexed-free mzML."""
import base64, json, math, sys, zlib
from pathlib import Path
import numpy as np
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import spikegen as sg

out = Path(sys.argv[1] if len(sys.argv) > 1 else "base.mzML")
rng = np.random.default_rng(7)
TRUE = dict(q=4.0, R200=120000.0, ppf=5.0, sigma_noise=30.0, thr=100.0, ppm=1.5,
            mz_lo=600.0, mz_hi=2200.0, n_scans=40, rt0=5.0, drt=0.01,
            apex_charges=6e5, rt_apex=5.2, rt_sigma=0.05)
main = sg.averagine_formula("dna_ps", 6700.0)
charges = [4, 5, 6, 7, 8, 9, 10]
zw = np.exp(-0.5 * ((np.array(charges) - 7.0) / 1.5) ** 2); zw /= zw.sum()
native = [("n-1 dC(PS)", sg.add_formula(main, sg.parse_formula("C9H12N3O5PS"), -1), 0.005, 0.03),
          ("PS->PO native", sg.add_formula(main, sg.parse_formula("S-1O1")), 0.003, -0.01)]
fa = 1.0 / (TRUE["R200"] * math.sqrt(200.0))          # FWHM = fa * mz^1.5
sa = fa / TRUE["ppf"]                                  # spacing = sa * mz^1.5
du = 0.5 * sa
u = np.arange(TRUE["mz_hi"] ** -0.5, TRUE["mz_lo"] ** -0.5, du)
grid = np.sort(u ** -2.0)
species = [("main", main, 1.0, 0.0)] + native

def spectrum(rt):
    y = np.zeros_like(grid)
    for name, f, lvl, dt in species:
        m, p = sg.isotope_pattern(f)
        e = math.exp(-0.5 * ((rt - TRUE["rt_apex"] - dt) / TRUE["rt_sigma"]) ** 2)
        for z, w in zip(charges, zw):
            n_ions = TRUE["apex_charges"] * lvl * e * w / z
            cnt = rng.poisson(n_ions * p)
            for k in np.nonzero(cnt)[0]:
                mu = sg.ion_mz(m[k], z, "negative") * (1 + TRUE["ppm"] * 1e-6)
                s = fa * mu ** 1.5 / 2.35482
                mu += rng.normal(0, s / math.sqrt(cnt[k]))
                lo, hi = np.searchsorted(grid, mu - 6 * s), np.searchsorted(grid, mu + 6 * s)
                y[lo:hi] += TRUE["q"] * z * cnt[k] * np.exp(-0.5 * ((grid[lo:hi] - mu) / s) ** 2)
    y += rng.normal(0, TRUE["sigma_noise"], len(y))
    keep = y >= TRUE["thr"]
    return grid[keep], y[keep]

def b64(a, dt):
    return base64.b64encode(zlib.compress(np.asarray(a, dt).tobytes())).decode()

spec_xml = []
for i in range(TRUE["n_scans"]):
    rt = TRUE["rt0"] + i * TRUE["drt"]
    mz, y = spectrum(rt)
    bm, bi = b64(mz, "<f8"), b64(y, "<f4")
    spec_xml.append(f'''<spectrum index="{i}" id="scan={i+1}" defaultArrayLength="{len(mz)}">
<cvParam cvRef="MS" accession="MS:1000511" name="ms level" value="1"/>
<cvParam cvRef="MS" accession="MS:1000128" name="profile spectrum" value=""/>
<cvParam cvRef="MS" accession="MS:1000129" name="negative scan" value=""/>
<cvParam cvRef="MS" accession="MS:1000285" name="total ion current" value="{float(y.sum())}"/>
<scanList count="1"><cvParam cvRef="MS" accession="MS:1000795" name="no combination" value=""/>
<scan><cvParam cvRef="MS" accession="MS:1000016" name="scan start time" value="{rt:.5f}" unitCvRef="UO" unitAccession="UO:0000031" unitName="minute"/></scan></scanList>
<binaryDataArrayList count="2">
<binaryDataArray encodedLength="{len(bm)}"><cvParam cvRef="MS" accession="MS:1000523" name="64-bit float" value=""/><cvParam cvRef="MS" accession="MS:1000574" name="zlib compression" value=""/><cvParam cvRef="MS" accession="MS:1000514" name="m/z array" value="" unitCvRef="MS" unitAccession="MS:1000040" unitName="m/z"/><binary>{bm}</binary></binaryDataArray>
<binaryDataArray encodedLength="{len(bi)}"><cvParam cvRef="MS" accession="MS:1000521" name="32-bit float" value=""/><cvParam cvRef="MS" accession="MS:1000574" name="zlib compression" value=""/><cvParam cvRef="MS" accession="MS:1000515" name="intensity array" value="" unitCvRef="MS" unitAccession="MS:1000131" unitName="number of detector counts"/><binary>{bi}</binary></binaryDataArray>
</binaryDataArrayList></spectrum>''')
hdr = '''<?xml version="1.0" encoding="utf-8"?>
<indexedmzML xmlns="http://psi.hupo.org/ms/mzml">
<mzML xmlns="http://psi.hupo.org/ms/mzml" version="1.1.0">
<cvList count="2"><cv id="MS" fullName="PSI-MS" URI="https://raw.githubusercontent.com/HUPO-PSI/psi-ms-CV/master/psi-ms.obo"/><cv id="UO" fullName="Unit Ontology" URI="https://raw.githubusercontent.com/bio-ontology-research-group/unit-ontology/master/unit.obo"/></cvList>
<fileDescription><fileContent><cvParam cvRef="MS" accession="MS:1000579" name="MS1 spectrum" value=""/></fileContent></fileDescription>
<softwareList count="1"><software id="synthetic" version="0"><cvParam cvRef="MS" accession="MS:1000799" name="custom unreleased software tool" value="make_base"/></software></softwareList>
<instrumentConfigurationList count="1"><instrumentConfiguration id="IC1"><cvParam cvRef="MS" accession="MS:1000031" name="instrument model" value=""/></instrumentConfiguration></instrumentConfigurationList>
<dataProcessingList count="1"><dataProcessing id="dp"><processingMethod order="0" softwareRef="synthetic"><cvParam cvRef="MS" accession="MS:1000544" name="Conversion to mzML" value=""/></processingMethod></dataProcessing></dataProcessingList>
<run id="r1" defaultInstrumentConfigurationRef="IC1"><spectrumList count="%d" defaultDataProcessingRef="dp">
''' % TRUE["n_scans"]
tail = '''
</spectrumList></run></mzML>
<indexList count="1"><index name="spectrum"><offset idRef="scan=1">0</offset></index></indexList>
<indexListOffset>0</indexListOffset><fileChecksum>0</fileChecksum>
</indexedmzML>
'''
out.write_text(hdr + "\n".join(spec_xml) + tail)
json.dump({"main_formula": sg.formula_str(main), "truth": TRUE, "charges": charges},
          open(out.with_suffix(".truth.json"), "w"), indent=1)
print(out, sg.formula_str(main), sg.mono_mass(main))
