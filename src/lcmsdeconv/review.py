"""Review of a result after processing: the interface, not yet an implementation.

The intended workflow has three stages:

1. software: the processing itself, with the isotope-peak test of charge states
   (:mod:`lcmsdeconv.features.charge_check`) listing and marking what it could not confirm;
2. model: a model that can read figures goes over each species' provenance figure and record
   (:class:`Reviewer`) and gives a decision per species and charge state;
3. human: an analyst re-checks those decisions; the confirmed ones make the confirmation
   report.

Only what stage 1 hands on is implemented here (:func:`review_items`,
:func:`review_status`). The model review, taking decisions into a result and the confirmation
report raise NotImplementedError: their shapes are fixed below so that code written against
them need not change when they are built.
"""
from __future__ import annotations

from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Any, Protocol, runtime_checkable

#: the stages of the workflow, in order
STAGES = ("software", "model", "human")
#: what a reviewer can say of a species or of one of its charge states
VERDICTS = ("confirmed", "rejected", "uncertain")
#: a result nobody has reviewed
NOT_REVIEWED = "not reviewed"


@dataclass
class ReviewItem:
    """What a reviewer is shown for one species."""

    species_id: int
    name: str
    mass: float
    mass_type: str
    polarity: int
    rt_apex: float
    #: the charge states listed as the species' own, and those only fitted
    charges_listed: list[int]
    charges_unconfirmed: list[int]
    unconfirmed_charge_share: float
    #: the isotope-peak test's record (``Species.charge_check``), None where it was not run
    charge_check: dict | None
    flags: list[str]
    annotations: list[str]
    #: the species' evidence figure and the provenance index, where provenance was written
    #: (``lcmsdeconv process --provenance``), relative to the output directory
    figure: str | None = None
    page: str | None = None

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass
class ReviewDecision:
    """A reviewer's decision on one species."""

    species_id: int
    #: "model" or "human"
    stage: str
    #: who or what decided (a model name, an analyst's initials)
    reviewer: str
    #: one of :data:`VERDICTS`, for the species as a whole
    verdict: str
    #: per charge state, one of :data:`VERDICTS`; a state not named keeps the software's reading
    charges: dict[int, str] = field(default_factory=dict)
    comment: str = ""
    #: when it was decided (ISO 8601)
    decided_at: str = ""

    def __post_init__(self) -> None:
        if self.stage not in STAGES[1:]:
            raise ValueError(f"stage must be one of {STAGES[1:]}, not {self.stage!r}")
        bad = [v for v in (self.verdict, *self.charges.values()) if v not in VERDICTS]
        if bad:
            raise ValueError(f"verdicts must be among {VERDICTS}, not {bad[0]!r}")

    def to_dict(self) -> dict[str, Any]:
        d = asdict(self)
        d["charges"] = {str(int(z)): v for z, v in sorted(self.charges.items())}
        return d


@runtime_checkable
class Reviewer(Protocol):
    """A stage-2 or stage-3 reviewer: given the items, one decision per species reviewed."""

    #: "model" or "human"
    stage: str

    def review(self, items: list[ReviewItem], outdir: Path | None = None) -> list[ReviewDecision]:
        """Decide on ``items``; ``outdir`` is the result directory their figures lie in."""
        ...


def review_items(result, outdir: str | Path | None = None) -> list[ReviewItem]:
    """The species of ``result`` as review items, strongest first. With ``outdir`` (the
    directory the result and its provenance were written to), each item names its provenance
    figure and page where they exist."""
    figures: dict[int, tuple[str | None, str | None]] = {}
    if outdir is not None:
        base = Path(outdir)
        page = "provenance.html" if (base / "provenance.html").exists() else None
        for s in result.species:
            figs = sorted((base / "evidence").glob(f"species-{int(s.id)}-*.png"))
            figures[s.id] = (str(figs[0].relative_to(base)) if figs else None, page)
    items = []
    for s in sorted(result.species, key=lambda x: -x.base_intensity):
        fig, page = figures.get(s.id, (None, None))
        items.append(ReviewItem(
            species_id=int(s.id), name=s.name, mass=float(s.mass), mass_type=s.mass_type,
            polarity=int(s.polarity), rt_apex=float(s.rt_apex),
            charges_listed=s.listed_charges(), charges_unconfirmed=s.unconfirmed_charges(),
            unconfirmed_charge_share=s.unconfirmed_charge_share(),
            charge_check=s.charge_check_dict(), flags=list(s.flags),
            annotations=list(s.annotations), figure=fig, page=page))
    return items


def review_status(decisions: list[ReviewDecision] | None = None) -> dict[str, Any]:
    """results.json's ``review`` block: which stages a result has been through. Processing
    writes it without decisions: "not reviewed"."""
    if decisions:
        raise NotImplementedError("recording review decisions in a result is not implemented yet")
    return {"status": NOT_REVIEWED, "stages": {"software": "done", "model": NOT_REVIEWED,
                                               "human": NOT_REVIEWED}}


class ModelReviewer:
    """Stage 2: a model that reads each species' figure. Not implemented."""

    stage = "model"

    def review(self, items: list[ReviewItem], outdir: Path | None = None) -> list[ReviewDecision]:
        raise NotImplementedError("review by a figure-reading model is not implemented yet")


def apply_decisions(result, decisions: list[ReviewDecision]):
    """Take reviewers' decisions into ``result`` (what is listed and marked; never an amount).
    Not implemented."""
    raise NotImplementedError("taking review decisions into a result is not implemented yet")


def confirmation_report(result, decisions: list[ReviewDecision], path: str | Path) -> Path:
    """Write the confirmation report of a result whose decisions a human re-checked. Not
    implemented."""
    raise NotImplementedError("the confirmation report is not implemented yet")
