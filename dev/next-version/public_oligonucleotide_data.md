# Public raw LC-MS data of oligonucleotides (searched 2026-12-07)

Found by keyword searches of the Zenodo, PRIDE and MassIVE listings, and by looking through the
other records of the authors of the data already in use. Read from the repositories' metadata
unless a line says a file was opened. Keyword searches are not exhaustive; MetaboLights and
figshare were not searched. The four runs the package is validated on (Zenodo 14927266, IP-RPLC
and IP-HILIC of two oligonucleotide mixes) are not repeated here.

Formats: Thermo `.raw` is read by the package as it is. mzXML is not read; Agilent `.d`, Waters
`.raw` and Bruker data have to be converted to mzML first (ProteoWizard msconvert with the vendor
libraries, on Windows).

## A. Impurity profiling of therapeutic oligonucleotides, intact

| record | what | instrument, format | size, licence |
| --- | --- | --- | --- |
| Zenodo 18592075, "2DLC-UV-MS data oligonucleotides" (Tutiš, Taglioni, Somsen, Gargano; the authors of the four runs in use). Paper: Anal. Chem. 2026, doi 10.1021/acs.analchem.6c04162 | heart-cut 2D-LC (IP-RPLC, then IP-HILIC of the cut) of an antisense oligonucleotide and of an siRNA antisense strand, MS and UV of both dimensions in one run each | Q Exactive Plus, Thermo `.raw`, negative, profile MS1, m/z 400-2500; UV at 260 nm as ChemStation AIA `.cdf` | 2 raw files (54 and 81 MB), 2 `.cdf`; CC BY 4.0. **Downloaded and read, see below** |
| Zenodo 21958692, "OligoDistiller V2: An Integrated LC-MS Ecosystem for Deep Impurity Profiling of Oligonucleotide Therapeutics" (Liu) | LC-MS of two synthetic strands (A about 6176 Da, B about 6275 Da, sequences in the record) and a list of 70 impurity mass shifts (`Transformation_synONIM.txt`: shortmers, depurination, PO conversion, adducts and others, with formulas) | Bruker timsTOF, as mzXML, negative, MS1, **centroided** by the converter; 2000 scans over 34 min in the demo files | `Demo A VIP.mzXML` 26 MB, `Demo B VIP.mzXML` 27 MB, `M1b VIP.mzXML` 225 MB; CC BY 4.0. Demo files downloaded, headers read; not processed (format) |
| Zenodo 17079927, MIND4OLIGOS data set (Prostko et al., Anal. Chem. 2024, doi 10.1021/acs.analchem.3c04351) | processed isotope envelopes of oligonucleotides for monoisotopic mass determination | one `.xlsx` of processed data, no raw files | 0.2 MB, CC BY 4.0 |

## B. Synthetic oligonucleotides, other experiments

| record | what | instrument, format | size |
| --- | --- | --- | --- |
| MassIVE MSV000098979 | synthetic 49-nt RNA oligonucleotides (a MALAT1 segment with A or m6A at one position), LC-MS/MS | Orbitrap Fusion Lumos, Thermo `.raw` | 7 files, 0.22 GB |
| MassIVE MSV000096119 | five synthetic single-stranded oligonucleotides, ion mobility | Agilent 6560 IM-QTOF `.d` | 149 GB |
| Zenodo 24746229 | native HDX and ion mobility MS of DNA oligonucleotides, direct infusion | not opened | 30 GB |

## C. RNA digests (oligonucleotide mapping; short products, MS/MS)

| record | what | instrument |
| --- | --- | --- |
| Zenodo 7516718 | mRNA oligonucleotide mapping, 5 Thermo raw files | Thermo |
| PRIDE PXD033334 | RNase 4 digests of mRNA | Q Exactive |
| PRIDE PXD075396 | E. coli total RNA, RNase T1 and A digests | Orbitrap Fusion Lumos |
| PRIDE PXD070755 | RNases and nano-flow HILIC for shotgun RNomics | Q Exactive |
| PRIDE PXD071470 | tRNA modification profiles of S. aureus | Synapt G2-S |
| PRIDE PXD076675 | tRNA-Phe digest | Agilent 6520 Q-TOF |
| PRIDE PXD082484 | nucleosides and oligonucleotides in mouse liver | Orbitrap Fusion Lumos, Q Exactive HF |

