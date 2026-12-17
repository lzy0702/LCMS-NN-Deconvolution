# Isotope offset guards

[中文](isotope_offset_guards.zh.md)

Two settings of a method's `deconvolution` block keep a weak species that lies about one isotope
spacing (1.0034 Da) from a stronger species' adduct form from being read as that form:

| setting | the step it guards | default |
| --- | --- | --- |
| `isotope_offset_walk` | the adduct walk, which moves a candidate down the adduct ladder onto a lighter species | **on** in every method |
| `isotope_offset_shared` | the shared-evidence rule, which drops a component whose envelopes a stronger component's columns already explain | off in every method |

Both act only where the instrument resolves the isotopes (see [Where the isotopes count as
resolved](#where-the-isotopes-count-as-resolved)); on spectra whose isotope peaks are not
resolved neither does anything. The measurements behind the defaults are under [What the walk
guard changes](#what-the-walk-guard-changes) and [What the shared guard
changes](#what-the-shared-guard-changes); [changes.md](changes.md) has the change entry, and
[dev/next-version/detection_plan.md](../dev/next-version/detection_plan.md) the full record.

## The problem: one comb, two envelopes

Where the isotopes are resolved, an envelope is a comb of isotope peaks 1.0034 Da apart in
neutral mass (1.0034/z in m/z). A second envelope shifted by one spacing puts every one of its
peaks on a peak of the first. The two then differ only in the heights along the comb, so only
where each envelope is centred tells them apart.

![A stronger species' +DIPEA form and a weak species one isotope below it share every isotope peak; walked one DIPEA down, the weak species lands one isotope off the stronger species' base envelope centre](figures/isotope_offset_guards.png)

*(a) A stronger species' +DIPEA form at 6980.6 Da and a weak species one isotope below it, on
resolved isotopes: every peak of the weak species lies on one of the form's; their envelope
centres are 1.0034 Da apart. (b) The adduct walk steps the weak species one DIPEA down and lands
1.0034 Da below the stronger species' base envelope centre: inside the walk's own window,
outside the walk guard's. Modelled on a case traced on the public IP-RPLC GalNAc conjugate run
(6979.72 Da walked onto 6851.36 Da, landing 0.90 Da off); `scripts/plot_isotope_offset_guards.py`
draws the figure.*

Two steps of a region's decoding compare masses with windows wider than one spacing:

- the **adduct walk** accepts a landing up to half an envelope sigma from the lighter
  envelope's measured centre (1.3 Da at 6.8 kDa);
- the **shared-evidence rule** counts a component's envelope as explained by a stronger
  component's column anywhere within two envelope sigmas of it (about 5 Da at 6.5 kDa).

So a weak species one spacing from a stronger species' adduct form is read as that form in
both: the walk moves it onto the stronger species (the fit then takes its ions as that form),
and the shared-evidence rule hands its evidence to that species' form column and drops it.
Neither leaves anything in the report to show for it: the species is simply not listed.

## The walk guard (`isotope_offset_walk`)

### What the adduct walk does

The decoder proposes candidate masses. A candidate whose envelopes are an adduct form of some
species (its +Na, +K, +TEA, +DIPEA ...) is centred on that form, and an adduct only adds mass,
so the fit cannot represent the lighter base form from there. For each candidate fitted with
the full adduct model (one explaining at least 0.1 % of the strongest fit so far in the region),
the fit tries walking its centre down:

1. It reads the candidate's own charge states (those the decoder's gate measured), at most the
   12 lowest of them.
2. For every adduct shift of the method's library (average masses; for the IP-RPLC list TEA
   101.19, DIPEA 129.24, HFIP 168.04, Na 21.98, K 38.09 Da) it looks for the lighter form's
   envelopes at those charge states. A step is possible where they stand above three noise
   sigmas at 60 % of the charge states the candidate shows there, rounded to the nearest whole
   number (at least two), and are at least half as tall; it takes the tallest such step, and
   walks on, up to three steps.
3. The lighter form must be an envelope of its own, centred where the walk lands: the envelope
   centre is measured from the raw spectrum (a mean shift per charge state, the median over
   them) and must lie within half an envelope sigma (at least 0.5 Da) of the landing.
4. The candidate is refitted at the landing, and the walk is taken where that refit explains at
   least 1 % more of the spectrum than the fit at the candidate's own mass (a relative gain: at
   least 1.01 times what that fit explains).

