"""Which of a run's scans are processed, by polarity.

A reader gives each scan the polarity its file tags it with and marks the scans the file tags with
none (``Spectrum.polarity_tagged`` False; their ``polarity`` reads +1 until one is given them). The
polarity of every MS scan must be tagged in the file or stated: none is assumed.
:func:`select_polarities` gives the untagged scans the polarity stated for them
(``assume_polarity``: process_run's argument, the command line's ``--assume-polarity``, the desktop
application's "Untagged scans" choice, or the method's ``acquisition.assume_polarity``): positive,
negative, or ``cycle``, each the polarity of its position in the run's polarity-switching cycle
(:func:`untagged_structure`). It then picks the polarities the method processes
(``acquisition.polarity``). It refuses, with :class:`PolarityError`, a run with untagged scans and
no polarity stated for them, a statement the run's tags contradict, a method whose polarity has no
scans in the run, a run with no MS scans and no UV trace, and a polarity setting that is not one
of its values (the command line exits with code 3 on each); it warns where a Waters run holds a
polarity in a function that was not read.
"""

from __future__ import annotations

import dataclasses
from dataclasses import dataclass, field

from .method import assume_polarity_setting, polarity_setting
from .model import Run

SIGN = {"positive": 1, "negative": -1}
OTHER = {"positive": "negative", "negative": "positive"}
NAME = {1: "positive", -1: "negative"}
#: what may be stated for untagged scans, in the order remedies are offered
STATEMENTS = ("positive", "negative", "cycle")
#: a polarity-switching cycle is looked for with a period of 2 to 8 scans, in a run that holds at
#: least MIN_CYCLES whole cycles
CYCLE_PERIODS = range(2, 9)
MIN_CYCLES = 4
#: untagged scans in "blocks": at most MAX_BLOCKS runs of consecutive scans, each of at least
#: MIN_BLOCK scans (a segment of the run acquired, or converted, without tags)
MIN_BLOCK = 10
MAX_BLOCKS = 2

#: the sentence a refusal of a run read from a Thermo .raw file ends with (opentfraw 3.1.0's
#: README lists both misreadings); ``{mode}`` is the polarity the run may have been acquired in
THERMO_RAW_NOTE = (" opentfraw misreads the polarity of some Orbitrap Fusion Lumos, Ascend and "
                   "Eclipse files and reads SRM scans as positive: if this run was acquired in "
                   "{mode} mode, convert it to mzML with msconvert or ThermoRawFileParser (they "
                   "use Thermo's own reader) and process that.")
#: the sentence an error on a Thermo .raw run's untagged scans ends with
THERMO_UNTAGGED_NOTE = (" opentfraw found no polarity in these scans' metadata or filter string: "
                        "converting the file to mzML with msconvert or ThermoRawFileParser (they "
                        "use Thermo's own reader) may give them their tags.")
#: the rule an error on untagged scans with no polarity stated for them states
RULE = (" The polarity of every MS scan must be tagged in the file or stated (some converters "
        "leave the tag out: convert the file again with its polarity tags, or state it); none is "
        "assumed.")
#: how the record's structures read in its text (:func:`untagged_text`)
STRUCTURE_TEXT = {"all": "", "alternating": "alternating with the tagged scans",
                  "cyclic": "at positions of the polarity-switching cycle",
                  "blocks": "in blocks of consecutive scans",
                  "scattered": "scattered among the tagged scans"}


class PolarityError(ValueError):
    """The run cannot be processed with the polarity settings given: some of its MS scans carry no
    polarity tag and no polarity is stated for them, the polarity stated for them is refused (the
    run's tags contradict it), the method's polarity has no scans in it, it has no MS scans (and no
    UV trace), or a polarity setting is not one of its values. The command line exits with code 3.

    ``tags`` holds the run's scans by tag (:meth:`lcmsdeconv.core.model.Run.polarity_tags`);
    ``remedies`` the statements for its untagged scans (positive, negative, cycle) that let the
    method process the run, only the one the run's tags point to where they point to one;
    ``remedy`` the statement where there is one to offer, else None (none, or a choice between
    several: ``remedies``); ``waters_function`` the Waters function that holds tagged scans of the
    method's polarity where the function read holds none, else None; ``structure`` how the
    untagged scans lie among the tagged ones (:class:`UntaggedStructure`'s ``kind``), None where
    every scan is tagged."""

    def __init__(self, message: str, tags: dict[str, int], remedy: str | None = None,
                 waters_function: int | None = None, remedies: tuple[str, ...] | None = None,
                 structure: str | None = None):
        super().__init__(message)
        self.tags = dict(tags)
        self.remedy = remedy
        self.remedies = tuple(remedies) if remedies is not None else (
            (remedy,) if remedy else ())
        self.waters_function = waters_function
        self.structure = structure