Not oligonucleotide LC-MS, although the titles suggest it: Zenodo 22099572 (NMR), MassIVE
MSV000099416 (digestion to nucleosides).

## What was opened: Zenodo 18592075

Both raw files and both `.cdf` files were downloaded (checksums match the record) and read with
the package's Thermo reader.

| | `ASO_sample_MS.raw` | `siRNA_AS_sample_MS.raw` |
| --- | --- | --- |
| MS1 scans, run length | 963, 39.0 min | 946, 41.0 min |
| scan filter | `FTMS - p ESI sid=20.00 Full ms [400-2500]`, profile | the same |
| scan interval | 2.4 s | 2.5 s |
| main product, first dimension | 6794.0 Da (monoisotopic 6789.33) at 14.2 min, z = 3-6 | 7663.5 Da at 18.8 min, z = 4-12 |
| main product, second dimension | 6794.1 Da at 31.2 min | at 36.8 min |
| UV trace | 48.0 min at 10 Hz, 260 nm, 12 integrated peaks | 41.5 min at 10 Hz, 260 nm, 13 integrated peaks |
| UV main peaks (area %) | 14.06 min (71.1), 31.18 min (23.5) | 18.58 min (65.0), 36.71 min (29.9) |

The `.cdf` files hold, besides the trace, the peak table of the acquisition software (retention
time, start, end, area, height, baseline start and stop values, detection codes), which can serve
as a reference for the package's integration. The package does not read AIA `.cdf`; `scipy.io`
does, and the trace can be handed over as a two-column file (`--uv-csv`).

Package 0.1.3 with the bundled `orbitrap_iprp_neg_oligo` method and default settings processed
both runs to the end (52 and 98 species, a saturation warning in both). The results were not
reviewed.

The record has no table of assigned impurities, but the paper's supporting information has
(Tables S1, S2 and S4: sequences, theoretical average masses and the masses the authors read with
UniDec; Tables S6 and S8: UV areas of every peak in each dimension; Tables S7 and S9: MS areas).
First comparison of the 0.1.3 output with Tables S2 and S4, a row counted as found when a species
within 2.0 Da of the reference mass (theoretical where given, else the authors' reading) has its
apex within 0.45 min of the peak:

| run | rows | found | not found |
| --- | --- | --- | --- |
| ASO | 9 | 7 (mass differences -0.92 to +0.43 Da) | PO form inside the first-dimension main peak (16 Da below the product, co-eluting); the 6590.3 Da species in the second dimension (0.3 % of the UV area there) |
| siRNA antisense strand | 9 | 6 (+0.26 to +1.51 Da) | the product in its second first-dimension peak (19.4 min; 7643.61 Da reported there); the product in the second dimension (36.8 min; 7644.67 Da reported); peak XII (7852.28 Da, 0.15 % of the UV area) |

The comparison is a first pass by one script; the tolerances were not tuned and the rows were not
checked one by one.

Two things these runs bring that the runs in use do not:

- Two separations in one file. Each dimension needs its own analysis window, and the same product
  appears twice.
- One observation to diagnose, not diagnosed: in the siRNA run the product is reported about
  19 Da low in two of its three peaks (7643.61 Da at 19.4 min, 7644.67 Da at 36.8 min; the paper
  reads 7662.07 and 7662.08 Da). At 36.8 min the 7663.47 Da species has no peak, and in the raw
  spectra the z = 4 envelope sits at m/z 1914.68 (about 7662.8 Da), where it also sits in the
  first dimension (m/z 1914.59). The second-dimension peak carries more potassium and sodium
  forms than its first-dimension counterpart. The antisense oligonucleotide run does not show
  this (6794.0 and 6794.1 Da).

## Converted copies of Zenodo 21958692

The three mzXML files were also converted to mzMLb. The package's reader stops on them (the files
have no chromatogram index, which the mzMLb reader expects), and the spectra are centroided, so
they were not processed.
