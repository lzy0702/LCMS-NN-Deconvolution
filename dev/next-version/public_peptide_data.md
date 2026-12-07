# Public raw LC-MS data of peptides (searched 2026-12-07)

Found by keyword searches of the Zenodo, PRIDE and MassIVE listings and one Mendeley Data record.
Read from the repositories' metadata unless a line says a file was opened. Keyword searches are
not exhaustive; MetaboLights and figshare were not searched. No public deposit of impurity
profiling of a therapeutic peptide (GLP-1 analogues, insulin analogues, teriparatide) was found;
the one semaglutide LC-MS/MS record on Zenodo (22345485) is restricted.

Formats: Thermo `.raw` is read by the package as it is. Waters `.raw`, Agilent `.d` and Bruker
`.baf` have to be converted to mzML first (ProteoWizard msconvert with the vendor libraries, on
Windows).

## A. Crude synthetic peptides of known sequence (closest to peptide QC)

| record | what | instrument, format | size, licence |
| --- | --- | --- | --- |
| Zenodo 15198131, "Amino Acid Composition drives Peptide Aggregation" (Hartrampf group, UZH) | crude products of solid-phase syntheses of 16-30 residue peptides (shuffled GLP-1, hGH, GHRH, MYC, NBDY, PCP-4 and barstar sequences, pseudoproline variants); the sequences are in `labbook.xlsx`; no impurity assignments | opened `MYC_Cterm.zip`: Waters Synapt G2 `.raw` (TOF MS, ES+, resolution 18 000, m/z 100-2000, 1 s scans, lock spray, an analog channel), about 55 MB a run, and Agilent `.d` LC runs with UV (about 8 MB) | 12.7 GB in 10 archives (0.12-1.9 GB each), CC BY 4.0 |
| Zenodo 21640334, 17277091, 10005723, 11173990, 19653949, 14760986, 22960803 (same group) | raw analytical data of other synthesis papers (flow synthesis, synthesis tags, post-translationally modified MYC peptides, polyphosphorylated peptides) | not opened; expected as above | 0.24-17 GB each, CC BY 4.0 |
| Mendeley Data 10.17632/7tdzb2s9zf.1, "Peptide library purity by mass spectrometry" (Coassolo et al., 2023) | six crude C-terminally amidated peptides, identity and purity runs | Agilent Q-TOF `.d`, MS1 | size not given by the listing, CC BY 4.0 |
| Zenodo 14224121, PNA-peptide conjugates | LC-MS and HRMS of peptide and PNA-peptide conjugate syntheses | not opened | `HRMS.zip` 1.3 GB, `LCMS-*.zip` 0.5-1.2 GB, CC BY 4.0 |

## B. Intact peptides in natural mixtures

| record | what | instrument, format | size, licence |
| --- | --- | --- | --- |
| PRIDE PXD011498 (also PXD011455, PXD009796) | peptidomics of human jejunum (murine gut): intact gut hormones, among them proglucagon-derived peptides, PYY, GIP, somatostatin; reduced and alkylated | Q Exactive Plus, Thermo `.raw`, MS1 and MS2 | 19 raw files of about 1.1 GB, CC0 |
| PRIDE PXD024723 | intact peptides released from wine haze proteins | Q Exactive HF, Thermo `.raw` | 5 raw files of about 0.65 GB, CC0 |
| PRIDE PXD053107, PXD052869 | cone snail venom fractions with insulin and somatostatin mimetics | Orbitrap Fusion Lumos / Fusion, Thermo `.raw` | 2 raw files of about 0.26 GB in the first, CC0 |
| PRIDE PXD012899 | Conus monile venom peptides (conophysin, conopressin) | Bruker maXis `.baf` | 3 files of about 0.36 GB, CC0 |

## C. Defined mixtures of synthetic peptides

| record | what | instrument, format | size, licence |
| --- | --- | --- | --- |
| PRIDE PXD004732 (MassIVE MSV000080544), ProteomeTools | pools of about 1000 individually synthesised tryptic peptides | Orbitrap Fusion, Thermo `.raw`, MS1 and MS2 | about 0.8 GB a file, many files, EBI terms of use |
| MassIVE MSV000092738 | nine standard peptides (kemptide, angiotensin I and II, bradykinin, neurotensin, renin substrate, melittin, substance P, fibrinopeptide A), MS1 only | Q Exactive Plus behind an ion-mobility device (SLIM), Thermo `.raw`; not an LC run | 4 files, 133 MB |

## D. Not peptides, of use to the package

| record | what | instrument, format | size, licence |
| --- | --- | --- | --- |
| MassIVE MSV000097766 (PXD063511), "Intact Mass Deconvolution Benchmarking" | single spectra of proteins from 10 kDa to antibodies and AAVs, made to compare deconvolution programs | Orbitrap Eclipse, Agilent 6545 Q-TOF, Bruker maXis II, ZenoTOF 7600 | 13 files, 26 MB |
| Zenodo 7516718, oligonucleotide mapping of mRNA | LC-MS/MS of digested mRNA (oligonucleotides) | Thermo `.raw` | 5 files of about 1.4 GB, CC0 |