@dataclass
class PolaritySelection:
    #: the run with its untagged scans given the stated polarity (the run itself where that
    #: changes no scan)
    run: Run
    #: the polarities processed (+1, -1), in order; [] for a run with no MS scans but a UV trace
    polarities: list[int]
    #: what results.json and provenance.json record as "polarity"; None where every scan is tagged
    record: dict | None = None
    warnings: list[str] = field(default_factory=list)


@dataclass
class UntaggedStructure:
    """How a run's untagged scans lie among its tagged ones, the scans taken in the order the run
    holds them (the file's).

    ``kind``:

    - ``all``: no scan is tagged;
    - ``alternating``: they sit at the positions of a cycle of ``period`` scans that no tagged scan
      holds (a polarity-switching run whose scans of one polarity lost their tags);
    - ``cyclic``: they sit at positions of the run's polarity-switching cycle that its tagged scans
      give a polarity (``at`` names the polarities of those positions);
    - ``blocks``: they form at most two runs of at least 10 consecutive scans each (a segment of the
      run acquired, or converted, without tags);
    - ``scattered``: otherwise.

    A cycle has a period of 2 to 8 scans, and the run holds at least 4 whole cycles of it. Where the
    tagged scans carry both polarities, the run's polarity-switching cycle is the shortest period
    at which the tagged scans at each position all carry one polarity (``period`` and
    ``positions`` are set for ``blocks`` and ``scattered`` too where there is one). Where they
    carry one polarity, every period passes that test, and ``alternating`` is looked for at the
    shortest period at which every untagged scan sits at a position no tagged scan holds; such a
    run has no polarity-switching cycle otherwise."""

    kind: str
    #: the cycle's period in scans; None where the run has none
    period: int | None = None
    #: per position of the cycle: +1 or -1 where two or more tagged scans sit at it (all of that
    #: polarity), 0 where no tagged scan does, None where one does
    positions: tuple = ()
    #: alternating: the polarity the open positions presumably hold (the other one) where the
    #: tagged scans all carry one polarity, else None
    open_polarity: str | None = None
    #: cyclic: the polarities of the positions the untagged scans sit at ("positive", "negative")
    at: tuple[str, ...] = ()
    #: cyclic: the untagged scans by the polarity their position gives them
    read: dict[str, int] = field(default_factory=dict)
    #: the lengths of the runs of consecutive untagged scans, in order
    runs: tuple[int, ...] = ()


def _scans(n: int) -> str:
    return f"{n} MS {'scan' if n == 1 else 'scans'}"


def _verb(n: int, one: str, more: str) -> str:
    """``one`` for a count of 1, else ``more`` ("carries" / "carry", "was" / "were")."""
    return one if n == 1 else more


def _or(words) -> str:
    """"a", "a or b", "a, b or c"."""
    words = list(words)
    return words[0] if len(words) == 1 else ", ".join(words[:-1]) + " or " + words[-1]


def describe_tags(tags: dict[str, int]) -> str:
    """The run's scans by tag, as text: "its 720 MS scans carry no polarity tag", "its 692 MS
    scans are tagged positive", "of its 720 MS scans, 300 are tagged positive, 400 are tagged
    negative and 20 carry no polarity tag"."""
    pos, neg, none = tags["positive"], tags["negative"], tags["untagged"]
    total = pos + neg + none
    if total == 0:
        return "it holds no MS scans"
    if none == total:
        return f"its {_scans(total)} {_verb(total, 'carries', 'carry')} no polarity tag"
    if pos == total or neg == total:
        return (f"its {_scans(total)} {_verb(total, 'is', 'are')} tagged "
                f"{'positive' if pos else 'negative'}")
    parts = [f"{n} {_verb(n, 'is', 'are')} tagged {w}"
             for n, w in ((pos, "positive"), (neg, "negative")) if n]
    if none:
        parts.append(f"{none} {_verb(none, 'carries', 'carry')} no polarity tag")
    return f"of its {_scans(total)}, " + ", ".join(parts[:-1]) + " and " + parts[-1]


