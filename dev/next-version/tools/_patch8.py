"""_patch8.py (item 8, one-off): the prototypes U1 and U2 in the private src, switched by the env variable
PRE014_U ("1", "2" or "12"; unset = code path unchanged). Atomic replaces.
U1: a profile-test excess in a parent's adduct column that passes every test but the count of confirmed charge
    states becomes a species when a decoder-found species with >= CONFIRM_STATES charge states was folded into that
    column (features.link.fold_adduct_forms record, how == "folded").
U2: the same when the template fit walked a decoder candidate with >= CONFIRM_STATES voted charge states onto the
    parent by that column's adduct state (deconv.refine._recenter_base) in a region that holds the excess apex."""
import os
from pathlib import Path

S = Path("$SP/sw086/pre014/src/lcmsdeconv")


def patch(rel, reps):
    p = S / rel
    s = p.read_text()
    for old, new in reps:
        assert s.count(old) == 1, (rel, old[:70], s.count(old))
        s = s.replace(old, new)
    t = p.with_suffix(p.suffix + ".tmp")
    t.write_text(s)
    os.replace(t, p)


patch("deconv/refine.py", [
("""    for cand in remaining:
        cand_mass0 = cand.mass
""",
 """    for cand in remaining:
        cand_mass0 = cand.mass
        pre014_voted = set(cand.charges)  # pre014 item 8: the decoder's own charge states
"""),
("""            if moved is not cand:
                walked_from.append(float(cand.mass))
                cand, full = moved, full2
                # re-centred: measure the mass again from the raw envelopes at the new centre,
                # with the templates where the lighter form's own alignment put them
                comp.mass = cand.mass
                comp.template_shift = cand.template_shift
                if raw_mz is not None:
                    _refine_mass(comp, raw_mz, raw_int, grid.polarity, resolution=resolution)
                comp.comb_placed = cand.comb_placed
""",
 """            if moved is not cand:
                walked_from.append(float(cand.mass))
                cand, full = moved, full2
                # re-centred: measure the mass again from the raw envelopes at the new centre,
                # with the templates where the lighter form's own alignment put them
                comp.mass = cand.mass
                comp.template_shift = cand.template_shift
                if raw_mz is not None:
                    _refine_mass(comp, raw_mz, raw_int, grid.polarity, resolution=resolution)
                comp.comb_placed = cand.comb_placed
                if "2" in __import__("os").environ.get("PRE014_U", ""):
                    # pre014 item 8 (U2): the fit took a decoder candidate as an adduct form of the
                    # species it walked onto; kept for the profile split (process.process_run)
                    PRE014_WALKS.append({
                        "from": float(cand_mass0), "to": float(comp.mass),
                        "steps": [float(d) for d in getattr(moved, "pre014_steps", ())],
                        "deltas": dict(library.avg_deltas()), "voted": sorted(pre014_voted),
                        "score": float(cand.score), "pass": trace_pass})
"""),
("""        mass -= best_d
        current = best_h
        moved = True
""",
 """        mass -= best_d
        current = best_h
        moved = True
        pre014_steps.append(float(best_d))
"""),
("""    mass = cand.mass
    current = start_height
    moved = False
""",
 """    mass = cand.mass
    current = start_height
    moved = False
    pre014_steps: list[float] = []  # pre014 item 8: the adduct steps the walk takes
"""),
("""    trial = Candidate(mass=mass, score=cand.score, charges=set(cand.charges),
                      intensity=cand.intensity, gate_charges=cand.gate_charges,
                      gate_failed=cand.gate_failed, observed_extra=cand.observed_extra)
""",
 """    trial = Candidate(mass=mass, score=cand.score, charges=set(cand.charges),
                      intensity=cand.intensity, gate_charges=cand.gate_charges,
                      gate_failed=cand.gate_failed, observed_extra=cand.observed_extra)
    trial.pre014_steps = pre014_steps
"""),
("""def refine_frame(
""",
 """#: pre014 item 8 (U2): the candidates the adduct walk moved onto a lighter species in the current
#: call of deconvolve_spectrum (filled only with "2" in PRE014_U; process_run takes them out)
PRE014_WALKS: list = []


def refine_frame(
"""),
])

