# Integration events

Integration follows the Agilent ChemStation / OpenLab CDS model: a set of *initial* parameters
that apply to the whole signal, plus a *timed event table* that changes them, or forces a
particular baseline treatment, from a given retention time onwards.

Each signal (UV, TIC, BPC, and every deconvolved ion chromatogram) has its own event table in
the method, keyed by `tic`, `uv` or `deic`.

## Initial parameters

| Parameter | Meaning |
| --- | --- |
| `slope_sensitivity` | Signal change per minute at which a peak is considered to start, in the trace's units (AU/min for an AU trace). `0` derives it from the noise of the first derivative: five robust standard deviations (every bundled method's UV). Lower values detect smaller peaks and more noise. |
| `slope_noise` | Where a derived threshold reads the derivative's noise: `trace` (the whole integrated span, as 0.1.2) or `blocks` (per one-minute block, the median block, which the void, a wash or a crowded cluster does not raise). |
| `derivative` | `bunched` (the trace averaged over a quarter of a peak width, differentiated point to point; as 0.1.2) or `savgol` (a Savitzky-Golay derivative of order 2 over half a peak width). |
| `peak_end` | `slope` (as 0.1.2: a peak ends at the first point where the slope falls within the threshold) or `settled` (only where it stays there for one peak width: touching peaks form one cluster). |
| `height_snr_reject` | Peaks lower than this many times the trace's point noise are not reported; `0` = off. |
| `peak_width` | Expected width at half height, in minutes. Sets the smoothing and the minimum number of points a peak must span. Too small detects noise; too large merges peaks. |
| `area_reject` | Peaks with less area are not reported. |
| `height_reject` | Peaks lower than this are not reported. |
| `area_pct_reject` | Peaks below this percentage of the total area are not reported. |
| `max_area`, `max_height` | Upper limits; peaks above them are dropped (useful to exclude a solvent front). |
| `shoulders` | `off` or `drop`: a shoulder on a peak flank (the slope eases by at least the threshold and steepens again, without a valley) is cut off by a vertical drop line, code `S`. `tangent` is read as `drop`. |
| `baseline_all_valleys` | When on, the baseline is reset at every valley (valley-to-valley) instead of running under the whole cluster. |
| `baseline_penetration` | `keep` (the default) or `redraw`: whether a drop-line cluster's straight baseline is redrawn through the valleys where it runs above a whole peak (see "When the slope never settles" below). Left out of a written method file while `keep`. |
| `tail_skim_height_ratio` | Parent-to-rider height ratio above which a rider on the tail is tangent-skimmed. `0` disables skimming. |
| `front_skim_height_ratio` | The same for a rider on the leading edge. |
| `skim_valley_ratio` | The valley between parent and rider must exceed this percentage of the rider height before skimming applies. |
| `detect_negative_peaks` | Also integrate peaks below the baseline. |
| `fixed_peak_width` | Keep the peak-width parameter fixed instead of tracking it. |
| `area_unit` | `signal*s` (default) or `signal*min`. |

## Timed events

Add these to `timed_events` as `{time, event, value}`. Value-changing events take a number;
switches take `on`/`off`; point events take no value.

| Event | Effect |
| --- | --- |
| `integration_off` / `integration_on` | Stop and resume peak detection. Everything between is ignored. |
| `slope_sensitivity`, `peak_width`, `area_reject`, `height_reject`, `area_pct_reject`, `max_area`, `max_height` | Change that parameter from this time onwards. |
| `baseline_now` | Force a baseline point at this time. |
| `baseline_hold` (`on`/`off`) | Hold the baseline at its level at the start time until switched off, instead of following the signal. |
| `baseline_at_valleys` / `baseline_all_valleys` | Switch valley-to-valley baselines on or off. |
| `baseline_next_valley` | Place the next baseline point at the following valley. |
| `baseline_back` | Move the baseline point back to the preceding valley. |
| `tangent_skim`, `rear_tangent_skim`, `front_tangent_skim` | Enable skimming of riders on the tail or the front of a parent peak. |
| `split_peak` | Drop a vertical line at this time, splitting one peak into two. |
| `solvent_peak` | Mark the peak containing this time as a solvent peak (code `F`). |
| `peak_sum_slice` (`on`/`off`) | Report everything between the two times as a single summed peak, ignoring peak detection inside it. |
| `negative_peak` | Enable or disable negative-peak detection. |
| `fixed_peak_width` | Fix or release the peak-width tracking. |
| `shoulders` | Change the shoulder mode. |

## Baseline codes

Two letters: the first describes the peak start, the second the end.

| Code | Meaning |
| --- | --- |
| `B` | Baseline. The signal returned to baseline on that side. |
| `V` | Valley. The peak is separated from its neighbour by a drop line. |
| `P` | Penetrated. The signal dipped below the constructed baseline, or, with `baseline_penetration: redraw`, the baseline was redrawn to this valley. |
| `T` | Tangent-skimmed on that side. |
| `M` | Manually integrated. |
| `F` | Forced or solvent peak. |
| `S` | Shoulder. |