def stated_text(source: str | None) -> str:
    """Where a polarity for untagged scans was stated, as text: "option" (process_run's
    assume_polarity: the command line's --assume-polarity, the desktop application's "Untagged
    scans" choice) or "method" (acquisition.assume_polarity)."""
    return ("the method's acquisition.assume_polarity" if source == "method"
            else "assume_polarity: --assume-polarity, or Untagged scans in the desktop application")


def untagged_text(record: dict) -> str:
    """A polarity record's untagged scans and how they were read, as text: "720 scans without a
    polarity tag read as negative", "12 scans without a polarity tag, alternating with the tagged
    scans, read as negative", "4 scans without a polarity tag, at positions of the
    polarity-switching cycle, read from the cycle (2 positive, 2 negative)"."""
    n = record["untagged"]
    text = f"{n} {'scan' if n == 1 else 'scans'} without a polarity tag"
    structure = record.get("structure") or ""
    where = "" if n == 1 and structure == "scattered" else STRUCTURE_TEXT.get(structure, "")
    read = record["untagged_read_as"]
    if isinstance(read, dict):
        how = ("read from the cycle ("
               + ", ".join(f"{v} {k}" for k, v in read.items() if v) + ")")
    else:
        how = f"read as {read}"
    return text + (f", {where}, {how}" if where else f" {how}")


def record_text(record: dict) -> str:
    """A polarity record (``ProcessResult.polarity``) as text, for the report's and the provenance
    page's headers: "720 scans without a polarity tag read as negative, as stated (...)"."""
    stated = record.get("stated")
    return untagged_text(record) + (f", as stated ({stated_text(stated)})" if stated else "")


def how_to_state(statement: str) -> str:
    """How a polarity (or cycle) is stated for untagged scans, in each place it can be."""
    choice = "from the switching cycle" if statement == "cycle" else statement
    return (f"--assume-polarity {statement} (desktop application: Untagged scans: {choice}; "
            f"method: acquisition.assume_polarity: {statement})")


def _how_to_state_any(statements) -> str:
    """How one of several statements is stated: "--assume-polarity positive or negative (...)"."""
    return (f"--assume-polarity {_or(statements)} (desktop application: Untagged scans; method: "
            "acquisition.assume_polarity)")


def _runs(indices: list[int]) -> list[int]:
    """The lengths of the runs of consecutive numbers in ``indices`` (ascending)."""
    out: list[int] = []
    for k, i in enumerate(indices):
        if k and i == indices[k - 1] + 1:
            out[-1] += 1
        else:
            out.append(1)
    return out


def untagged_structure(run: Run) -> UntaggedStructure | None:
    """How the run's untagged scans lie among its tagged ones (:class:`UntaggedStructure`); None
    where every scan is tagged."""
    tags = [(1 if s.polarity > 0 else -1) if s.polarity_tagged else 0 for s in run.spectra]
    untagged = [i for i, t in enumerate(tags) if not t]
    if not untagged:
        return None
    runs = tuple(_runs(untagged))
    if len(untagged) == len(tags):
        return UntaggedStructure("all", runs=runs)
    n = len(tags)
    # the periods at which the tagged scans at each position all carry one polarity
    periods: list[tuple[int, tuple]] = []
    for k in CYCLE_PERIODS:
        if n < MIN_CYCLES * k:
            break
        held: list[set[int]] = [set() for _ in range(k)]
        count = [0] * k
        for i, t in enumerate(tags):
            if t:
                held[i % k].add(t)
                count[i % k] += 1
        if any(len(h) > 1 for h in held):
            continue
        periods.append((k, tuple((next(iter(h)) if count[r] >= 2 else None) if h else 0
                                 for r, h in enumerate(held))))
    polarities = {t for t in tags if t}
    cycle = None
    if len(polarities) == 2:  # the run's polarity-switching cycle: the shortest such period
        cycle = periods[0] if periods else None
        if cycle is not None:
            k, positions = cycle
            at = {positions[i % k] for i in untagged}
            if at == {0}:
                return UntaggedStructure("alternating", k, positions, runs=runs)
            if at <= {1, -1}:
                read = {"positive": sum(positions[i % k] > 0 for i in untagged),
                        "negative": sum(positions[i % k] < 0 for i in untagged)}
                return UntaggedStructure("cyclic", k, positions,
                                         at=tuple(NAME[p] for p in (1, -1) if p in at),
                                         read=read, runs=runs)
    else:  # one polarity tagged: every period passes, and none is a switching cycle
        for k, positions in periods:
            if all(positions[i % k] == 0 for i in untagged):
                return UntaggedStructure("alternating", k, positions,
                                         open_polarity=OTHER[NAME[polarities.pop()]],
                                         runs=runs)
    period, positions = cycle if cycle is not None else (None, ())
    kind = ("blocks" if len(runs) <= MAX_BLOCKS and min(runs) >= MIN_BLOCK else "scattered")
    return UntaggedStructure(kind, period, positions, runs=runs)