patch("process.py", [
("""    boundaries: list[tuple[int, float]] = []
""",
 """    boundaries: list[tuple[int, float]] = []
    # pre014 item 8: decoder evidence for the profile split (U1, U2; env PRE014_U, default off)
    from .deconv import refine as _pre014_refine
    pre014_u = __import__("os").environ.get("PRE014_U", "")
    pre014_walks: list[dict] = []
    del _pre014_refine.PRE014_WALKS[:]
"""),
("""            fr = deconvolve_spectrum(summed, predictor, params, instrument, trace=region_trace,
                                     keep=keep)
""",
 """            fr = deconvolve_spectrum(summed, predictor, params, instrument, trace=region_trace,
                                     keep=keep)
            for w in _pre014_refine.PRE014_WALKS:  # pre014 item 8 (U2): this region's walks
                state: dict[str, int] = {}
                for d in w["steps"]:
                    name = min(w["deltas"], key=lambda n: abs(w["deltas"][n] - d))
                    state[name] = state.get(name, 0) + 1
                pre014_walks.append({"region": region.id, "start": float(region.start),
                                     "end": float(region.end), "polarity": pol, "state": state,
                                     "from": w["from"], "to": w["to"], "voted": w["voted"],
                                     "score": w["score"], "pass": w["pass"]})
            del _pre014_refine.PRE014_WALKS[:]
"""),
("""        all_species = _split_isobaric(all_species, result, method, view, instrument, polarities,
                                      fold_libraries, read_apart, region_names, mass_type,
                                      run_width)
""",
 """        all_species = _split_isobaric(all_species, result, method, view, instrument, polarities,
                                      fold_libraries, read_apart, region_names, mass_type,
                                      run_width,
                                      decoder=({"u1": "1" in pre014_u, "u2": "2" in pre014_u,
                                                "walks": pre014_walks} if pre014_u else None))
"""),
("""def _split_isobaric(all_species, result, method, view, instrument, polarities, fold_libraries,
                    read_apart, region_names, mass_type, run_width):
""",
 """def _split_isobaric(all_species, result, method, view, instrument, polarities, fold_libraries,
                    read_apart, region_names, mass_type, run_width, decoder=None):
"""),
("""        names=region_names, library_states=states,
        min_percent=float(getattr(method.linking, "isobaric_min_percent", 0.5)))
""",
 """        names=region_names, library_states=states,
        min_percent=float(getattr(method.linking, "isobaric_min_percent", 0.5)),
        **({} if decoder is None else {"decoder": decoder}))
"""),
])

