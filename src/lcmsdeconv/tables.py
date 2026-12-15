"""The species table and the peak tables as the applications show them (no Qt).

The desktop application (:mod:`lcmsdeconv.gui.app`) and the browser front end
(:mod:`lcmsdeconv.web`) build their tables from these: the rows are read from a processed
result, nothing is processed again.
"""

from __future__ import annotations


def species_columns(rows: list[dict], merged: bool = False) -> list[tuple[str, str]]:
    """The species table's columns: the primary mass, the monoisotopic mass (an empty cell shows
    a dash, its tooltip the reason) and, where some row's primary is monoisotopic, the average
    mass; under an average primary the first mass column says it is the average mass. The areas
    of the base form, of all forms and merged (the area the all-forms percent is computed from),
    then both percents, the primary one (``merged``: all forms; else the base form) first and so
    marked."""
    mono = any(r.get("mass_type") == "mono" for r in rows)
    masses = ([("mass", "Mass (Da)"), ("mass_mono", "Monoisotopic (Da)"),
               ("mass_average", "Average (Da)")] if mono
              else [("mass", "Average mass (Da)"), ("mass_mono", "Monoisotopic (Da)")])
    pcts = [("percent_base", "% (base form, primary)"), ("percent_merged", "% (all forms)")]
    if merged:
        pcts = [("percent_merged", "% (all forms, primary)"), ("percent_base", "% (base form)")]
    # where the run split a species from an adduct form, the form and its parent, by row
    isobaric = [("isobaric_with_text", "Isobaric with")] if any(
        "isobaric_with" in r for r in rows) else []
    return ([("name", "Species")] + masses
            + [("delta_vs_main", "Δ vs main"), ("rt", "RT (min)"), ("area", "Area (base form)"),
               ("area_all_forms", "Area (all forms)"), ("area_merged", "Area (merged)")] + pcts
            + [("charges", "Charges"), ("mass_spread_ppm", "Spread (ppm)"),
               ("adducts", "Adducts")] + isobaric + [("annotation", "Annotation")])


#: the peak table's columns
PEAK_COLUMNS = [("id", "#"), ("rt", "RT (min)"), ("start", "Start"), ("end", "End"),
                ("area", "Area"), ("height", "Height"), ("width_half", "Width 50%"),
                ("area_pct", "Area %"), ("tailing", "Tailing"), ("code", "Code")]


def purity_peak_rows(result, table, reading: str) -> list[dict]:
    """The rows of the purity signal's peak table where the method scopes the UV purity: each
    peak's own values with its area % in ``reading`` (all, sample or ms; None where that reading
    does not count it), whether that reading counts it and why not, and its notes (shoulder,
    the scope's flag, the piece of the same species it belongs with). Read from the result: no
    processing."""
    from .quant.purity import reading_percents

    pcts = reading_percents(result.purity or {}).get(reading, {})
    per = (getattr(result, "uv_scope", None) or {}).get("peaks", {})
    rows = []
    for p in table.peaks:
        d = p.to_dict()
        e = per.get(p.id)
        d["reading_pct"] = pcts.get(p.id)
        d["counted"] = ("-" if e is None else "yes" if reading in e["counted_in"]
                        else f"no: {e['reasons'][reading]}")
        notes = [f for f in p.flags if f != "solvent"]
        if e is not None and e.get("flag"):
            notes.append(e["flag"])
        if e is not None and e.get("same_species_as") is not None:
            notes.append(f"same species as #{e['same_species_as']}")
        d["note"] = "; ".join(notes)
        rows.append(d)
    return rows


def species_rows(result, merged: bool | None = None) -> list[dict]:
    """The species table's rows: the impurity table's, each followed, where the adduct forms are
    listed unmerged, by its forms reported apart (folded or listed apart) as indented rows ("+Na
    form of 6,000.00", its amount and its share of the species' all forms)."""
    from .chem.adducts import adduct_label_text

    merged = bool(getattr(result, "adduct_forms_merged", False)) if merged is None else merged
    masses = {s.id: s.mass for s in getattr(result, "species", ())}
    rows = []
    for r in result.impurities:
        iw = r.get("isobaric_with")
        if isinstance(iw, dict):  # a species split from an adduct form: the form and its parent
            r = dict(r, isobaric_with_text=f"{adduct_label_text(iw.get('adduct_form') or '')} "
                                           f"form of {masses.get(iw.get('species'), 0.0):,.2f}")
        rows.append(r)
    forms = getattr(result, "adduct_forms", None) or []
    if merged or not forms:
        return rows
    by_parent: dict = {}
    for f in forms:
        if f.get("how") in ("folded", "marked"):
            by_parent.setdefault(f.get("parent"), []).append(f)
    out = []
    for r in rows:
        out.append(r)
        for f in sorted(by_parent.get(r.get("id"), []), key=lambda x: -(x.get("amount") or 0)):
            note = f"{100.0 * (f.get('share_of_parent') or 0.0):.1f} % of its all forms"
            if f.get("kept_out"):
                note += f"; {f['kept_out']}"
            if f.get("read_off"):
                note += f"; read one isotope off ({f['read_off']})"
            out.append({"id": f.get("id") if f.get("how") == "marked" else None,
                        "name": f"    {adduct_label_text(f.get('adduct') or '')} form of "
                                f"{r.get('mass', 0.0):,.2f}",
                        "mass": f.get("mass"), "mass_mono": f.get("mass_mono"),
                        "rt": f.get("rt_apex"), "area_all_forms": f.get("amount"),
                        "area_merged": 0.0 if f.get("kept_out") else f.get("amount"),
                        "percent_merged": f.get("percent_merged"), "annotation": note,
                        "form_row": True})
    return out