def _refusal(structure: UntaggedStructure, tags: dict[str, int], stated: str) -> str | None:
    """Why ``stated`` is refused for the run's untagged scans, None where it is accepted:
    for cycle, "no tags" (no scan is tagged), "one polarity" (the tagged scans carry one
    polarity), "no cycle" (they follow no switching cycle) or "open" (an untagged scan sits at a
    position no two tagged scans give a polarity); for positive or negative, "both" (the untagged
    scans sit at positions of both polarities in the switching cycle), "other" (at positions of
    the other polarity only) or "contradiction" (they are scattered, and every tagged scan has the
    other polarity)."""
    pos, neg = tags["positive"], tags["negative"]
    if stated == "cycle":
        if structure.kind == "cyclic":
            return None
        if pos + neg == 0:
            return "no tags"
        if not (pos and neg):
            return "one polarity"
        return "no cycle" if structure.period is None else "open"
    if structure.kind == "cyclic":
        if len(structure.at) == 2:
            return "both"
        return "other" if structure.at == (OTHER[stated],) else None
    if structure.kind == "scattered" and pos + neg > 0 and tags[stated] == 0:
        return "contradiction"
    return None


def _gives_scans(structure: UntaggedStructure, tags: dict[str, int], wanted: str,
                 stated: str) -> bool:
    """Whether the method's polarity has scans once ``stated`` is applied (auto, both: always)."""
    if wanted not in SIGN:
        return True
    read = structure.read if stated == "cycle" else {stated: tags["untagged"]}
    return tags[wanted] + read.get(wanted, 0) > 0


def _remedies(structure: UntaggedStructure | None, tags: dict[str, int], wanted: str,
              exclude: str | None = None) -> tuple[str | None, tuple[str, ...]]:
    """(remedy, remedies): the statements for the run's untagged scans that are accepted and let
    the method process the run (``exclude`` left out: the one refused or applied already), only
    the one the run's tags point to where they point to one (the open positions' polarity of
    alternating untagged scans, cycle for scans at positions of both polarities); the remedy is
    the one statement where there is one to offer."""
    if structure is None:
        return None, ()
    valid = [c for c in STATEMENTS if c != exclude and _refusal(structure, tags, c) is None
             and _gives_scans(structure, tags, wanted, c)]
    pointed = (structure.open_polarity if structure.kind == "alternating"
               else "cycle" if structure.kind == "cyclic" and len(structure.at) == 2 else None)
    if pointed in valid:
        return pointed, (pointed,)
    return (valid[0] if len(valid) == 1 else None), tuple(valid)