The landing is the candidate's mass less the adduct steps, and the candidate's mass is the
decoder's reading: on the four public Orbitrap runs the 18 walks taken land 0.02 to 0.72 Da
from the lighter envelope's centre (median 0.38 Da).

### What the guard adds

After step 4, where the walk would be taken: if the landing lies 0.8 spacings (0.80 Da) or more
from the lighter envelope's measured centre, and the instrument resolves the isotopes at half
or more of the charge states the walk read, the walk is refused. The candidate is fitted at its
own mass, and every later rule (the shared-evidence rule among them) judges it there.

In the case of the figure, a weak species 1.0034 Da below the stronger species' +DIPEA form
steps one DIPEA down and lands 1.0034 Da below the stronger species' base centre. Its isotope
peaks are the stronger species' +DIPEA isotope peaks, so the refit at the landing explains them
as that form and gains; without the guard the walk is taken and the weak species is gone.

### Why 0.8 spacings

A walk onto a lighter species one isotope off lands about one spacing from its centre; the two
traced on the public IP-RPLC GalNAc conjugate run, with tributylamine added to the method's
adducts (6979.72 Da onto 6851.36 Da, one DIPEA step; 6673.05 onto 6448.71 Da), land 0.90 Da
off. Every walk the bundled method takes on the four public runs lands within 0.72 Da (the
farthest: 6870.89 Da onto 6793.99 Da, the IP-HILIC conjugate run's main species, two potassium
steps, landing at 6794.71 Da, 0.718 spacings off). 0.8 spacings lies between the two; the
margin above the farthest walk taken is 0.08 spacings. The threshold is a constant of the code
(`refine.ISOTOPE_WALK_OFFSET`), not a method setting.

### What the walk guard changes

Each set processed with the guard on and off, every other setting as the bundled method has it:

| data | what changes with the guard on |
| --- | --- |
| synthetic oligonucleotides: `oligo_iprp`, `oligo_iprp_centroid`, `oligo_rda`, `oligo_orbitrap`, `oligo_orbitrap_lowres`, 6 runs each | 8 false reports fewer (2, 0, 0, 5, 1), none more; every true species found as before, recall the same in every abundance band |
| synthetic `protein_tof`, `peptide_qtof`, `polymer`, 6 runs each | the same species; on one polymer run one walk refused (below) |
| four public Orbitrap oligonucleotide runs | the same species, species for species |
| 63 spiked files on three of those runs | spikes found 81 against 79 (a 6488.0 Da spike at 0.05 % found in two more files); a weak species at 6979.8 Da (0.013 %) listed as a species in 3 more files of its run; three other entries appear once each, two go once each |
| 37 public peptide Q-TOF files | the same species, species for species |
| Confidential sample 1 (11 Waters RDa runs, 92 reviewed rows) | the same reviewed rows found, the same reports and F1; one species' share of its run 0.079 to 0.082 % |

With tributylamine added to the IP-RPLC adducts (`deconvolution.adducts.include: [TBA]`, not in
the bundled list), the guard gives back 6979.8 Da on the public IP-RPLC GalNAc conjugate run (as
the +2TEA form of 6777.31 Da) and in 18 of its 21 spiked files (15 as a species, 3 as that
form), 16 more than with tributylamine alone.

### Limits

- **A candidate whose own mass is read about one isotope off its form has its walk refused
  too.** On the polymer run above (`polymer` seed 1002), a candidate at 7829.61 Da, a reading
  of the main species' +2K form 0.85 Da light, walked two potassium steps to 7753.43 Da, 0.83 Da
  below the main species' centre (7754.26 Da). The guard refused the walk; the candidate was
  fitted at its own mass and dropped by the shared-evidence rule, and the main species was found
  as before (its mass moved by 0.0008 Da). Had nothing else found the main species, it would
  have been missed: the guard tests the landing against the centre, not the candidate's reading
  against its form.
- **The margin is thin.** The farthest walk taken on the public runs lands 0.72 Da off; a run
  whose decoder readings scatter more could have a right walk land 0.8 Da off and be refused.
  The trace records each refusal (below), so such a case can be found.
- **The walk guard does not cover the shared-evidence rule.** A weak species the walk guard keeps
  at its own mass can still be dropped as explained by the stronger species' form column; that
  is the shared guard's step.

## The shared guard (`isotope_offset_shared`)

### The shared-evidence rule

