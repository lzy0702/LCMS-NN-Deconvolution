"""Mobile-phase additives: the ion-pairing reagents, acids and salts a separation used.

A method names them in ``deconvolution.adducts.additives`` (keys of :data:`ADDITIVES`, or a
reagent of its own as "NAME=FORMULA" or a bare formula). Named, they decide the reagent adducts
the fit may use: the mode's own reagent adducts (the amines, acids and fluoro-alcohols of
:data:`lcmsdeconv.chem.adducts.MODE_DEFAULTS`) that none of them gives are left out, and theirs
are added. The cations the mode lists (Na, K, NH4) stay; an ammonium salt adds NH4.
``include`` and ``exclude`` still apply after them.

Each additive also brings its impurity profile: adduct states never fitted, only identified at
the run level (``identify_only``): the N-oxide of a tertiary amine (its oxidation product in a
stored mobile phase), the secondary amine a trialkylamine loses an alkyl group to, and for
tripropylamine the forms of the +177.16 Da unit seen on TPA/HFIP runs. And it names the
background ions of the TIC suggestions it gives (:data:`lcmsdeconv.chrom.tic.ADDITIVE_IONS`).

Isomeric reagents share a formula (TEA, hexylamine and N,N-dimethylbutylamine are C6H15N;
DIPEA and dibutylamine C8H19N; TPA and dibutylmethylamine C9H21N): mass cannot tell them apart,
so a form is labelled by the reagent the method names.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field

from .adducts import ADDUCTS, MODE_DEFAULTS, Adduct, AdductState, register_adduct
from .formula import Formula


@dataclass(frozen=True)
class Additive:
    """An additive: its key, names, formula and role, the adducts it gives the fit
    (``adducts``), the adduct states only identified (``identify_only``, its impurity profile)
    and the TIC background ions it gives (keys of ``ADDITIVE_IONS``). A salt names its parts
    (``parts``, keys of other additives) and gives what they give."""

    key: str
    name: str
    name_zh: str
    role: str  # amine | alcohol | acid | salt
    formula: str | None = None
    adducts: tuple[str, ...] = ()
    identify_only: tuple[str, ...] = ()
    background: tuple[str, ...] = ()
    parts: tuple[str, ...] = ()
    aliases: tuple[str, ...] = ()
    note_zh: str = ""


#: the roles, in the order the page groups them
ROLES = {"amine": "离子对试剂（胺）", "alcohol": "氟代醇", "acid": "酸", "salt": "盐（缓冲盐）"}

#: the +177.16 Da unit's forms on TPA/HFIP runs (rda_iprp_neg_oligo; chem/adducts.py)
_UNIT_177 = ("+177.16", "+177.16+H2O", "+TPAO+177.16", "+2×177.16")

_LIST = [
    # ion-pairing amines
    Additive("TEA", "triethylamine", "三乙胺", "amine", "C6H15N", ("TEA",),
             ("+TEAO", "+DEA"), ("tea", "tea_dimer")),
    Additive("TPA", "tripropylamine", "三丙胺", "amine", "C9H21N", ("TPAO",),
             ("+TPA", "+DPA", *_UNIT_177), ("tpa",),
             note_zh="实测的 TPA/HFIP 运行中 N-氧化物（TPAO）形成一串加合物，按加合物列拟合；三丙胺本身的"
                     "加合物很弱，只作识别（拟合它会把相距约 2 Da 的邻近物种当成其加合物）。"),
    Additive("TBA", "tributylamine", "三丁胺", "amine", "C12H27N", ("TBA",),
             ("+TBAO", "+DBA"), ("tba",)),
    Additive("HA", "hexylamine", "己胺", "amine", "C6H15N", ("HA",), (), ("tea",)),
    Additive("DMBA", "N,N-dimethylbutylamine", "N,N-二甲基丁胺", "amine", "C6H15N", ("DMBA",),
             ("+DMBAO",), ("tea",)),
    Additive("DEA", "diethylamine", "二乙胺", "amine", "C4H11N", ("DEA",), (), ()),
    Additive("DIPEA", "N,N-diisopropylethylamine", "N,N-二异丙基乙胺", "amine", "C8H19N",
             ("DIPEA",), ("+DIPEAO",), ("dipea",)),
    Additive("DBA", "dibutylamine", "二丁胺", "amine", "C8H19N", ("DBA",), (), ("dipea",)),
    Additive("DBMA", "dibutylmethylamine", "二丁基甲胺", "amine", "C9H21N", ("DBMA",),
             ("+DBMAO",), ("tpa",)),
    Additive("DMCHA", "N,N-dimethylcyclohexylamine", "N,N-二甲基环己胺", "amine", "C8H17N",
             ("DMCHA",), ("+DMCHAO",), ("dmcha",)),
    Additive("DHMA", "dihexylmethylamine", "二己基甲胺", "amine", "C13H29N", ("DHMA",),
             ("+DHMAO",), ("dhma",)),
    # fluoro-alcohols
    Additive("HFIP", "hexafluoroisopropanol", "六氟异丙醇", "alcohol", "C3H2F6O", ("HFIP",), (),
             ("hfip", "hfip2", "hfip3")),
    Additive("HFMIP", "hexafluoro-2-methyl-2-propanol", "六氟-2-甲基-2-丙醇", "alcohol",
             "C4H4F6O", ("HFMIP",), (), ()),
    # acids
    Additive("formic", "formic acid", "甲酸", "acid", "CH2O2", ("formate",), (),
             ("formate", "formate2"), aliases=("FA",)),
    Additive("acetic", "acetic acid", "乙酸", "acid", "C2H4O2", ("acetate",), (),
             ("acetate", "acetate2"), aliases=("AA", "HOAc")),
    Additive("propionic", "propionic acid", "丙酸", "acid", "C3H6O2", ("propionate",), (), ()),
    Additive("TFA", "trifluoroacetic acid", "三氟乙酸", "acid", "C2HF3O2", ("TFA",), (),
             ("tfa", "tfa2")),
    Additive("DFA", "difluoroacetic acid", "二氟乙酸", "acid", "C2H2F2O2", ("DFA",), (), ()),
    Additive("PFPA", "pentafluoropropionic acid", "五氟丙酸", "acid", "C3HF5O2", ("PFPA",), (),
             ()),
    Additive("HFBA", "heptafluorobutyric acid", "七氟丁酸", "acid", "C4HF7O2", ("HFBA",), (), ()),
    Additive("perchloric", "perchloric acid", "高氯酸", "acid", "HClO4", ("HClO4",), (), (),
             aliases=("HClO4",)),
    Additive("phosphoric", "phosphoric acid", "磷酸", "acid", "H3PO4", ("H3PO4",), (), (),
             aliases=("H3PO4",)),
    # salts: what their parts give
    Additive("TEAA", "triethylammonium acetate", "乙酸三乙铵", "salt", parts=("TEA", "acetic")),
    Additive("TEAB", "triethylammonium bicarbonate", "碳酸氢三乙铵", "salt", parts=("TEA",)),
    Additive("HAA", "hexylammonium acetate", "乙酸己铵", "salt", parts=("HA", "acetic")),
    Additive("TBAA", "tributylammonium acetate", "乙酸三丁铵", "salt", parts=("TBA", "acetic")),
    Additive("ammonium_acetate", "ammonium acetate", "乙酸铵", "salt", adducts=("NH4",),
             parts=("acetic",)),
    Additive("ammonium_formate", "ammonium formate", "甲酸铵", "salt", adducts=("NH4",),
             parts=("formic",)),
    Additive("ammonium_bicarbonate", "ammonium bicarbonate", "碳酸氢铵", "salt",
             adducts=("NH4",)),
]

#: the additives by key
ADDITIVES: dict[str, Additive] = {a.key: a for a in _LIST}
_BY_NAME: dict[str, Additive] = {}
for _a in _LIST:
    for _n in (_a.key, _a.name, *_a.aliases):
        _BY_NAME.setdefault(_n.lower(), _a)

#: the reagent adducts an additive can give the fit: a mode's defaults among them are left out
#: where the method names additives none of which gives them (cations stay)
REAGENT_ADDUCTS = frozenset(
    n for a in _LIST for n in a.adducts if ADDUCTS[n].category != "cation")

_CUSTOM = re.compile(r"^\s*(?:([A-Za-z][A-Za-z0-9_.+-]{0,31})\s*=\s*)?([A-Za-z0-9()]+)\s*$")


class AdditiveError(ValueError):
    """An additive entry that names no additive and is no formula (``message_zh``: the same in
    Chinese)."""

    def __init__(self, message: str, message_zh: str = ""):
        super().__init__(message)
        self.message_zh = message_zh or message


def _parts(a: Additive) -> list[Additive]:
    out = [a]
    for p in a.parts:
        out += _parts(ADDITIVES[p])
    return out


def _custom(entry: str) -> Additive:
    """A reagent of the method's own: "NAME=FORMULA" or a bare formula. Its adduct is registered
    (named NAME, or by its formula) with the formula; one with a name the registry holds for
    another formula is refused."""
    m = _CUSTOM.match(entry)
    if not m:
        raise AdditiveError(f"deconvolution.adducts.additives: {entry!r} is no additive "
                            f"({', '.join(ADDITIVES)}) and no 'NAME=FORMULA'",
                            f"{entry!r} 既不是列表中的添加剂（{'、'.join(ADDITIVES)}），也不是"
                            "「名称=化学式」")
    name, text = m.group(1), m.group(2)
    try:
        f = Formula(text)
        mass = float(f.mono_mass)
    except Exception as exc:
        raise AdditiveError(f"deconvolution.adducts.additives: {entry!r}: {text!r} is no "
                            "formula", f"{entry!r}：{text!r} 不是化学式") from exc
    if not mass > 0.5:
        raise AdditiveError(f"deconvolution.adducts.additives: {entry!r} adds no mass",
                            f"{entry!r} 的质量不大于 0")
    name = name or text
    known = ADDUCTS.get(name)
    if known is not None:
        if known.formula is None or abs(known.mass - mass) > 1e-6:
            raise AdditiveError(f"deconvolution.adducts.additives: {entry!r}: {name!r} is an "
                                f"adduct of another formula already",
                                f"{entry!r}：名称 {name!r} 已是另一化学式的加合物")
    else:
        amine = set(f.counts) <= {"C", "H", "N"} and "N" in f.counts
        register_adduct(Adduct(name, f, "amine" if amine else "other", 0))
    return Additive(name, name, name, "custom", text, (name,))


def additive(entry: str) -> Additive:
    """The additive an entry names (a key, a name or alias in any case), or a custom one
    ("NAME=FORMULA", a bare formula). Raises :class:`AdditiveError`."""
    if not isinstance(entry, str) or not entry.strip():
        raise AdditiveError(f"deconvolution.adducts.additives: {entry!r} names no additive",
                            f"{entry!r} 不是添加剂名称")
    a = _BY_NAME.get(entry.strip().lower())
    return a if a is not None else _custom(entry)


def additives_setting(value) -> list[str]:
    """``deconvolution.adducts.additives`` checked: a list of entries each :func:`additive`
    reads, without repeats, a listed additive written by its key. Raises ValueError
    otherwise."""
    if value is None:
        return []
    if isinstance(value, (str, bytes)) or not isinstance(value, (list, tuple)):
        raise AdditiveError(f"deconvolution.adducts.additives must be a list such as "
                            f"['TEA', 'HFIP'], not {value!r}",
                            f"须为添加剂的列表，如 ['TEA', 'HFIP']，收到 {value!r}")
    out: list[str] = []
    for entry in value:
        a = additive(entry)
        if a.key in (additive(x).key for x in out):
            raise AdditiveError(f"deconvolution.adducts.additives: {entry!r} is listed twice",
                                f"{entry!r} 与前面的一项是同一种添加剂")
        # a listed additive by its key ("triethylamine" is TEA); one of the method's own as given
        out.append(a.key if a.key in ADDITIVES else entry.strip())
    return out


@dataclass(frozen=True)
class Resolved:
    """The adduct settings a run uses: ``include``, ``exclude`` and ``identify_only`` as the
    method's additives make them (as the method writes them where it names none), and what the
    additives gave (``additives``: key, its fitted adducts, its identify-only states, its
    background ions)."""

    include: tuple[str, ...]
    exclude: tuple[str, ...]
    identify_only: tuple[str, ...]
    additives: tuple[dict, ...] = field(default=())

    @property
    def background(self) -> tuple[str, ...]:
        return tuple(dict.fromkeys(k for a in self.additives for k in a["background"]))


def resolve(settings) -> Resolved:
    """``settings`` (:class:`~lcmsdeconv.core.method.AdductSettings`) with its additives applied:
    the mode's reagent adducts none of them gives are excluded, theirs included, their
    identify-only states added after the method's own (a state of one adduct the fit is given,
    or one of its mass, is left out: the fit reads it)."""
    include = list(getattr(settings, "include", None) or ())
    exclude = list(getattr(settings, "exclude", None) or ())
    ident = list(getattr(settings, "identify_only", None) or ())
    entries = list(getattr(settings, "additives", None) or ())
    if not entries:
        return Resolved(tuple(include), tuple(exclude), tuple(ident))
    fitted: list[str] = []
    states: list[str] = []
    record = []
    for entry in entries:
        top = additive(entry)
        mine_fit, mine_id, mine_bg = [], [], []
        for a in _parts(top):
            mine_fit += [n for n in a.adducts if n not in mine_fit]
            mine_id += [s for s in a.identify_only if s not in mine_id]
            mine_bg += [k for k in a.background if k not in mine_bg]
        fitted += [n for n in mine_fit if n not in fitted]
        states += [s for s in mine_id if s not in states]
        record.append({"additive": top.key, "adducts": mine_fit, "identify_only": mine_id,
                       "background": mine_bg})
    mode = str(getattr(settings, "mode", "rplc") or "rplc").lower()
    defaults = MODE_DEFAULTS.get(mode, MODE_DEFAULTS["rplc"])
    drop = [n for n in defaults if n in REAGENT_ADDUCTS and n not in fitted]
    fitted_mass = [ADDUCTS[n].mass for n in fitted + include if n in ADDUCTS]
    for s in states:
        if s in ident:
            continue
        st = AdductState.from_label(s)
        if (len(st.counts) == 1 and st.counts[0][1] == 1
                and any(abs(st.mass - m) < 1e-3 for m in fitted_mass)):
            continue
        ident.append(s)
    include = [*fitted, *(n for n in include if n not in fitted)]
    exclude = [*(n for n in drop if n not in exclude), *exclude]
    return Resolved(tuple(include), tuple(exclude), tuple(ident), tuple(record))


def choices() -> list[dict]:
    """The additives as the settings page offers them: value, label, role, formula."""
    out = []
    for a in _LIST:
        formula = a.formula or " + ".join(
            (["NH4+"] if "NH4" in a.adducts else []) + [ADDITIVES[p].key for p in a.parts])
        out.append({"value": a.key, "label_zh": f"{a.key}（{a.name_zh}）",
                    "role": a.role, "role_zh": ROLES[a.role], "formula": formula})
    return out