def _structure_text(structure: UntaggedStructure, none: int) -> str:
    """A sentence on how the untagged scans lie among the tagged ones ("" where no scan is
    tagged, or where a single one lies among them)."""
    s = structure
    if s.kind == "alternating":
        text = (f" The untagged scans alternate with the tagged ones, at the positions of a cycle of "
                f"{s.period} scans that no tagged scan holds")
        return text + (f", as in a polarity-switching run whose {s.open_polarity} scans lost their "
                       "tags." if s.open_polarity else ".")
    if s.kind == "cyclic":
        if len(s.at) == 2:
            return (f" The untagged scans sit at positions of the run's polarity-switching cycle "
                    f"({s.period} scans) of both polarities, which its tagged scans give.")
        where = (f"a {s.at[0]} scan's position" if none == 1
                 else f"the {s.at[0]} scans' positions")
        return (f" The untagged {_verb(none, 'scan sits', 'scans sit')} at {where} in the run's "
                f"polarity-switching cycle ({s.period} scans).")
    if s.kind == "blocks":
        if len(s.runs) == 1:
            return f" The untagged scans form one block of {s.runs[0]} consecutive scans."
        return (f" The untagged scans form two blocks of consecutive scans ({s.runs[0]} and "
                f"{s.runs[1]}).")
    if s.kind == "scattered" and none > 1:
        return " The untagged scans are scattered among the tagged ones."
    return ""


def _remedy_text(structure: UntaggedStructure, tags: dict[str, int], wanted: str,
                 remedy: str | None, remedies: tuple[str, ...]) -> str:
    """The sentence that names the statement to make for the untagged scans, or, where none lets
    the method process the run, the method to use."""
    pos, neg, none = tags["positive"], tags["negative"], tags["untagged"]
    if remedy in SIGN:
        if pos + neg == 0:
            return f" If the run was acquired in {remedy} mode, state it: {how_to_state(remedy)}."
        return (f" If {_verb(none, 'it is a', 'they are')} {remedy} "
                f"{_verb(none, 'scan', 'scans')}, state it: {how_to_state(remedy)}.")
    if remedy == "cycle":
        return (" State cycle to give each the polarity of its position in the cycle: "
                f"{how_to_state('cycle')}.")
    if remedies:
        what = (f"{_or(r for r in remedies if r != 'cycle')}, or cycle to give each the polarity "
                "of its position in the switching cycle" if "cycle" in remedies
                else f"{_verb(none, 'its', 'their')} polarity")
        return f" State {what}: {_how_to_state_any(remedies)}."
    # none lets this method process the run: it processes one polarity, that of no tagged scan
    other = OTHER[wanted]
    remedy2, remedies2 = _remedies(structure, tags, other)
    how = (f"state {remedy2}: {how_to_state(remedy2)}" if remedy2
           else f"state the polarity of the untagged scans: {_how_to_state_any(remedies2)}")
    return (f" No polarity stated for {_verb(none, 'it', 'them')} lets this method process the "
            f"run, which processes {wanted} scans only (acquisition.polarity: {wanted}): process "
            f"it with a method for {other} scans (acquisition.polarity: {other} or auto) and "
            f"{how}.")


def _waters_note(run: Run, polarities: tuple[str, ...]) -> tuple[str, str, int | None]:
    """What the Waters functions not read hold of ``polarities`` (positive and/or negative), from
    ``run.meta["waters_polarities"]`` (:func:`lcmsdeconv.io.mzml.read_mzml`): ("", "", None)
    where it is absent or tells nothing. Else (the function read, as "Of this Waters run,
    function 1 was read (MS1 scans by function: {...})"; what another function holds, as
    "function 2 holds 20 negative scans: read it with --waters-function 2 (...)."; that function,
    or None where it holds scans without a polarity tag only, which may be of any polarity)."""
    record = run.meta.get("waters_polarities") or {}
    chosen = run.meta.get("function")
    if chosen not in record:
        return "", "", None
    mine = record[chosen]
    head = (f"Of this Waters run, function {chosen} was read (MS1 scans by function: "
            f"{run.meta.get('waters_functions')})")
    for fn, tags in record.items():
        held = [w for w in polarities if fn != chosen and tags[w] and not mine[w]]
        if held:
            return head, (f"function {fn} holds {tags[held[0]]} {held[0]} scans: read it with "
                          f"--waters-function {fn} (desktop application: lcmsdeconv gui --run "
                          f"FILE --waters-function {fn})."), fn
    if mine["untagged"]:
        for fn, tags in record.items():
            if fn != chosen and tags["untagged"]:
                return head, (f"function {fn} was not, and its scans carry no polarity tag "
                              "either: if the run switches polarity between functions, read "
                              f"the other with --waters-function {fn}."), None
    return "", "", None