`BB` is a fully baseline-resolved peak; `BV` and `VB` are the first and last peaks of a cluster;
`VV` is a peak with a neighbour on each side.

## How valley clusters are integrated

Peaks that are not baseline-resolved form a cluster. One baseline is drawn from the start of the
first peak to the end of the last, and the peaks inside are separated by vertical drop lines at
the valleys (and at shoulders, with `shoulders: drop`). On a noisy trace `peak_end: slope` ends a
peak where its descent first flattens, just before the valley, so that touching peaks each get a
baseline of their own; `peak_end: settled` keeps them in one cluster. This is Agilent's default and it conserves the cluster's total area: on two
overlapping Gaussians, each individual area is within a few percent while the sum is exact.
Setting `baseline_all_valleys` switches to valley-to-valley baselines, which assigns less area
to the trailing peaks.

### When the slope never settles: `baseline_penetration`

A cluster ends where the slope falls within the threshold. On a counts trace (a TIC of some 1e8
counts) whose `slope_sensitivity` is set by hand to a value its noise dwarfs (1.0, a value sized for
an AU trace), it never does: a whole analysis window becomes one cluster, and its straight baseline
runs from the window's first point to its last, high above the valleys between the peaks. A peak
lying wholly under that line gets a negative height and is dropped (`height_reject` 0), and the
areas of the others depend on where the window starts and ends. With `keep` (the default) the line
stays straight, as above. The regions of a run with an analysis window are found on the whole
run's TIC (`regions.window_trace: run`, the default), so there the window's ends do not move this
line; its start and end are then the run's.

With `redraw`, each drop-line cluster of two or more pieces is checked first: only where the
straight line lies more than the trace's point noise (the robust spread of its first differences
over the integrated span, as `height_snr_reject` reads it) above every point of some piece is the
baseline redrawn. The valley lying deepest under the line, by more than the point noise, becomes a
baseline point; the same is repeated on each side of it until no valley lies that far under the
line drawn over it. A shoulder drop (`S`) and a valley inside a `baseline_hold` never become
baseline points. Each piece then takes the baseline between the nearest baseline points around
it, the other valleys keep their vertical drop lines (shoulders stay cut by drop lines from a shared
line), and a piece that starts or ends at a redrawn baseline point gets the code `P` on that side.
In such a cluster a piece without a shoulder mark that stands less than three times the point
noise above the straight line between the trace at its own start and end is not reported: it is a
noise wiggle the lowered baseline would otherwise turn into a peak, and its span stays baseline.
Every other cluster, a valley-to-valley cluster (`baseline_all_valleys`) and a lone peak are
integrated exactly as with `keep`; splits, tangent skims (a peak starting at a redrawn baseline
point is not skimmed), peak-sum slices and the reject settings apply afterwards as before.

Measured with the slope sensitivity at 1.0 and `redraw`: over ten analysis windows of a 255-min
oligonucleotide map TIC, 2 pieces were dropped for a negative height instead of 784, the peaks
passing the region floors rose from 276 to 385, a peak at 236.1 min read 1.47e8 to 1.51e8 in the
four windows holding it (1.0e6 to 2.8e7 with `keep`), and of the peaks two overlapping windows
both report, 9 instead of 49 differ in area by more than 25 %. On four public Orbitrap runs (the
whole-run TIC, two windows of it and the mass-trace chromatogram each) 5 pieces were dropped
instead of 304, all in traces with no cluster to redraw (integrated as with `keep`). A UV
trace's slope threshold is read from its noise and settles between peaks: with the bundled UV
settings, `redraw` integrated three detector traces of public runs and synthetic ones with drift
and shoulders exactly as `keep`; with `peak_end: settled` (`rda_iprp_neg_oligo`'s UV) one cluster
of one trace was redrawn, which kept one more small peak. The integration took 0.7 to 0.8 times as
long on those counts traces (fewer pieces to integrate) and as long on a UV trace.

End to end, with `redraw` on the TIC alone (slope sensitivity 1.0) in the test methods of three
public sets, the listed species found rose from 344 to 383: an oligonucleotide map run in two
windows 120 to 151, three RNase digest runs (PXD033334) 202 to 202, five digest runs (PXD070755)
22 to 30. The reports that neither a listed species nor a known form of one explains rose by 30
to 89 in 7 of the 9 runs (they fell by 18 and 35 in the other two), and three runs lost more
than two listed species (7, 6 and 26, while gaining 38, 6 and 19). On the four public Orbitrap
runs all paper species were found either way; of the 29 SI-listed species `redraw` missed one
at 0.02 % that `keep` found, with 206 reports instead of 236. The bundled methods therefore
stay with `keep`.

## Manual integration

`lcmsdeconv.chrom.integrate.manual_integrate(chrom, start, end, baseline_start, baseline_end)`
integrates a user-drawn peak and returns a peak with code `MM`. The desktop application exposes
this by dragging peak boundaries.