After a region's fit, components are taken strongest first. A column of a component (one charge
state of its base form or of an adduct form) counts as shared where a stronger component has a
column within two envelope sigmas of it (in m/z, or one peak width where that is wider) with at
least as large a coefficient. Where 80 % or more of a component's fitted intensity is shared it
is dropped as a reading of the stronger species, unless `shared_evidence_own_columns` keeps it
on its own base columns or `shared_evidence_elution` (on by default) finds that the shared
columns' ions elute apart from every stronger component ([usage.md](usage.md), "Finding more of
what is there").

### What the guard adds

For a component whose envelopes are centred on its own mass, a stronger species' adduct column
about one isotope from it does not hold its base envelopes:

1. The component's measured, resolved base charge states: those it has a base column at, that
   the decoder's gate measured, and whose isotope spacing is at least two peak widths.
2. Where its envelopes are centred there, measured from the summed spectrum as for the walk.
   Where none is measured, or the centre lies more than half a spacing from the component's
   mass, the guard abstains: a reading of a stronger species' form has its envelopes on that
   form, and stays dropped.
3. A base column at one of those charge states is not held by a stronger species' adduct column
   at the same charge whose form, placed at its average mass, lies 0.5 to 1.5 spacings from that
   centre (the nearest whole isotope is one). Any other stronger column that holds it still
   does.

It leaves as they were: base columns of a stronger species (that species' own measured
envelopes put them there), columns at another charge (charge misreadings), and the component's
own adduct columns. The guard runs before the elution test, so it can also free a column that
test leaves held although its ions elute apart (one whose window the stronger species fills
many times over); where it brings the shared share under 80 % the elution test does not run.

### What the shared guard changes

Measured with the walk guard on, the shared guard on and off:

| data | what changes with the shared guard on |
| --- | --- |
| synthetic oligonucleotide presets (as above) | 6 false reports more (2, 2, 0, 1, 1); recall the same in every band. Five lie 0.5 to 1.8 Da from a stronger rendered species' form; the sixth lies 2.8 Da above one (its envelope centre 2.6 Da), and one isotope off that form as placed from the decoder's reading of the species 1.38 Da heavy (itself a false report) |
| four public Orbitrap runs | one weak species more in the IP-RPLC GalNAc conjugate run (3749.72 Da at 15.2 min, 0.003-0.004 %, one charge state and so listed apart; its extracted-ion trace peaks there, the literature does not list it); nothing in the other three |
| 63 spiked files | 3749.72 Da in all 21 files of that run; in one file the 6488.0 Da spike's +Na form is reported as a species of its own, in another it is linked to the spike; in a third 6432.55 Da's +TBAO form is listed apart where the walk guard alone counts it with that species |
| 37 public peptide Q-TOF files | in one file one of two co-eluting species 1.28 Da apart (2868.10 Da, 1.45 % of the top species) is no longer reported |
| Confidential sample 1 | nothing |
| synthetic `protein_tof`, `peptide_qtof`, `polymer` | not measured |

With tributylamine added, the shared guard also gives back 6673.03 Da on the public run
(0.023 %, without extracted-ion confirmation: it lies 0.04 Da from 6448.71 Da's +2TEA+Na form
and may be that form) and in 2 of the 21 spiked files.

### Why it is off

What the shared guard frees is as often a stronger species' form, or a blend of forms, as a
species of its own: on the synthetic runs, where every mass is known, all it adds is false
reports; on real runs it adds one weak species with a single charge state that the literature
does not list, splits one spike's form off as a species, and loses one of two co-eluting
peptide species. Turn it on
for a sample where a weak species is expected one isotope from a co-eluting neighbour's adduct
form, and check what it adds (the trace records each component it keeps).

## Where the isotopes count as resolved