def _tagged_as(tags: dict[str, int]) -> str:
    """What a Waters function's scans are tagged, as text: "tagged positive", "tagged positive
    and negative", "without a polarity tag"."""
    words = [w for w in ("positive", "negative") if tags[w]]
    return f"tagged {' and '.join(words)}" if words else "without a polarity tag"


def _thermo_note(run: Run, mode: str) -> str:
    return THERMO_RAW_NOTE.format(mode=mode) if run.meta.get("format") == "thermo-raw" else ""


def _undetermined(run: Run, tags: dict[str, int], structure: UntaggedStructure,
                  wanted: str) -> PolarityError:
    """The error on untagged scans with no polarity stated for them: the counts, the rule, how the
    untagged scans lie, a Waters function that may hold them, and the statement to make."""
    pos, neg, none = tags["positive"], tags["negative"], tags["untagged"]
    remedy, remedies = _remedies(structure, tags, wanted)
    carry, them = _verb(none, "carries", "carry"), _verb(none, "it", "them")
    if pos + neg == 0:
        text = (f"the run's {_scans(none)} {carry} no polarity tag, and no polarity is stated for "
                f"{them}.")
    else:
        text = (f"{none} of the run's {_scans(pos + neg + none)} {carry} no polarity tag, and no "
                f"polarity is stated for {them}; "
                + _verb(pos + neg, "the other is tagged (", "the others are tagged (")
                + ", ".join(f"{n} {w}" for n, w in ((pos, "positive"), (neg, "negative")) if n)
                + ").")
    text += RULE + _structure_text(structure, none)
    head, clause, function = _waters_note(
        run, (wanted,) if wanted in SIGN else ("positive", "negative"))
    if clause:
        text += f" {head}; {clause}"
    text += _remedy_text(structure, tags, wanted, remedy, remedies)
    if wanted == "both" and pos + neg == 0:
        text += (" A polarity-switching run whose scans all lost their tags cannot be processed "
                 "as one: convert it again with its polarity tags.")
    if run.meta.get("format") == "thermo-raw":
        text += THERMO_UNTAGGED_NOTE
    return PolarityError(text, tags, remedy, function, remedies, structure.kind)


def _refused(run: Run, tags: dict[str, int], structure: UntaggedStructure, wanted: str,
             stated: str, source: str, refusal: str) -> PolarityError:
    """The error on a statement the run's tags contradict (:func:`_refusal`)."""
    none = tags["untagged"]
    remedy, remedies = _remedies(structure, tags, wanted, exclude=stated)
    text = (f"cycle, stated for scans without a polarity tag ({stated_text(source)}), is "
            "refused: " if stated == "cycle" else
            f"the polarity stated for scans without a polarity tag, {stated} "
            f"({stated_text(source)}), is refused: ")
    k = structure.period
    if refusal == "contradiction":
        other = OTHER[stated]
        text += (f"the run's tagged scans are all {other} ({describe_tags(tags)}), and a stated "
                 "polarity must agree with the tags.")
        if remedy:
            text += f" State {remedy}: {how_to_state(remedy)}."
        else:
            # the method processes the stated polarity only, which no tagged scan has: stating the
            # tags' polarity leaves it no scan, so name a method that fits, with that statement
            text += (f" The method processes {stated} scans only: process the run with a method "
                     f"for {other} scans (acquisition.polarity: {other} or auto)"
                     + (f" whose acquisition.assume_polarity is {other}." if source == "method"
                        else f", stating {other}: {how_to_state(other)}."))
        return PolarityError(text + _thermo_note(run, stated), tags, remedy, None, remedies,
                             structure.kind)
    if refusal == "both":
        text += (f"the untagged scans sit at positions of the run's polarity-switching cycle ({k} "
                 f"scans) of both polarities ({describe_tags(tags)}), and one stated polarity "
                 "would read some of them with the wrong one.")
    elif refusal == "other":
        held = structure.at[0]
        where = (f"sits at a {held} scan's position" if none == 1
                 else f"sit at the {held} scans' positions")
        text += (f"the untagged {_verb(none, 'scan', 'scans')} {where} in the run's "
                 f"polarity-switching cycle ({k} scans; {describe_tags(tags)}).")
    elif refusal == "no tags":
        text += (f"the run's {_scans(none)} {_verb(none, 'carries', 'carry')} no polarity tag, so "
                 "no tagged scan gives a polarity-switching cycle.")
    elif refusal == "one polarity":
        held = "positive" if tags["positive"] else "negative"
        text += (f"the run's tagged scans are all {held} ({describe_tags(tags)}), so they follow "
                 "no polarity-switching cycle." + _structure_text(structure, none))
    elif refusal == "no cycle":
        text += (f"the tagged scans follow no polarity-switching cycle ({describe_tags(tags)}): "
                 "at no period of 2 to 8 scans do the tagged scans at each position all carry "
                 "one polarity." + _structure_text(structure, none))
    else:  # open: untagged scans at positions no two tagged scans give a polarity
        off = sum(1 for i, s in enumerate(run.spectra)
                  if not s.polarity_tagged and structure.positions[i % k] not in (1, -1))
        who = ("the untagged scans sit" if off == none
               else f"{off} of the {none} untagged scans {_verb(off, 'sits', 'sit')}")
        text += (f"{who} at {_verb(off, 'a position', 'positions')} of the run's "
                 f"polarity-switching cycle ({k} scans) that no two tagged scans give a polarity "
                 f"({describe_tags(tags)})."
                 + ("" if structure.kind == "alternating" else _structure_text(structure, none)))
    text += _remedy_text(structure, tags, wanted, remedy, remedies)
    return PolarityError(text, tags, remedy, None, remedies, structure.kind)