patch("features/isobaric.py", [
("""                         join_forms: bool = True, bound_sources: bool = False) -> list[Species]:
    \"\"\"Split the excess of adduct-form traces over their parents' profiles into species.
""",
 """                         join_forms: bool = True, bound_sources: bool = False,
                         decoder: dict | None = None) -> list[Species]:
    \"\"\"Split the excess of adduct-form traces over their parents' profiles into species.

    pre014 item 8 (prototype; ``decoder`` None = unchanged): ``decoder`` = {"u1": bool, "u2": bool,
    "walks": [...]} lets the decoder supply the charge-state confirmation where the reader's count
    falls short (:func:`_decoder_evidence`).
"""),
("""        why = []
        if confirm is not None:
            n_c = int(confirm.get("n", 0))
            expected = {int(z) for z in confirm.get("expected", ())}
            n_e = sum(1 for z in confirm.get("charges", ()) if int(z) in expected)
            if n_c < CONFIRM_STATES:
                why.append(f"its ions stand above the form on {n_c} charge state"
                           + ("" if n_c == 1 else "s"))
            elif n_e < ceil(CONFIRM_EXPECTED * len(expected) - 1e-9):
""",
 """        why = []
        dec_ev = None
        if confirm is not None:
            n_c = int(confirm.get("n", 0))
            expected = {int(z) for z in confirm.get("expected", ())}
            n_e = sum(1 for z in confirm.get("charges", ()) if int(z) in expected)
            if n_c < CONFIRM_STATES and decoder:
                # pre014 item 8: the decoder found an envelope at this column's mass on
                # CONFIRM_STATES charge states or more (a species folded into the column, U1; a
                # candidate the fit walked onto the parent by this state, U2)
                dec_ev = _decoder_evidence(decoder, p, lab, apart, float(t[k]), names)
                if dec_ev is not None:
                    rec["decoder"] = dec_ev
            if n_c < CONFIRM_STATES and dec_ev is None:
                why.append(f"its ions stand above the form on {n_c} charge state"
                           + ("" if n_c == 1 else "s"))
            elif n_e < ceil(CONFIRM_EXPECTED * len(expected) - 1e-9):
"""),
("""                   f"its share of the parent predicts; template mass {form_mass:.2f} Da)"],
""",
 """                   f"its share of the parent predicts; template mass {form_mass:.2f} Da)"
                   + ("" if dec_ev is None else "; " + dec_ev["text"])],
"""),
("""                               "read_apart": bool(apart),
                               "confirm": confirm}
""",
 """                               "read_apart": bool(apart),
                               "confirm": confirm}
        if dec_ev is not None:
            new.isobaric_record["decoder"] = dec_ev
"""),
("""        if r.get("candidate_reason"):
            row["candidate_reason"] = r["candidate_reason"]
""",
 """        if r.get("candidate_reason"):
            row["candidate_reason"] = r["candidate_reason"]
        if r.get("decoder"):  # pre014 item 8
            row["decoder_evidence"] = r["decoder"]
"""),
("""def split_isobaric_forms(species: list[Species], reader=None, z_min: float = MIN_EXCESS_Z,
""",
 """def _decoder_evidence(decoder: dict, p: Species, lab: str, apart: bool, t_apex: float,
                      names=None) -> dict | None:
    \"\"\"pre014 item 8 (prototype). The decoder's own evidence of an envelope at the mass of column
    ``lab`` of ``p``, on :data:`CONFIRM_STATES` charge states or more: U1, a decoder-found species
    that :func:`lcmsdeconv.features.link.fold_adduct_forms` counted into that column (its record,
    ``how == "folded"``, the same adduct state); U2, a decoder candidate that the template fit
    walked onto ``p`` by that adduct state (``decoder["walks"]``: region, state, masses, voted
    charge states) in a region whose time range holds the excess apex ``t_apex``, landing within
    the fit's own same-mass tolerance of ``p`` (0.4 Da or 150 ppm). None without either, and for
    a form listed apart (``apart``). No threshold of its own.\"\"\"
    if not decoder or apart:
        return None
    want = AdductState.from_label(lab, names).as_dict()
    if decoder.get("u1"):
        for r in p.folded_forms:
            if r.how != "folded" or AdductState.from_label(r.adduct, names).as_dict() != want:
                continue
            n = sum(1 for v in (r.charges or {}).values() if v > 0)
            if n >= CONFIRM_STATES:
                return {"rule": "U1", "mass": float(r.mass), "rt_apex": float(r.rt_apex),
                        "n_charges": int(n), "form_id": r.id,
                        "text": f"charge states from the decoder: the {r.mass:.2f} Da species "
                                f"folded into this form ({n} charge states)"}
    if decoder.get("u2"):
        for w in decoder.get("walks", ()):
            if w["polarity"] != p.polarity or not w["start"] <= t_apex <= w["end"]:
                continue
            if abs(w["to"] - p.mass) > max(0.4, 150e-6 * p.mass) or w["state"] != want:
                continue
            if len(w["voted"]) >= CONFIRM_STATES:
                return {"rule": "U2", "mass": float(w["from"]), "to": float(w["to"]),
                        "region": int(w["region"]), "n_charges": len(w["voted"]),
                        "text": f"charge states from the decoder: its candidate at "
                                f"{w['from']:.2f} Da, taken by the fit as this form "
                                f"({len(w['voted'])} charge states)"}
    return None


def split_isobaric_forms(species: list[Species], reader=None, z_min: float = MIN_EXCESS_Z,
"""),
])
print("patched")