Both guards count a charge state as resolved where its isotope spacing (1.0034/z m/z) is at
least two peak widths (FWHM) at its m/z. This is fixed in both guards, whatever
`deconvolution.mono_min_spacing_fwhm` is (the RDa method sets that to 1.5 for its monoisotopic
reading). The walk guard asks it of half or more of the charge states the walk read (at most
the candidate's 12 lowest); the shared guard judges each charge state.

On a time-of-flight instrument the resolving power is constant in m/z, so the peak width grows
with m/z and the condition is a mass limit whatever the charge: about the resolving power times
0.5 Da. On an Orbitrap the resolving power falls with the square root of m/z, and a charge state
is resolved where the mass times the square root of its m/z is under a constant.

| bundled method | instrument | isotopes resolved |
| --- | --- | --- |
| `rda_iprp_neg_oligo` | time-of-flight, 15 000 | up to about 7.5 kDa |
| `sec_native` | time-of-flight, 20 000 | up to about 10 kDa |
| `iprp_neg_oligo`, `iprp_neg_long_rna`, `rplc_pos_protein`, `polymer_pos`, `polymer_nh4_pos`, `hilic_glycan`, `small_molecule_switching` | time-of-flight, 30 000 | up to about 15 kDa |
| `qtof_rplc_pos_peptide` | time-of-flight, 45 000 | up to about 22.5 kDa |
| `orbitrap_iprp_neg_oligo` | Orbitrap, 140 000 at m/z 200 | mass x sqrt(m/z) under about 993 000: up to 31 kDa at m/z 1000, 20 kDa at m/z 2500, 16 kDa at m/z 4000 |
| `orbitrap_topdown` | Orbitrap, 120 000 at m/z 200 | mass x sqrt(m/z) under about 851 000: up to 27 kDa at m/z 1000, 17 kDa at m/z 2500, 13.5 kDa at m/z 4000 |

With `orbitrap_iprp_neg_oligo` and a scan to m/z 2500 every charge state is resolved up to
about 20 kDa (16 kDa to m/z 4000) and only the higher ones above; the walk guard, which reads
the 12 lowest, stops where fewer than half of those are resolved: from about 26 kDa (23 kDa to
m/z 4000), where every charge in the scan is seen. The limits are those of the method's
`instrument` block: a method describing a different resolving power moves them.

## Settings

In a method file:

```yaml
deconvolution:
  isotope_offset_walk: true      # the default; false restores the walk as it was
  isotope_offset_shared: false   # the default; true frees a weak species' base envelopes
```

A method file that does not name a setting takes its default, without a warning: every bundled
method, and every copy saved by 0.1.3 or earlier (which had neither setting), takes the walk
guard on. `Method.to_yaml` names every setting, so only a copy saved by a development build
between the settings' arrival and the switch of the default (both on 2026-12-15) says
`isotope_offset_walk: false` and keeps the guard off; set it to `true` there to use it.
`results.json` lists both under `software.settings` with the values the run used.

From Python:

```python
from lcmsdeconv.core.method import Method
from lcmsdeconv.process import process_run

m = Method.load("orbitrap_iprp_neg_oligo")
m.deconvolution.isotope_offset_walk = False   # the walk as it was
m.deconvolution.isotope_offset_shared = True  # the shared guard on
result = process_run(run, m)
```

`lcmsdeconv.deconv.pipeline.DeconvParams`, the parameters of the lower-level
`deconvolve_spectrum`, keeps both `False`; `process_run` sets them from the method.

## Trace records

`process_run(run, method, trace=[])` fills the list with one record per region, whose `stages`
hold the decoding's steps. The guards add:

- walk guard, one record per walk it refuses that the refit would have taken: `stage` `walk`,
  `outcome` `isotope_offset`, `candidate` (the decoder's mass), `mass` (the landing refused) and
  `centre` (the lighter envelope's measured centre);
- shared guard, one record per component whose outcome it changes: `stage` `fit`, `outcome`
  `isotope_offset`, `mass`, `kept` (what the rule made of it: `whole`, or `flagged` where
  `shared_evidence_own_columns` keeps it without the adduct columns held), `otherwise` (what
  the rule would have made of it with the freed columns held: `flagged` or `dropped`, with the
  elution test as it came out, not run again on the freed columns), `centre`, `columns` (each
  freed column: charge, label, coefficient) and `holders` (one entry for each stronger adduct
  column the guard no longer lets hold a freed column: the charge, the stronger species' mass,
  its form and the form's offset from the centre in spacings; a freed column can have more
  than one).

## Related settings

- `linking.identify_read_off` (off) works after the fit, on species already reported: it
  identifies a species reported apart as a co-eluting parent's form when their difference
  matches a state one isotope step up or down. The guards work earlier and the other way: they
  keep a weak species from being taken for a form in the first place.
- `shared_evidence_elution` (on) and `shared_evidence_own_columns` (off) are the other two
  ways a component held by a stronger one is kept; the shared guard runs before both
  ([usage.md](usage.md), "Finding more of what is there").
- `mono_min_spacing_fwhm` sets where the monoisotopic mass is read from resolved isotopes; it
  does not move where the guards act.