def _no_scans(run: Run, tags: dict[str, int], structure: UntaggedStructure | None, wanted: str,
              stated: str | None, source: str | None) -> PolarityError:
    """The error on a method whose polarity has no scans in the run, once the stated polarity is
    applied."""
    none = tags["untagged"]
    remedy, remedies = _remedies(structure, tags, wanted, exclude=stated)
    text = (f"the method processes {wanted} scans (acquisition.polarity: {wanted}), but the run "
            f"has none: {describe_tags(tags)}")
    if none:
        how = "read from the cycle" if stated == "cycle" else f"read as {stated}"
        text += f", {how}, as stated ({stated_text(source)})."
    elif stated:
        text += (f". The polarity stated for scans without a polarity tag, {stated} "
                 f"({stated_text(source)}), applies to none: every scan carries a tag.")
    else:
        text += "."
    head, clause, function = _waters_note(run, (wanted,))
    if clause:
        text += f" {head}; {clause}"
    if remedy == wanted:
        who = ("the run was" if tags["positive"] + tags["negative"] == 0
               else _verb(none, "the untagged scan was", "the untagged scans were"))
        text += f" If {who} acquired in {wanted} mode, state it: {how_to_state(remedy)}."
    elif remedies:
        text += _remedy_text(structure, tags, wanted, remedy, remedies)
    else:
        other = OTHER[wanted]
        what = f"function {run.meta.get('function')}" if function else "it"
        text += (f" Process {what} with a method for {other} scans (acquisition.polarity: "
                 f"{other} or auto).")
    return PolarityError(text + _thermo_note(run, wanted), tags, remedy, function, remedies,
                         structure.kind if structure is not None else None)


def _waters_warning(run: Run, tags: dict[str, int], wanted: str) -> list[str]:
    """Under auto or both: a warning naming a Waters function not read that holds a polarity the
    function read has no tagged scan of."""
    if wanted in SIGN:
        return []
    lacking = tuple(w for w in ("positive", "negative") if not tags[w])
    head, clause, function = _waters_note(run, lacking)
    if function is None:
        return []
    every = "both polarities" if wanted == "both" else "every polarity the run has"
    mine = run.meta["waters_polarities"][run.meta["function"]]
    return [f"the method processes {every} (acquisition.polarity: {wanted}), but only one "
            f"function of a Waters run is read. {head}, its scans {_tagged_as(mine)}; {clause}"]


def _given(run: Run, structure: UntaggedStructure, stated: str) -> tuple[Run, str | dict]:
    """The run with each untagged scan given the stated polarity, or with cycle the polarity of
    its position in the cycle (the run itself where that changes no scan), and what the record
    says they were read as."""
    if stated == "cycle":
        k, positions = structure.period, structure.positions
        signs = [positions[i % k] for i in range(len(run.spectra))]
        read_as: str | dict = dict(structure.read)
    else:
        signs = [SIGN[stated]] * len(run.spectra)
        read_as = stated
    spectra = [s if s.polarity_tagged or s.polarity == sign
               else dataclasses.replace(s, polarity=sign)
               for s, sign in zip(run.spectra, signs)]
    if all(a is b for a, b in zip(spectra, run.spectra)):
        return run, read_as
    return Run(spectra, dict(run.chromatograms), run.name, run.source, run.meta), read_as


def select_polarities(run: Run, method_polarity: str | None = "auto", assumed: str | None = None,
                      assumed_from: str | None = None) -> PolaritySelection:
    """The scans of ``run`` to process, by polarity.

    ``assumed`` (positive, negative, cycle or None) is what is stated for the scans the file gives
    no polarity tag, ``assumed_from`` where it was stated ("option": process_run's argument, the
    command line's --assume-polarity, the desktop application's choice; "method":
    acquisition.assume_polarity). Where the run has such scans, a statement is needed:
    PolarityError where none is made, whatever the method's polarity; positive or negative gives
    every untagged scan that polarity (tagged scans keep their tags), and cycle gives each the
    polarity of its position in the run's polarity-switching cycle. A statement is refused where
    the run's tags contradict it (:func:`untagged_structure`, :func:`_refusal`); where every scan
    is tagged it is not used.

    ``method_polarity`` (acquisition.polarity; None reads as auto) picks the polarities
    processed: positive or negative that one, auto and both every polarity the run then has.
    Where that is none - the method's polarity has no scans in the run - PolarityError names
    what the run holds and the remedies there are. A run with no MS scans is refused too, unless
    it has a UV trace, which is then integrated alone (polarities [], with a warning).

    The record (``PolaritySelection.record``) is None where every scan is tagged: the run, its
    polarities and the result are then exactly those of a run read before untagged scans were
    told apart (bar the warning on a Waters function not read, see :func:`_waters_note`)."""
    tags = run.polarity_tags()
    try:
        wanted = polarity_setting(method_polarity)
    except ValueError as exc:  # a method built or edited with another value
        raise PolarityError(str(exc), tags) from exc
    try:
        stated = assume_polarity_setting(assumed)
    except ValueError as exc:
        if assumed_from == "method":
            raise PolarityError(str(exc), tags) from exc
        raise PolarityError(f"assume_polarity must be 'positive', 'negative', 'cycle' or None, "
                            f"not {assumed!r}", tags) from exc
    source = (assumed_from or "option") if stated is not None else None
    pos, neg, none = tags["positive"], tags["negative"], tags["untagged"]
    if pos + neg + none == 0:
        if run.uv_traces():
            return PolaritySelection(run, [], None, [
                "the run holds no MS scans: only its UV trace is integrated"])
        head, clause, _function = _waters_note(run, ("positive", "negative"))
        raise PolarityError("the run has no MS scans to process (a file's MS1 scans are read)."
                            + (f" {head}; {clause}" if clause else ""), tags)
    structure = None
    record = None
    if none:
        structure = untagged_structure(run)
        if stated is None:
            raise _undetermined(run, tags, structure, wanted)
        refusal = _refusal(structure, tags, stated)
        if refusal is not None:
            raise _refused(run, tags, structure, wanted, stated, source, refusal)
        run, read_as = _given(run, structure, stated)
        record = {"tagged": {"positive": pos, "negative": neg}, "untagged": none,
                  "untagged_read_as": read_as, "stated": source, "structure": structure.kind}
    # where every scan is tagged, a statement applies to none, and the run is returned as it is
    present = sorted({s.polarity for s in run.spectra})
    polarities = [p for p in present if p == SIGN[wanted]] if wanted in SIGN else present
    if not polarities:  # positive or negative: the run's scans are all of the other polarity
        raise _no_scans(run, tags, structure, wanted, stated, source)
    return PolaritySelection(run, polarities, record, _waters_warning(run, tags, wanted))
