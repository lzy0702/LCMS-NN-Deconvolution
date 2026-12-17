"""Sample information: the theoretical masses of an expected molecule, and its match to species.

A target is described by a spec (a JSON-able dict, :func:`compute`): an elemental formula, a
nucleic-acid sequence or base composition (with its phosphorothioate linkages and end groups), a
peptide sequence or amino-acid composition (with its termini and disulfides), or an expected mass.
:func:`compute` checks the spec and returns the composition, its monoisotopic, average and most
abundant masses and its isotope pattern, with a small set of chemically certain related products
(:func:`related`); :func:`match` compares a result with deconvolved species. The target never
changes processing: it is a reference for the person reading the results.

Composition rules:

* Oligonucleotides are built from phosphodiester residues (the nucleoside 5'-monophosphate less
  water; :data:`DNA_RESIDUES`, :data:`RNA_RESIDUES`). A linear oligonucleotide with a 5'-OH and a
  3'-OH is the sum of its residues less HPO3 plus H2O; a 5'- or a 3'-phosphate adds HPO3 each; a
  phosphorothioate linkage replaces one non-bridging O by S. Besides the one-letter notation a
  sequence may be written residue by residue (``mA*fC*dG dMeC``, :mod:`.oligo_tokens`) from the
  library of :mod:`.oligo_library`, with end groups from that library or defined in the spec
  (``end_groups``: a SMILES read by :mod:`.smiles`, a formula or a mass alone), the linkage
  convention of the source (``linkage_convention``) and a published mass to compare with
  (``reference_mass``). A spec that uses none of these is computed exactly as before they
  existed (:func:`_is_legacy_spec`). :func:`library` lists the library for the page.
* Peptides are the residues of :data:`lcmsdeconv.synth.compounds.AA_FORMULA` (and
  selenocysteine U, pyrrolysine as Pyl) plus H2O (free acid) or NH3 (C-terminal amide); an
  N-terminal acetyl adds C2H2O, a disulfide removes H2. Sequences are one-letter or three-letter
  codes (:func:`_peptide_sequence_text`); a notation that could be read two ways is an error.
  ``synthesis`` names the protecting-group scheme the synthesis used ("fmoc", the default,
  "boc", or "unknown" for a sample whose origin is not known, which lists both schemes and lets
  :func:`match` guess from what the run holds); ``protecting_groups`` adds groups by id
  (:data:`lcmsdeconv.chem.peptide_library.PROTECTING_GROUPS`) beyond the scheme's own, for an
  orthogonal group a particular process uses.
* ``conjugates`` names the conjugate and linker groups a peptide or nucleic-acid target carries
  (ids of :data:`lcmsdeconv.chem.peptide_library.CONJUGATE_GROUPS`, each with a ``count``): a
  fatty-acid or diacid side chain, a γGlu or AEEA spacer, a maleimide linker, a label, a chelator
  or a GalNAc ligand. Each adds its own (condensed) composition and brings its related products.
* A formula target is taken for a drug substance or a synthesis intermediate: its related
  products are the common transformations (+O, -2H, +H2O, dealkylation, dehalogenation, ...) its
  formula allows, and the loss of each protecting or activating group ``groups`` names (Boc,
  tBu, TBS, Bpin, ...: :data:`lcmsdeconv.chem.small_molecule_library.GROUPS`), named after the
  target ("目标分子 +O"); ``transformations`` "none" lists none.
* ``extra_formula`` adds a composition (negative counts allowed) to any composition kind: a
  conjugate the library does not know, a protecting group or a modification the sequence notation
  does not carry.
* Compositions above :data:`MAX_ATOMS` atoms, :data:`MAX_MASS` Da or an isotope pattern span
  of :data:`MAX_PATTERN_SPAN` are refused, so that no input can stall the computation.

All user-facing messages are Chinese (``errors_zh``, ``warnings_zh``, ``description_zh``,
``label_zh``); the related products also carry the English names the software's own species
annotations use (``label_en``, :mod:`lcmsdeconv.chem.modifications`).
"""

from __future__ import annotations

import math
import re
import unicodedata
from collections.abc import Iterable, Mapping

from ..synth.compounds import AA_FORMULA
from . import (
    glycan_library,
    oligo_library,
    oligo_tokens,
    peptide_library,
    small_molecule_library,
    smiles,
)
from .elements import ISOTOPES, lightest_mass
from .formula import Formula
from .isotopes import isotope_pattern

KINDS = ("formula", "oligo_sequence", "oligo_composition", "peptide_sequence",
         "peptide_composition", "protein", "mass")

#: phosphodiester residues: the 2'-deoxynucleoside 5'-monophosphate less water
DNA_RESIDUES = {"A": "C10H12N5O5P", "C": "C9H12N3O6P", "G": "C10H12N5O6P", "T": "C10H13N2O7P"}
#: phosphodiester residues: the ribonucleoside 5'-monophosphate less water
RNA_RESIDUES = {"A": "C10H12N5O6P", "C": "C9H12N3O7P", "G": "C10H12N5O7P", "U": "C9H11N2O8P"}

#: residues beyond the 20 of AA_FORMULA: selenocysteine (U) and pyrrolysine (O)
_AA_EXTRA = {"U": "C3H5NOSe", "O": "C12H19N3O2"}
PEPTIDE_RESIDUES = {**AA_FORMULA, **_AA_EXTRA}
#: one-letter codes a peptide sequence may hold: the 20 of AA_FORMULA and U (selenocysteine,
#: upper case only). Pyrrolysine is accepted as the three-letter code Pyl only: a one-letter O
#: is too easily the O of an end group typed without its dash ("...PFOH").
ONE_LETTER_CODES = tuple(AA_FORMULA) + ("U",)

#: the note every computed value carries
COMPUTED_NOTE_ZH = "计算值，仅供比对"

#: isotope peaks kept in a pattern: those above this fraction of the most abundant one
PATTERN_THRESHOLD = 1e-3

#: default match tolerances: monoisotopic masses within 20 ppm; average masses within
#: max(0.5 Da, 50 ppm)
DEFAULT_TOL_MONO_PPM = 20.0
DEFAULT_TOL_AVERAGE_DA = 0.5
DEFAULT_TOL_AVERAGE_PPM = 50.0

#: longest sequence accepted (characters)
MAX_SEQUENCE = 100000
#: largest composition computed: the isotope pattern's cost grows with the atom count, and the
#: browser computes it in the worker that holds the processed results
MAX_ATOMS = 2_000_000
MAX_MASS = 1e7
#: widest isotope pattern computed (nominal mass units from the all-lightest isotopologue):
#: the pattern is built on an index grid that starts there, so its cost grows with this span
#: (Fe, Zn, Se, Gd or Pt by the ten thousand), not only with the atom count
MAX_PATTERN_SPAN = 20000
#: largest count accepted in a spec (residue counts, linkages, disulfides)
MAX_COUNT = 1_000_000
#: longest number accepted in a formula (digits)
_MAX_DIGITS = 9

#: the 13C - 12C mass difference: one isotope step (Da)
ISOTOPE_STEP = 1.0033548
#: isotope steps by which a species' monoisotopic mass may be misassigned (the range peptide
#: search engines allow as "isotope error"); see :func:`match`
ISOTOPE_OFFSETS = (1, -1, 2, -2)

#: every element symbol: tells an element the software's table lacks from a typing error
_ELEMENT_SYMBOLS = frozenset("""
H He Li Be B C N O F Ne Na Mg Al Si P S Cl Ar K Ca Sc Ti V Cr Mn Fe Co Ni Cu Zn Ga Ge As Se Br
Kr Rb Sr Y Zr Nb Mo Tc Ru Rh Pd Ag Cd In Sn Sb Te I Xe Cs Ba La Ce Pr Nd Pm Sm Eu Gd Tb Dy Ho Er
Tm Yb Lu Hf Ta W Re Os Ir Pt Au Hg Tl Pb Bi Po At Rn Fr Ra Ac Th Pa U Np Pu Am Cm Bk Cf Es Fm Md
No Lr Rf Db Sg Bh Hs Mt Ds Rg Cn Nh Fl Mc Lv Ts Og""".split())

_H2O = Formula("H2O")
_HPO3 = Formula("HPO3")
_NH3 = Formula("H3N")
_ACETYL = Formula("C2H2O")
_H2 = Formula("H2")
_S_FOR_O = Formula("S") - Formula("O")
_DEAMIDATION = Formula("O") - Formula("NH")
_OXIDATION = Formula("O")

_BACKBONE_ZH = {"dna": "DNA", "rna": "RNA"}
_FIVE_ZH = {"OH": "5'-OH", "phosphate": "5'-磷酸"}
_THREE_ZH = {"OH": "3'-OH", "phosphate": "3'-磷酸"}
_N_TERM_ZH = {"H": "N 端游离氨基（H-）", "acetyl": "N 端乙酰化（Ac-）"}
_C_TERM_ZH = {"OH": "C 端游离羧基（-OH）", "amide": "C 端酰胺（-NH2）"}
_KIND_ZH = {"formula": "分子式", "protein": "蛋白（多条链）",
            "oligo_sequence": "核酸序列", "oligo_composition": "核酸碱基组成",
            "peptide_sequence": "多肽序列", "peptide_composition": "多肽氨基酸组成",
            "mass": "预期质量"}
_QUOTES = "'’′‘`"


class TargetError(ValueError):
    """A spec the target cannot be computed from; ``messages_zh`` says why."""

    def __init__(self, messages_zh: list[str] | str):
        msgs = [messages_zh] if isinstance(messages_zh, str) else list(messages_zh)
        super().__init__("; ".join(msgs))
        self.messages_zh = msgs


# ---------------------------------------------------------------------------------- parsing
def _text(value) -> str:
    """A spec text normalized: NFKC (full-width letters and digits as typed with a Chinese input
    method become ASCII), stripped."""
    if value is None:
        return ""
    return unicodedata.normalize("NFKC", str(value)).strip()


def _shown(value, limit: int = 24) -> str:
    """A spec value as echoed in a message: normalized, cut to ``limit`` characters."""
    t = _text(value)
    return t if len(t) <= limit else t[:limit] + "…"


def _count(value, what_zh: str, errors: list[str], allow_none: bool = True) -> int | None:
    """A non-negative integer count from a spec value (int, integral float or digits)."""
    if value is None or (isinstance(value, str) and not value.strip()):
        if allow_none:
            return None
        errors.append(f"请填写{what_zh}。")
        return None
    if isinstance(value, bool):
        errors.append(f"{what_zh}必须是不小于 0 的整数（收到 {value!r}）。")
        return None
    try:
        if isinstance(value, str):
            v = float(_text(value))
        else:
            v = float(value)
    except (TypeError, ValueError, OverflowError):
        errors.append(f"{what_zh}必须是不小于 0 的整数（收到 {_shown(value)!r}）。")
        return None
    if not math.isfinite(v) or v < 0 or abs(v - round(v)) > 1e-9:
        errors.append(f"{what_zh}必须是不小于 0 的整数（收到 {_shown(value)}）。")
        return None
    if v > MAX_COUNT:
        errors.append(f"{what_zh}过大（收到 {v:.6g}，最多 {MAX_COUNT}）。")
        return None
    return int(round(v))


def _supported_elements_zh() -> str:
    return "、".join(sorted(ISOTOPES))


def _unknown_element_zh(sym: str, where_zh: str = "") -> str:
    """Why an element symbol cannot be used: a real element the software's element table lacks,
    or no element at all; with a hint where the two letters are two elements in the wrong
    case ('Cs' for 'CS')."""
    where = f"（{where_zh}）" if where_zh else ""
    if sym in _ELEMENT_SYMBOLS:
        msg = f"本软件的元素表不含元素 {sym}{where}"
    else:
        msg = f"分子式中有未知的元素符号 '{sym}'{where}"
    if len(sym) == 2 and sym[0] in ISOTOPES and sym[1].upper() in ISOTOPES:
        msg += (f"；元素符号区分大小写，若是指 {sym[0]} 和 {sym[1].upper()} 两个元素，"
                f"请写成 '{sym[0]}{sym[1].upper()}'")
    return msg + f"。支持的元素：{_supported_elements_zh()}。"


def _formula_number(text: str, pos: int, signed: bool = False) -> tuple[int | None, int]:
    """The number at ``pos`` of a formula text (None if there is none) and the position after
    it; a number longer than :data:`_MAX_DIGITS` digits is an error."""
    m = re.match(r"-?\d+" if signed else r"\d+", text[pos:])
    if not m:
        return None, pos
    digits = m.group(0).lstrip("-")
    if len(digits) > _MAX_DIGITS:
        raise TargetError(f"分子式中的数字过大（第 {pos + 1} 个字符起的 {digits[:12]}"
                          f"{'…' if len(digits) > 12 else ''}，最多 {_MAX_DIGITS} 位）。")
    return int(m.group(0)), pos + len(m.group(0))


def _element_counts(text: str, pos: int, depth: int) -> tuple[dict[str, int], int]:
    """The element groups from ``pos`` (elements with counts, parenthesized groups), up to the
    first character that is neither; returns the counts and the position reached."""
    counts: dict[str, int] = {}
    n = len(text)
    while pos < n:
        c = text[pos]
        if c.isupper():
            sym = c
            if pos + 1 < n and text[pos + 1].islower():
                sym = text[pos:pos + 2]
            if sym not in ISOTOPES:
                raise TargetError(_unknown_element_zh(sym, f"第 {pos + 1} 个字符"))
            pos += len(sym)
            num, pos = _formula_number(text, pos, signed=True)
            counts[sym] = counts.get(sym, 0) + (1 if num is None else num)
        elif c in "([{":
            close = {"(": ")", "[": "]", "{": "}"}[c]
            if re.match(r"\d+[A-Z]", text[pos + 1:]):
                raise TargetError(f"不支持同位素标记写法（第 {pos + 1} 个字符起的 "
                                  f"'{text[pos:pos + 6]}…'）：请写普通分子式，标记引起的质量差"
                                  "可用预期质量（mass）输入。")
            if depth > 20:
                raise TargetError("分子式的括号嵌套过深。")
            inner, end = _element_counts(text, pos + 1, depth + 1)
            if end >= n or text[end] != close:
                raise TargetError(f"分子式的括号不配对（第 {pos + 1} 个字符的 '{c}'）。")
            mult, pos = _formula_number(text, end + 1)
            mult = 1 if mult is None else mult
            for el, k in inner.items():
                counts[el] = counts.get(el, 0) + k * mult
        elif c.islower():
            raise TargetError(
                f"无法识别分子式中的 '{c}'（第 {pos + 1} 个字符）：元素符号首字母须大写"
                "（例如 C、H、O、Na、Cl）。")
        else:
            break
    return counts, pos


def parse_formula(text: str | Mapping[str, float], allow_negative: bool = False) -> Formula:
    """A formula from text: element symbols with counts (``C6H12O6``), parentheses
    (``(CH2)3``), and terms joined by ``+`` or ``-`` (``C2H4O-H2O``; a leading ``-`` subtracts,
    a leading integer multiplies: ``2H2O``); ``H-2`` is a count of -2. Raises
    :class:`TargetError` (Chinese) on anything else. A mapping is taken as element counts.
    No element count may exceed :data:`MAX_ATOMS` in size."""
    if isinstance(text, Mapping):
        if any(isinstance(v, bool) for v in text.values()):
            raise TargetError("原子数必须是整数（收到 true/false）。")
        try:
            counts = {str(k): float(v) for k, v in text.items()}
        except (TypeError, ValueError, OverflowError) as e:
            raise TargetError("组成的原子数必须是数字。") from e
        bad = [k for k in counts if k not in ISOTOPES]
        if bad:
            real = [k for k in bad if k in _ELEMENT_SYMBOLS]
            other = [k for k in bad if k not in _ELEMENT_SYMBOLS]
            parts = []
            if real:
                parts.append(f"本软件的元素表不含元素 {'、'.join(real)}")
            if other:
                parts.append(f"未知的元素符号：{'、'.join(repr(k) for k in other)}")
            raise TargetError("；".join(parts) + f"。支持的元素：{_supported_elements_zh()}。")
        if not all(math.isfinite(v) for v in counts.values()):
            raise TargetError("原子数必须是有限的整数（收到 NaN 或无穷大）。")
        if any(abs(v - round(v)) > 1e-9 for v in counts.values()):
            raise TargetError("原子数必须是整数。")
        f = Formula({k: float(round(v)) for k, v in counts.items()})
    else:
        s = re.sub(r"\s+", "", _text(text)).replace("·", "+").replace("•", "+")
        s = s.replace("−", "-").replace("–", "-").replace("＋", "+")
        if not s:
            raise TargetError("分子式为空。")
        total: dict[str, int] = {}
        pos = 0
        sign = 1
        if s[0] in "+-":
            sign = -1 if s[0] == "-" else 1
            pos = 1
        while True:
            mult, pos = _formula_number(s, pos)
            mult = 1 if mult is None else mult
            counts, end = _element_counts(s, pos, 0)
            if not counts:
                where = f"第 {pos + 1} 个字符的 '{s[pos]}'" if pos < len(s) else "末尾"
                raise TargetError(f"无法识别分子式 '{s}'（{where}）。")
            for el, k in counts.items():
                total[el] = total.get(el, 0) + sign * mult * k
            pos = end
            if pos >= len(s):
                break
            c = s[pos]
            if c in "+-" and pos + 1 < len(s):
                sign = -1 if c == "-" else 1
                pos += 1
                continue
            raise TargetError(f"无法识别分子式 '{s}'（第 {pos + 1} 个字符的 '{c}'）。")
        f = Formula({k: float(v) for k, v in total.items()})
    big = [el for el, v in f.items() if abs(v) > MAX_ATOMS]
    if big:
        raise TargetError(f"分子式中元素 {'、'.join(big)} 的原子数过大（最多 {MAX_ATOMS}）：请检查输入的数字。")
    if not allow_negative:
        neg = [el for el, v in f.items() if v < 0]
        if neg:
            raise TargetError(f"分子式中元素 {'、'.join(neg)} 的原子数为负。")
    return f


def _ends(value, allowed: dict[str, tuple[str, ...]], what_zh: str, errors: list[str],
          default: str) -> str:
    """An end-group choice (case-insensitive, with a few synonyms)."""
    t = _text(value).lower()
    if not t:
        return default
    for key, names in allowed.items():
        if t in names:
            return key
    choices = "、".join(allowed)
    errors.append(f"{what_zh}只能是 {choices}（收到 {_shown(value)!r}）。")
    return default


_OLIGO_END = {"OH": ("oh", "hydroxyl", "羟基", "none", "无"),
              "phosphate": ("phosphate", "p", "po4", "phos", "磷酸", "磷酸基")}
_N_TERM = {"H": ("h", "nh2", "free", "游离", "none", "无"),
           "acetyl": ("acetyl", "ac", "乙酰", "乙酰基", "乙酰化")}
_C_TERM = {"OH": ("oh", "acid", "free", "cooh", "游离", "游离酸", "羧基", "none", "无"),
           "amide": ("amide", "nh2", "conh2", "酰胺", "酰胺化")}


def _backbone(spec: Mapping, letters: str, errors: list[str], warnings: list[str],
              forced: str | None = None) -> str:
    """The oligonucleotide backbone: as given, else from T or U in ``letters``."""
    t = _text(spec.get("backbone")).lower()
    if t in ("dna", "d", "脱氧核糖核酸"):
        bb = "dna"
    elif t in ("rna", "r", "核糖核酸"):
        bb = "rna"
    elif t:
        errors.append(f"骨架（backbone）只能是 dna 或 rna（收到 {_shown(spec.get('backbone'))!r}）。")
        bb = ""
    else:
        bb = ""
    if forced:
        if bb and bb != forced:
            errors.append("序列用 'd' 写法标出了脱氧核苷酸，但骨架选的是 RNA。")
        return forced
    if bb:
        return bb
    up = letters.upper()
    if "U" in up and "T" not in up:
        return "rna"
    if "T" in up and "U" not in up:
        return "dna"
    if "T" in up and "U" in up:
        errors.append("序列中同时有 T 和 U：请选择骨架（DNA 或 RNA）。")
        return "dna"
    warnings.append("未指定骨架，序列中也没有 T 或 U：按 DNA 计算。")
    return "dna"


def _strip_end_marks(s: str) -> str:
    """A sequence less its 5'- and 3'- end marks ("5'-ACGT-3'")."""
    for q in _QUOTES:
        s = s.replace(q, "'")
    s = re.sub(r"^5'-?", "", s)
    s = re.sub(r"-?3'$", "", s)
    return s


def parse_oligo_sequence(text: str, errors: list[str]) -> tuple[list[str], list[bool], str | None]:
    """The residues (upper-case letters), the linkages (True = phosphorothioate) and the backbone
    the notation implies ("dna" for the 'd' notation, else None) of a sequence. Letters are
    case-insensitive; '*' between two letters is a phosphorothioate linkage; spaces, '-' and '_'
    are ignored; ``d(ACGT)`` and ``dAdCdGdT`` (also ``dA*dC``) mark deoxynucleotides, also in
    upper case (``D(ACGT)``, ``DA*DC``: D is no nucleotide letter, and a form may upper-case the
    text)."""
    s = _strip_end_marks(re.sub(r"\s+", "", _text(text)))
    s = s.replace("-", "").replace("_", "")
    forced = None
    m = re.fullmatch(r"[dD]\((.*)\)", s)
    if m:
        s, forced = m.group(1), "dna"
    elif re.fullmatch(r"(?:[dD][ACGTacgt]\*?)+", s):
        s, forced = re.sub(r"[dD]", "", s), "dna"
    if not s:
        errors.append("请输入核酸序列。")
        return [], [], forced
    if len(s) > MAX_SEQUENCE:
        errors.append(f"序列过长（{len(s)} 个字符，最多 {MAX_SEQUENCE}）。")
        return [], [], forced
    residues: list[str] = []
    links: list[bool] = []
    pending_star = False
    bad: list[str] = []
    for i, c in enumerate(s):
        if c == "*":
            if not residues:
                errors.append("序列不能以 '*' 开头：'*' 表示两个核苷酸之间的硫代（PS）连接。")
            elif pending_star:
                errors.append(f"序列第 {i + 1} 个字符处有连续的 '*'。")
            pending_star = True
            continue
        if c.isalpha():
            if residues:
                links.append(pending_star)
            pending_star = False
            residues.append(c.upper())
            continue
        bad.append(f"第 {i + 1} 个字符 '{c}'")
        pending_star = False
    if pending_star and residues:
        errors.append("序列不能以 '*' 结尾：'*' 表示两个核苷酸之间的硫代（PS）连接。")
    if bad:
        errors.append("序列中有无法识别的字符：" + "、".join(bad[:8])
                      + ("等" if len(bad) > 8 else "") + "。")
    return residues, links, forced


def _check_letters(residues: Iterable[str], allowed: Mapping[str, str], what_zh: str,
                   errors: list[str], hint_zh: str = "") -> None:
    bad: dict[str, list[int]] = {}
    for i, r in enumerate(residues):
        if r not in allowed:
            bad.setdefault(r, []).append(i + 1)
    if bad:
        parts = []
        for r, pos in list(bad.items())[:8]:
            where = "、".join(str(p) for p in pos[:5]) + ("…" if len(pos) > 5 else "")
            parts.append(f"'{r}'（第 {where} 位）")
        errors.append(f"{what_zh}中有不允许的字母：{'；'.join(parts)}。允许的字母："
                      f"{'、'.join(allowed)}。" + hint_zh)


def _composition(value, allowed: Mapping[str, str], what_zh: str, errors: list[str],
                 aliases: Mapping[str, str] | None = None) -> dict[str, int]:
    """Counts by letter from a mapping (or "A5C3G2" text); keys case-insensitive."""
    n_errors = len(errors)
    if isinstance(value, str):
        text = re.sub(r"[\s,;，；:：=]+", "", _text(value))
        pairs = re.findall(r"([A-Za-z]+)(\d+)", text)
        if not pairs or "".join(a + b for a, b in pairs) != text:
            errors.append(f"{what_zh}写法无法识别（收到 {_shown(value)!r}），例如 A5C3G4T8。")
            return {}
        value = {}
        for k, n in pairs:
            # a number too long for int() is kept as a float: _count reports it as too large
            value[k] = value.get(k, 0) + (int(n) if len(n) <= _MAX_DIGITS else float(n))
    if not isinstance(value, Mapping) or not value:
        errors.append(f"请输入{what_zh}（每种字母的个数）。")
        return {}
    out: dict[str, int] = {}
    for k, v in value.items():
        key = _text(k)
        aliases = aliases or {}
        key = aliases.get(key) or aliases.get(key.capitalize()) or key
        key = key.upper() if len(key) == 1 else key
        if key not in allowed:
            errors.append(f"{what_zh}中有不允许的字母 '{_shown(k)}'。允许的字母："
                          f"{'、'.join(allowed)}。")
            continue
        n = _count(v, f"{what_zh}中 {key} 的个数", errors)
        if n is not None:
            out[key] = out.get(key, 0) + n
    if len(errors) == n_errors and sum(out.values()) == 0:
        errors.append(f"{what_zh}的总数为 0。")
    return out


# ---------------------------------------------------------------------------------- builders
def oligo_formula(counts: Mapping[str, int], backbone: str = "dna", ps_count: int = 0,
                  five_prime: str = "OH", three_prime: str = "OH") -> Formula:
    """A linear oligonucleotide's composition from its residue counts: the residues less HPO3
    plus H2O (5'-OH, 3'-OH), HPO3 more for each terminal phosphate, S for O at each
    phosphorothioate linkage."""
    table = DNA_RESIDUES if backbone == "dna" else RNA_RESIDUES
    f = Formula()
    for b, n in counts.items():
        f = f + Formula(table[b]) * n
    f = f - _HPO3 + _H2O
    if five_prime == "phosphate":
        f = f + _HPO3
    if three_prime == "phosphate":
        f = f + _HPO3
    return f + _S_FOR_O * ps_count


def peptide_composition_formula(counts: Mapping[str, int], n_term: str = "H",
                                c_term: str = "OH", disulfides: int = 0) -> Formula:
    """A linear peptide's composition from its residue counts (as
    :func:`lcmsdeconv.synth.compounds.peptide_formula`, with an N-terminal acetyl and
    disulfides)."""
    f = _NH3 if c_term == "amide" else _H2O
    for r, n in counts.items():
        f = f + Formula(PEPTIDE_RESIDUES[r]) * n
    if n_term == "acetyl":
        f = f + _ACETYL
    return f - _H2 * disulfides


def _letter_counts(residues: Iterable[str]) -> dict[str, int]:
    out: dict[str, int] = {}
    for r in residues:
        out[r] = out.get(r, 0) + 1
    return out


def _residue_name(letter: str, backbone: str) -> str:
    return f"d{letter}" if backbone == "dna" else letter


def _comp_text(counts: Mapping[str, int], order: Iterable[str]) -> str:
    return " ".join(f"{k}{counts[k]}" for k in order if counts.get(k))


# ---------------------------------------------------------------------------------- compute
def _masses(f: Formula) -> dict:
    pat = isotope_pattern(f, PATTERN_THRESHOLD).truncated(PATTERN_THRESHOLD)
    rel = pat.normalized("max")
    return {
        "formula": f.hill(),
        "mono_mass": float(f.mono_mass),
        "average_mass": float(f.avg_mass),
        "most_abundant_mass": float(pat.most_abundant_mass),
        "pattern": {"mass": [float(x) for x in pat.masses],
                    "abundance": [float(x) for x in rel]},
    }


def _empty_result(spec: Mapping | None, errors: list[str], warnings: list[str]) -> dict:
    spec = spec if isinstance(spec, Mapping) else {}
    kind = _text(spec.get("kind"))
    return {"ok": False, "errors_zh": errors, "warnings_zh": warnings,
            "kind": kind if kind in KINDS else None, "name": _text(spec.get("name")) or None,
            "formula": None, "mono_mass": None, "average_mass": None,
            "most_abundant_mass": None, "pattern": {"mass": [], "abundance": []},
            "description_zh": "", "related": [], "details": {}, "note_zh": COMPUTED_NOTE_ZH}


def _extra(spec: Mapping, errors: list[str]) -> Formula | None:
    raw = spec.get("extra_formula")
    if raw is None or (isinstance(raw, str) and not _text(raw)):
        return None
    try:
        return parse_formula(raw, allow_negative=True)
    except TargetError as e:
        errors.extend(f"附加组成（extra_formula）：{m}" for m in e.messages_zh)
        return None


#: the conjugate and linker groups a target can name, by id
_CONJ_BY_ID = {c["id"]: c for c in peptide_library.CONJUGATE_GROUPS}
#: the compound classes of a target kind, to tell a peptide drug's groups from an oligo's
_KIND_CLASSES = {"peptide_sequence": ("peptide",), "peptide_composition": ("peptide",),
                 "protein": ("peptide",),
                 "oligo_sequence": ("dna", "rna", "ps_dna", "ps_rna"),
                 "oligo_composition": ("dna", "rna", "ps_dna", "ps_rna")}


def _conjugate_ids(kind: str) -> list[str]:
    """The ids of the conjugate groups a target of this kind may name."""
    classes = _KIND_CLASSES.get(kind, ())
    return [c["id"] for c in peptide_library.CONJUGATE_GROUPS
            if any(x in classes for x in c["classes"])]


def _conjugates(spec: Mapping, kind: str, errors: list[str]) -> tuple[Formula, list[dict]]:
    """The conjugate and linker groups the spec names (``conjugates``: library ids, or
    ``{id, count}``): what they add to the composition, and what ``details`` records of them."""
    raw = spec.get("conjugates")
    if _blank(raw):
        return Formula(), []
    if isinstance(raw, (str, Mapping)):
        raw = [raw]
    if not isinstance(raw, list):
        errors.append("缀合物（conjugates）应为一个列表，每项是库中缀合物的 id，或 {id, count}。")
        return Formula(), []
    allowed = _conjugate_ids(kind)
    if not allowed:
        errors.append(f"{_KIND_ZH.get(kind, kind)}不能指定缀合物（conjugates）："
                      "只有多肽和核酸类型可以。")
        return Formula(), []
    total, out = Formula(), []
    for item in raw:
        if _blank(item):
            continue
        cid = _text(item.get("id") if isinstance(item, Mapping) else item)
        entry = _CONJ_BY_ID.get(cid)
        if entry is None or cid not in allowed:
            errors.append(f"缀合物 '{_shown(cid)}' 不在库中（该类型可用："
                          f"{'、'.join(allowed)}）。")
            continue
        n = 1
        if isinstance(item, Mapping) and not _blank(item.get("count")):
            n = _count(item.get("count"), f"缀合物 {cid} 的个数（count）", errors) or 0
            if n < 1:
                errors.append(f"缀合物 {cid} 的个数需要至少为 1。")
                continue
        f = parse_formula(entry["delta"], allow_negative=True)
        total = total + f * n
        out.append({"id": cid, "name_zh": entry["name_zh"], "name_en": entry["name_en"],
                    "count": n, "formula": _signed_formula(f),
                    "mono": float(f.mono_mass), "average": float(f.avg_mass)})
    return total, out


def _conjugate_related(base: Formula, det: Mapping) -> list[dict]:
    """The products of a target's conjugate groups: the molecule without the whole group (the
    main related substance of a conjugated drug), one repeat unit short where it carries
    several, and the group's own typical impurities."""
    out: list[dict] = []
    for c in det.get("conjugates") or ():
        entry = _CONJ_BY_ID.get(c.get("id"))
        if entry is None:
            continue
        f = parse_formula(entry["delta"], allow_negative=True)
        n = int(c.get("count") or 1)
        name, en = entry["name_zh"], entry["name_en"]
        several = f"（{n} 个）" if n > 1 else ""
        it = _related_item(f"conjugate_missing_{c['id']}", f"未偶联：缺整个{name}{several}",
                           f"not conjugated ({en})", base, base - f * n)
        it["basis_zh"] = "偶联不完全，或连接键断裂；缀合物药物的主要相关物质"
        out.append(it)
        if n > 1:
            it = _related_item(f"conjugate_short_{c['id']}", f"少 1 个{name}单元",
                               f"one {en} unit short", base, base - f)
            it["basis_zh"] = "多个重复单元的连接臂少接一个单元"
            out.append(it)
        for imp in entry.get("items") or ():
            d = parse_formula(imp["delta"], allow_negative=True)
            it = _related_item(f"conjugate_imp_{c['id']}_{imp['id']}",
                               f"{name}：{imp['label_zh']}", f"{en}: {imp['label_en']}",
                               base, base + d)
            it["basis_zh"] = imp.get("basis_zh")
            out.append(it)
    return out


def _apply_extra(f: Formula, extra: Formula | None, errors: list[str]) -> Formula:
    if extra is None:
        return f
    out = f + extra
    neg = [el for el, v in out.items() if v < 0]
    if neg:
        errors.append(f"加上附加组成后元素 {'、'.join(neg)} 的原子数为负：请检查附加组成。")
    if not len(out):
        errors.append("加上附加组成后分子式为空。")
    return out


def _oligo_legacy(spec: Mapping, errors: list[str],
                  warnings: list[str]) -> tuple[Formula, dict, str]:
    """An oligonucleotide's composition, its details and its description: the letter notation
    with the builtin end groups (OH, phosphate). A spec that holds only these (see
    :func:`_is_legacy_spec`) is computed here alone, so that its result never changes."""
    kind = spec["kind"]
    five = _ends(spec.get("five_prime"), _OLIGO_END, "5' 端（five_prime）", errors, "OH")
    three = _ends(spec.get("three_prime"), _OLIGO_END, "3' 端（three_prime）", errors, "OH")
    ps_given = _count(spec.get("ps_count"), "硫代连接数（ps_count）", errors)
    residues: list[str] = []
    links: list[bool] = []
    if kind == "oligo_sequence":
        residues, links, forced = parse_oligo_sequence(spec.get("sequence") or "", errors)
        backbone = _backbone(spec, "".join(residues), errors, warnings, forced)
        table = DNA_RESIDUES if backbone == "dna" else RNA_RESIDUES
        hint = ""
        if backbone == "dna" and "U" in residues:
            hint = "DNA 序列中不应有 U（RNA 请选 RNA 骨架）。"
        elif backbone == "rna" and "T" in residues:
            hint = "RNA 序列中不应有 T（DNA 请选 DNA 骨架）。"
        elif any(r == "S" for r in residues):
            hint = "硫代（PS）连接请用 '*' 表示，例如 A*C*G。"
        _check_letters(residues, table, f"{_BACKBONE_ZH[backbone]} 序列", errors, hint)
        counts = _letter_counts(residues)
        n = len(residues)
        stars = sum(links)
        if stars:
            if ps_given == 0:  # the form's default: the sequence's stars count
                warnings.append(f"序列中有 {stars} 个 '*'：按序列计硫代连接数（未采用填写的 0）。")
            elif ps_given is not None and ps_given != stars:
                errors.append(f"硫代连接数（ps_count = {ps_given}）与序列中 '*' 的个数（{stars}）"
                              "不一致：只填其中一个，或使两者一致。")
            ps = stars
        else:
            ps = ps_given or 0
    else:
        comp = spec.get("composition")
        letters = "".join(_text(k) for k in comp) if isinstance(comp, Mapping) else _text(comp)
        backbone = _backbone(spec, re.sub(r"[^A-Za-z]", "", letters).replace("d", ""), errors,
                             warnings)
        table = DNA_RESIDUES if backbone == "dna" else RNA_RESIDUES
        aliases = {f"d{b}": b for b in "ACGT"} if backbone == "dna" else {}
        counts = _composition(comp, table, f"{_BACKBONE_ZH[backbone]} 碱基组成", errors, aliases)
        n = sum(counts.values())
        ps = ps_given or 0
    if n and ps > n - 1:
        errors.append(f"硫代连接数（{ps}）大于连接数（{n} 个核苷酸只有 {max(n - 1, 0)} 个连接）。")
    if errors:
        return Formula(), {}, ""
    f = oligo_formula(counts, backbone, ps, five, three)
    order = list(table)
    details = {"backbone": backbone, "n_residues": n, "n_linkages": max(n - 1, 0),
               "ps_count": ps, "five_prime": five, "three_prime": three,
               "composition": {k: counts[k] for k in order if counts.get(k)}}
    if kind == "oligo_sequence":
        seq = residues[0] + "".join(("*" if ln else "") + r for ln, r in zip(links, residues[1:]))
        details["sequence"] = seq
        details["ps_positions_known"] = bool(sum(links)) or ps in (0, n - 1)
        details["linkages"] = ["PS" if ln else "PO" for ln in links]
    src = "序列给定" if kind == "oligo_sequence" else f"碱基组成 {_comp_text(counts, order)}"
    desc = (f"{_BACKBONE_ZH[backbone]} 寡核苷酸，{n} nt（{src}），硫代（PS）连接 {ps}/{max(n - 1, 0)}，"
            f"{_FIVE_ZH[five]}，{_THREE_ZH[three]}")
    if kind == "oligo_sequence" and stars == 0 and 0 < ps < n - 1:
        warnings.append("序列中未用 '*' 标出硫代位置：质量按硫代连接数计算，"
                        "但无法确定 5'/3' 端缺一个核苷酸的产物含几个硫代，这两项未列出。")
    return f, details, desc


# ------------------------------------------------------------- oligo: tokens and end groups
#: the oligonucleotide options after the letter notation; a spec that leaves them at their
#: defaults and names only the builtin end groups is computed by :func:`_oligo_legacy` alone
_OLIGO_OPTION_KEYS = ("notation", "notation_styles", "linkage_convention", "end_groups")
#: most end-group definitions (``end_groups``) in a spec
MAX_END_GROUP_DEFS = 20
#: most tokens of a failed sequence returned for the page's preview
MAX_PREVIEW_TOKENS = 1000
#: largest net change (Da, either sign) of an end group defined by its mass alone
MAX_END_GROUP_MASS = 100000.0
_END_NAME = re.compile(r"[A-Za-z][A-Za-z0-9_+.()\-]{0,39}")
_END_FIELD_ZH = {"5'": "5' 端（five_prime）", "3'": "3' 端（three_prime）"}
_END_KEY = {"5'": "five_prime", "3'": "three_prime"}
_DEF_FIELD_ZH = {"smiles": " SMILES ", "r_formula": " R 分子式", "net_formula": "净增组成",
                 "name": "库中名称", "mass": "质量"}
_MASS_KIND_ZH = {"average": "平均", "mono": "单同位素"}
_LIB_ORDER = {r["id"]: i for i, r in enumerate(oligo_library.RESIDUES + oligo_library.SPACERS)}
_LIB_RESIDUE = {r["id"]: r for r in oligo_library.RESIDUES + oligo_library.SPACERS}
_LIB_END = {e["id"]: e for e in oligo_library.END_GROUPS}
#: reference-mass tolerance by mass kind: (Da, ppm), the larger applies
REFERENCE_TOL = {"average": (0.5, 50.0), "mono": (0.05, 10.0)}


def _blank(v) -> bool:
    """Whether a spec value is absent: None, blank text or an empty list or mapping."""
    if v is None:
        return True
    if isinstance(v, str):
        return not _text(v)
    if isinstance(v, (Mapping, list, tuple)):
        return len(v) == 0
    return False


def _builtin_end(value) -> str | None:
    """"OH" or "phosphate" for one of the builtin end-group names (blank is OH), else None."""
    t = _text(value).lower()
    if not t:
        return "OH"
    for key, names in _OLIGO_END.items():
        if t in names:
            return key
    return None


def _is_legacy_spec(spec: Mapping) -> bool:
    """Whether a spec uses only the letter-notation features: its options at their defaults and
    builtin end groups (it is then computed exactly as before the token notation existed)."""
    if _text(spec.get("notation")).lower() not in ("", "auto"):
        return False
    if _text(spec.get("linkage_convention")).lower() not in ("", "star_ps"):
        return False
    if not (_blank(spec.get("notation_styles")) and _blank(spec.get("end_groups"))):
        return False
    return (_builtin_end(spec.get("five_prime")) is not None
            and _builtin_end(spec.get("three_prime")) is not None)


def _oligo(spec: Mapping, errors: list[str], warnings: list[str]) -> tuple[Formula, dict, str]:
    """An oligonucleotide's composition (less any end group given by its mass alone), its
    details and its description.

    A spec with only the letter-notation features is read by :func:`_oligo_legacy`; when that
    fails, or the spec uses the token notation's options, :func:`_oligo_ext` reads it (which
    tries the letter reader first, then the token reader)."""
    if _is_legacy_spec(spec):
        e: list[str] = []
        w: list[str] = []
        out = _oligo_legacy(spec, e, w)
        if not e:
            warnings.extend(w)
            return out
    return _oligo_ext(spec, errors, warnings)


def _options(spec: Mapping, errors: list[str]) -> tuple[str, str]:
    """The notation ("auto", "letters", "tokens") and the linkage convention ("star_ps",
    "star_po") of an oligonucleotide spec."""
    nt = _text(spec.get("notation")).lower() or "auto"
    if nt not in ("auto", "letters", "tokens"):
        errors.append("序列写法（notation）只能是 auto、letters 或 tokens"
                      f"（收到 {_shown(spec.get('notation'))!r}）。")
        nt = "auto"
    if not _blank(spec.get("notation_styles")):
        errors.append("notation_styles 暂不支持。")
    conv = _text(spec.get("linkage_convention")).lower() or "star_ps"
    if conv not in ("star_ps", "star_po"):
        errors.append("连接约定（linkage_convention）只能是 star_ps 或 star_po"
                      f"（收到 {_shown(spec.get('linkage_convention'))!r}）。")
        conv = "star_ps"
    return nt, conv


def _mass_kind(value, default: str | None = "average") -> str | None:
    t = _text(value).lower()
    if not t:
        return default
    if t in ("mono", "monoisotopic", "单同位素"):
        return "mono"
    if t in ("average", "avg", "平均"):
        return "average"
    return None


_MINUS = str.maketrans({c: "-" for c in "‐‑‒–—―−"})


def _mass_number(raw) -> float | None:
    """A mass given as a number or as text: ``1631.73``, ``1,631.73``, ``1631,73``,
    ``1631.73 Da``, ``−1631.7`` (any dash as the sign); None when it does not read as one."""
    if isinstance(raw, bool):
        return None
    if isinstance(raw, (int, float)):
        return float(raw)
    if not isinstance(raw, str):
        return None
    t = unicodedata.normalize("NFKC", raw).translate(_MINUS).strip()
    t = re.sub(r"\s*(?:Da|g/mol)\.?$", "", t).replace(" ", "")
    if re.fullmatch(r"[+-]?\d{1,3}(?:,\d{3})+(?:\.\d+)?", t):
        t = t.replace(",", "")
    elif re.fullmatch(r"[+-]?\d+,\d+", t):
        t = t.replace(",", ".")
    if not re.fullmatch(r"[+-]?(?:\d+\.?\d*|\.\d+)(?:[eE][+-]?\d+)?", t):
        return None
    try:
        return float(t)
    except (ValueError, OverflowError):
        return None


def _formula_info(net: Formula) -> dict:
    return {"net_formula": _signed_formula(net) or "0", "net_mono": float(net.mono_mass),
            "net_average": float(net.avg_mass)}


def _end_group_defs(raw, errors: list[str], warnings: list[str]) -> dict[str, dict]:
    """The spec's end-group definitions, each evaluated: name -> ``{info, errors, warnings,
    net, mass, mass_kind, library, token}``. ``info`` is what ``details.end_group_defs``
    shows; ``net`` the change to the molecule (None for a mass alone); ``token`` whether the
    sequence reader may read the name. Errors that concern the whole mapping go to ``errors``;
    a definition's own errors count only where it is used."""
    if _blank(raw):
        return {}
    if not isinstance(raw, Mapping):
        errors.append("端基定义（end_groups）格式不正确：应为“名称 → 定义”的对象。")
        return {}
    if len(raw) > MAX_END_GROUP_DEFS:
        errors.append(f"端基定义最多 {MAX_END_GROUP_DEFS} 条（收到 {len(raw)} 条）。")
        return {}
    out: dict[str, dict] = {}
    seen: set[str] = set()
    for key, d in raw.items():
        name = _text(key)
        e: list[str] = []
        w: list[str] = []
        ent = {"errors": e, "warnings": w, "net": None, "mass": None, "mass_kind": None,
               "library": None, "token": False,
               "info": {"type": None, "definition": None, "r_formula": None, "charge": None,
                        "net_formula": None, "net_mono": None, "net_average": None,
                        "attach_atom": None, "mass_only": False, "mass_kind": None}}
        shown = _shown(name, 40)
        if not _END_NAME.fullmatch(name):
            e.append(f"端基名称 '{shown}' 无效：须为 1–40 个字符，以字母开头，只含字母、数字和 "
                     "_ + . ( ) -。")
        elif name.lower() in seen:
            e.append(f"端基名称 '{shown}' 重复（名称不区分大小写）。")
        elif _builtin_end(name) is not None:
            e.append(f"端基名称 '{shown}' 与内置端基（OH、磷酸）的名称相同：请换一个名称。")
        elif oligo_tokens.clashes_with_residue(name):
            e.append(f"端基名称 '{shown}' 与库中的核苷酸记号相同，或本身可读作序列：请换一个名称。")
        else:
            ent["token"] = True
            if oligo_tokens.lookup_end_name(name) is not None:
                warnings.append(f"自定义端基 '{shown}' 覆盖了库中的同名端基。")
        seen.add(name.lower())
        out[name] = ent
        if not isinstance(d, Mapping):
            e.append(f"端基 '{shown}' 的定义格式不正确：应为包含 smiles、r_formula、net_formula、"
                     "name 或 mass 之一的对象。")
            continue
        fields = ("smiles", "r_formula", "net_formula", "name", "mass")
        given = [f for f in fields if not _blank(d.get(f))]
        present = [f for f in fields if f in d]
        if not given and len(present) == 1:
            e.append(f"端基 '{shown}' 的{_DEF_FIELD_ZH[present[0]]}为空：请填写"
                     + ("（Da）。" if present[0] == "mass" else "。"))
            continue
        if len(given) != 1:
            e.append(f"端基 '{shown}' 须用以下一种方式定义（只填一项）：SMILES、R 的分子式、净增组成、"
                     "库中名称或质量。")
            continue
        field = given[0]
        value = d.get(field)
        info = ent["info"]
        info["type"] = field
        number = isinstance(value, (int, float)) and not isinstance(value, bool)
        info["definition"] = (value if number and math.isfinite(value) else
                              repr(value) if number else _text(value))
        if field != "mass" and not isinstance(value, str) and not (
                field in ("r_formula", "net_formula") and isinstance(value, Mapping)):
            e.append(f"端基 '{shown}' 的{_DEF_FIELD_ZH[field]}须是文字（收到 {_shown(value)!r}）。")
            continue
        _evaluate_end_def(name, shown, field, value, d, ent)
        if ent["net"] is not None:
            info.update(_formula_info(ent["net"]))
    return out


def _evaluate_end_def(name: str, shown: str, field: str, value, d: Mapping, ent: dict) -> None:
    e, w, info = ent["errors"], ent["warnings"], ent["info"]
    if field == "smiles":
        try:
            g = smiles.end_group(value)
        except smiles.SmilesError as x:
            e.append(f"端基 '{shown}'：{x.msg_zh}")
            return
        info.update(r_formula=g["r_formula"], charge=g["charge"], attach_atom=g["attach_atom"])
        if g["unsupported"]:
            for sym in g["unsupported"]:
                e.append(f"端基 '{shown}'：{_unknown_element_zh(sym, 'SMILES')}")
            return
        ent["net"] = g["net"]
        if "attach_oxygen" in g["warnings"]:
            w.append(f"端基 '{shown}' 中与 * 相连的是氧原子：* 已代表寡核苷酸末端的氧，这样会多算一个 O"
                     "（形成 O–O 键）。例如 5'-磷酸应写成 *P(=O)(O)O。")
        if g["charge"]:
            q = g["charge"]
            w.append(f"端基 '{shown}' 带 {q:+d} 电荷：按{'失去' if q > 0 else '得到'} {abs(q)} 个质子后的"
                     f"中性形式计算（净增 {g['net_formula'] or '0'}）。SMILES 中不要写反离子。")
        if g["dropped_parts"]:
            w.append(f"端基 '{shown}' 的 SMILES 中有 {g['dropped_parts']} 个不含连接点 * 的部分"
                     "（如反离子），已忽略。")
    elif field in ("r_formula", "net_formula"):
        try:
            f = parse_formula(value, allow_negative=field == "net_formula")
        except TargetError as x:
            what = "R 分子式" if field == "r_formula" else "净增组成"
            e.extend(f"端基 '{shown}' 的{what}：{m}" for m in x.messages_zh)
            return
        if field == "r_formula":
            info.update(r_formula=f.hill(), charge=0)
            f = f - Formula("H")
        ent["net"] = f
    elif field == "name":
        ref = _library_end_ref(value)
        if ref is None:
            e.append(f"端基 '{shown}' 引用的库中名称 '{_shown(value)}' 不存在。")
            return
        if ref == ("builtin", "OH"):
            ent["net"] = Formula()
        elif ref == ("builtin", "phosphate"):
            ent["net"] = _HPO3
            ent["library"] = "phosphate"
            info.update(r_formula="H2O3P", charge=0, attach_atom="P")
        else:
            lib = _LIB_END[ref[1]]
            ent["net"] = parse_formula(lib["net_formula"], allow_negative=True)
            ent["library"] = ref[1]
            info.update(r_formula=lib["r_formula"], charge=0,
                        attach_atom=_library_attach_atom(ref[1]))
    else:  # mass
        raw = d.get("mass")
        m = _mass_number(raw)
        mk = _mass_kind(d.get("mass_kind"))
        if m is None:
            e.append(f"端基 '{shown}' 的质量无法读成数字（收到 {_shown(raw)!r}）：请写成如 1631.73 的数（Da）。")
        elif not math.isfinite(m) or abs(m) > MAX_END_GROUP_MASS:
            e.append(f"端基 '{shown}' 的质量须是 −100000 到 100000 之间的数（Da；收到 {_shown(raw)!r}）。")
        if mk is None:
            e.append(f"端基 '{shown}' 的质量类型只能是 mono 或 average"
                     f"（收到 {_shown(d.get('mass_kind'))!r}）。")
        if e:
            return
        if m == 0:
            w.append(f"端基 '{shown}' 的净增质量为 0。")
        ent["mass"], ent["mass_kind"] = m, mk
        info.update(mass_only=True, mass_kind=mk, net_formula=None,
                    net_mono=m if mk == "mono" else None,
                    net_average=m if mk == "average" else None)


def _library_end_ref(value) -> tuple[str, str] | None:
    """A builtin or library end-group name: ("builtin", "OH"|"phosphate") or ("library", id)."""
    b = _builtin_end(value)
    if b is not None:
        return ("builtin", b)
    hit = oligo_tokens.lookup_end_name(_text(value))
    if hit and hit[0] == "end":
        return ("builtin", "phosphate") if hit[1] == "phosphate" else ("library", hit[1])
    return None


_ATTACH_CACHE: dict[str, str | None] = {}


def _library_attach_atom(eid: str) -> str | None:
    if eid not in _ATTACH_CACHE:
        if not _LIB_END[eid].get("smiles"):  # given by formula only (see note_zh)
            _ATTACH_CACHE[eid] = None
            return None
        try:
            _ATTACH_CACHE[eid] = smiles.end_group(_LIB_END[eid]["smiles"])["attach_atom"]
        except smiles.SmilesError:  # pragma: no cover - the library's SMILES are tested
            _ATTACH_CACHE[eid] = None
    return _ATTACH_CACHE[eid]


def _end_field(value, end: str, defs: dict, errors: list[str]) -> tuple[str, str] | None:
    """The end group a 5'/3' field names: ("builtin", "OH"|"phosphate"), ("user", name) or
    ("library", id); None (with an error) for an unknown name."""
    b = _builtin_end(value)
    if b is not None:
        return ("builtin", b)
    low = _text(value).lower()
    for nm in defs:
        if nm.lower() == low:
            return ("user", nm)
    ref = _library_end_ref(value)
    if ref is None:
        errors.append(f"{_END_FIELD_ZH[end]}填写的 '{_shown(value)}' 不是库中的端基，也未在“端基定义”中定义。")
        return None
    written_for = oligo_tokens.vendor_end(_text(value))
    if written_for is not None and written_for != end:
        errors.append(f"{_END_FIELD_ZH[end]}填写的修饰代码 '{_shown(value)}' 是 {written_for} 端的代码。")
    elif ref[0] == "library" and end not in _LIB_END[ref[1]]["ends"]:
        errors.append(f"端基 '{_shown(_end_label(ref), 40)}' 只能用于 {_LIB_END[ref[1]]['ends'][0]} 端。")
    return ref


def _end_label(ref: tuple[str, str]) -> str:
    """How an end group is named in messages: its user name, or its first symbol."""
    if ref[0] != "library":
        return ref[1]
    syms = _LIB_END[ref[1]]["aliases"].get("symbol") or ()
    return syms[0] if syms else ref[1]


def _backbone_given(spec: Mapping, errors: list[str]) -> str | None:
    t = _text(spec.get("backbone")).lower()
    if t in ("dna", "d", "脱氧核糖核酸"):
        return "dna"
    if t in ("rna", "r", "核糖核酸"):
        return "rna"
    if t:
        errors.append(f"骨架（backbone）只能是 dna 或 rna（收到 {_shown(spec.get('backbone'))!r}）。")
    return None


def _token_chain(spec: Mapping, conv: str, names: list[str], errors: list[str],
                 warnings: list[str], rna_ends=()) -> dict:
    """A sequence read by the token reader, with its PS count: the reader's result with
    ``ps``, ``ps_known`` and the linkages as chemistry."""
    bb = _backbone_given(spec, errors)
    # the PS count is checked whatever the reading gives (its errors are listed together)
    ps_given = _count(spec.get("ps_count"), "硫代连接数（ps_count）", errors)
    seq = spec.get("sequence") or ""
    if conv == "star_po" and isinstance(seq, str) and re.fullmatch(r"[ACGTUacgtu*\s_-]+", seq):
        seq = seq.upper()  # one-letter text ignores case, whatever '*' means
    r = oligo_tokens.read(seq, backbone=bb, user_names=names, convention=conv, rna_ends=rna_ends)
    errors.extend(r["errors"])
    warnings.extend(r["warnings"])
    if not r["ok"] or errors:
        return r
    groups = {_LIB_RESIDUE[u["id"]]["group"] for u in r["units"]} - {"spacer"}
    if bb == "rna" and groups == {"dna"}:  # as the letter reader: an all-DNA chain on RNA
        errors.append("序列用 'd' 写法标出了脱氧核苷酸，但骨架选的是 RNA。")
        return r
    n = len(r["units"])
    stars = sum(r["stars"])
    links = list(r["linkages"])
    if conv == "star_po":
        ps = links.count("PS")
        if ps_given is not None and ps_given != ps:
            errors.append(f"连接约定为 '*' = PO 时，硫代连接数由序列确定（{ps}），不能另填 {ps_given}。")
        known = True
    else:
        if stars:
            if ps_given == 0:
                warnings.append(f"序列中有 {stars} 个 '*'：按序列计硫代连接数（未采用填写的 0）。")
            elif ps_given is not None and ps_given != stars:
                errors.append(f"硫代连接数（ps_count = {ps_given}）与序列中 '*' 的个数（{stars}）"
                              "不一致：只填其中一个，或使两者一致。")
            ps = stars
        else:
            ps = ps_given or 0
        if n and ps > n - 1:
            errors.append(f"硫代连接数（{ps}）大于连接数（{n} 个核苷酸只有 {max(n - 1, 0)} 个连接）。")
        known = bool(stars) or ps in (0, n - 1)
        if not stars and n > 1 and ps == n - 1:
            links = ["PS"] * (n - 1)
        elif not stars and 0 < ps < n - 1:
            warnings.append("序列中未用 '*' 标出硫代位置：质量按硫代连接数计算，"
                            "但无法确定 5'/3' 端缺一个核苷酸的产物含几个硫代，这两项未列出。")
    r.update(ps=ps, ps_known=known, links=links)
    return r


def _rna_end_warning(names) -> str:
    return ("未指定骨架：端基为 RNA 特有的（" + "、".join(f"'{_shown(x)}'" for x in names)
            + "），普通字母按 RNA 计算。")


def _rna_end_on_dna(name) -> str:
    return (f"端基 '{_shown(name)}' 是 RNA 特有的，而普通字母按 DNA（脱氧核糖）计算：如为 RNA，"
            "请把骨架改为 RNA；如确为 DNA，请把这些字母写成 dA、dC 等明确的记号。")


def _code_composition(spec: Mapping, errors: list[str], warnings: list[str],
                      rna_ends=()) -> dict:
    """A composition keyed by residue codes (``{"dMeC": 4, "dA": 3}`` or ``"dMeC 4, dA 3"``):
    ``counts`` by library id, ``backbone`` and ``evidence`` (whether a key is a code the
    letter reader lacks)."""
    comp = spec.get("composition")
    n0 = len(errors)
    pairs: list[tuple[str, tuple | None, object]] = []
    if isinstance(comp, str) and _text(comp):
        found, errs = oligo_tokens.composition_pairs(comp)
        errors.extend(errs)
        for code, ent, num in found:
            if num is None:  # the code that stopped the reading: evidence only
                pairs.append((code, ent, 0))
            else:
                pairs.append((code, ent, int(num) if len(num) <= _MAX_DIGITS else float(num)))
    elif isinstance(comp, Mapping) and comp:
        for k, v in comp.items():
            pairs.append((_text(k), oligo_tokens.lookup_residue_code(_text(k)), v))
    else:
        errors.append("请输入核酸碱基组成（每种残基的个数）。")
    evidence = False
    for code, ent, _v in pairs:
        if ent is None:
            errors.append(f"碱基组成中的 '{_shown(code)}' 不是库中的残基记号。")
        elif not (ent[0] == "plain" and ent[1] in "ACGTU"
                  or ent[0] == "res" and ent[1] in ("dA", "dC", "dG", "dT")):
            evidence = True
    bb = _backbone_given(spec, errors)
    plain = {ent[1] for _c, ent, _v in pairs if ent and ent[0] == "plain"}
    loose = [ent for _c, ent, _v in pairs if ent and ent[0] in ("plain", "bbdep")]
    fixed = {_LIB_RESIDUE[ent[1]]["group"] for _c, ent, _v in pairs
             if ent and ent[0] in ("res", "sfx")}
    if bb is None:
        if "T" in plain and "U" in plain:
            errors.append("组成中同时有 T 和 U：请选择骨架（DNA 或 RNA）。")
        if "U" in plain and "T" not in plain:
            bb = "rna"
        elif not plain & {"T", "U"} and "rna" in fixed and "dna" not in fixed:
            bb = "rna"  # the sugar of the other residues (rA, Ψ ...)
        elif not plain & {"T", "U"} and rna_ends and "dna" not in fixed:
            bb = "rna"  # an RNA-only end group in a field (a cap, a 5'-triphosphate)
            if loose:
                warnings.append(_rna_end_warning(rna_ends))
        else:
            bb = "dna"
            if loose and not plain & {"T", "U"} and "dna" not in fixed:
                warnings.append("未指定骨架，组成中也没有 T 或 U：按 DNA 计算。")
    elif bb == "dna" and rna_ends and loose and "T" not in plain:
        errors.append(_rna_end_on_dna(rna_ends[0]))
    # a bare 'mC' among DNA residues: 2'-OMe-C or 5-Me-dC
    groups = [_LIB_RESIDUE[oligo_tokens.PLAIN[bb].get(ent[1]) or "dA"]["group"]
              if ent[0] == "plain" else "dna" if ent[0] == "bbdep" and bb == "dna"
              else _LIB_RESIDUE[ent[1]]["group"] if ent[0] in ("res", "sfx") else None
              for code, ent, _v in pairs if ent and not (ent == ("res", "mC") and code == "mC")]
    if any(ent == ("res", "mC") and code == "mC" for code, ent, _v in pairs) and groups and all(
            g in ("dna", "spacer") for g in groups) and "dna" in groups:
        errors.append(oligo_tokens.MC_AMBIGUOUS)
    counts: dict[str, int] = {}
    for code, ent, v in pairs:
        if ent is None:
            continue
        if ent[0] == "plain":
            rid = oligo_tokens.PLAIN[bb].get(ent[1])
            if rid is None:
                errors.append(f"{_BACKBONE_ZH[bb]} 骨架的组成中不应有 '{ent[1]}'："
                              + ("请写成 dU 或 rU，或把骨架改为 RNA。" if ent[1] == "U" else
                                 "请写成 dT 或 m5U，或把骨架改为 DNA。"))
                continue
        elif ent[0] == "bbdep":
            rid = oligo_tokens.BBDEP[ent[1]][bb]
            if rid is None:
                errors.append(f"DNA 的组成中不应有 '{_shown(code)}'：库中只有 RNA 的 N6-甲基腺苷（rm6A）；"
                              "如为 RNA 请写成 rm6A 或把骨架改为 RNA。")
                continue
        else:
            rid = ent[1]
        k = _count(v, f"碱基组成中 {_shown(code)} 的个数", errors)
        if k is not None:
            counts[rid] = counts.get(rid, 0) + k
    n = sum(counts.values())
    if len(errors) == n0 and n == 0:
        errors.append("碱基组成的总数为 0。")
    ps = _count(spec.get("ps_count"), "硫代连接数（ps_count）", errors) or 0
    if n and ps > n - 1:
        errors.append(f"硫代连接数（{ps}）大于连接数（{n} 个核苷酸只有 {max(n - 1, 0)} 个连接）。")
    return {"counts": counts, "backbone": bb, "evidence": evidence, "ps": ps}


def _oligo_ext(spec: Mapping, errors: list[str], warnings: list[str]) -> tuple[Formula, dict, str]:
    """An oligonucleotide read with the token notation's options: the chain (by the letter
    reader where it can, else by the token reader or the residue-code composition), its end
    groups (builtin, library or user-defined, given in the 5'/3' fields or as tokens at the
    ends of the sequence), the formula, details and description. On failure the details are
    what the page's preview needs (marked ``_failed``)."""
    kind = spec["kind"]
    notation, conv = _options(spec, errors)
    defs = _end_group_defs(spec.get("end_groups"), errors, warnings)
    field_refs = {end: _end_field(spec.get(key), end, defs, errors) for end, key in _END_KEY.items()}
    names = [nm for nm, d in defs.items() if d["token"]]
    fail: dict = {"_failed": True}
    if defs:
        fail["end_group_defs"] = {nm: dict(d["info"], ok=not d["errors"], errors_zh=d["errors"],
                                           warnings_zh=d["warnings"], used=False)
                                  for nm, d in defs.items()}
    # an RNA-only end group in a field (a cap, a 5'-triphosphate) weighs on the backbone as it
    # does written in the sequence: plain letters without T or U are then RNA
    rna_ends = [_text(spec.get(_END_KEY[e])) for e, r in field_refs.items()
                if r is not None and r[0] == "library" and r[1] in oligo_tokens.RNA_ENDS]
    bb_given = _backbone_given(spec, [])
    # the chain: the letter reader first (its '*' is PS), then the token reader
    le: list[str] = []
    lw: list[str] = []
    legacy = None
    if notation != "tokens" and conv == "star_ps":
        bare = dict(spec, five_prime=None, three_prime=None)
        f0, det0, desc0 = _oligo_legacy(bare, le, lw)
        if (not le and rna_ends and det0.get("backbone") == "dna"
                and not (det0.get("composition") or {}).get("T")):
            if bb_given is None:
                le, lw = [], []
                f0, det0, desc0 = _oligo_legacy(dict(bare, backbone="rna"), le, lw)
                lw.append(_rna_end_warning(rna_ends))
            else:
                le.append(_rna_end_on_dna(rna_ends[0]))
        if not le:
            legacy = (f0, det0, desc0)
            warnings.extend(lw)
    chain = None
    if legacy is None:
        if notation == "letters":
            if conv == "star_po":
                errors.append("连接约定为 '*' = PO 时只能用记号写法（notation 为 auto 或 tokens）。")
            errors.extend(le)
            warnings.extend(lw)
            return Formula(), fail, ""
        te: list[str] = []
        tw: list[str] = []
        if kind == "oligo_sequence":
            chain = _token_chain(spec, conv, names, te, tw, rna_ends)
            evidence = chain["evidence"]
        else:
            chain = _code_composition(spec, te, tw, rna_ends)
            evidence = chain["evidence"]
        if te:
            if le and not evidence and notation == "auto":
                errors.extend(le)
                warnings.extend(lw)
                hint = _mixed_case_hint(spec.get("sequence"))
                if hint:
                    errors.append(hint)
            else:
                errors.extend(te)
                warnings.extend(tw)
                if kind == "oligo_sequence":
                    fail.update(notation="tokens", normalized=chain["normalized"],
                                tokens=chain["tokens"], unknown_tokens=chain["unknown_tokens"])
            return Formula(), fail, ""
        warnings.extend(tw)
    # the end groups: a 5'/3' field and a token at that end of the sequence name one group
    ends: dict[str, tuple | None] = {}
    given_in: dict[str, str] = {}
    for end, key in (("5'", "five"), ("3'", "three")):
        fref = field_refs[end]
        tok = chain.get(key) if chain is not None and kind == "oligo_sequence" else None
        tref = None
        if tok:
            if tok["kind"] == "user":
                tref = ("user", tok["ref"])
            elif tok["ref"] == "phosphate":
                tref = ("builtin", "phosphate")
            else:
                tref = ("library", tok["ref"])
        if fref is None:
            ends[end] = None
            continue
        if tref is None or fref == tref:
            ends[end] = fref
            given_in[end] = "both" if tref else "field"
        elif fref == ("builtin", "OH"):
            ends[end] = tref
            given_in[end] = "sequence"
        else:
            side = "开头" if end == "5'" else "末尾"
            errors.append(f"序列{side}写了 {end} 端基 '{_shown(tok['text'])}'，而 {_END_FIELD_ZH[end]}"
                          f"选的是 '{_shown(spec.get(_END_KEY[end]))}'：只保留一处。")
            ends[end] = None
    # resolve each end group to its change of the molecule
    n_before = len(errors)
    bad_ends: list[str] = [_END_KEY[e] for e in ("5'", "3'") if field_refs[e] is None]
    nets: dict[str, Formula] = {}
    mass_only: dict[str, tuple[str, float]] = {}
    end_details: dict[str, dict] = {}
    for end, ref in ends.items():
        if ref is None or ref == ("builtin", "OH"):
            continue
        if ref[0] == "builtin":
            nets[end] = _HPO3
            if given_in.get(end) != "field":
                end_details[end] = {"name": "phosphate", "source": "builtin", "id": "phosphate",
                                    "name_zh": "磷酸", "given_in": given_in.get(end),
                                    "definition": None, "type": "builtin", "r_formula": "H2O3P",
                                    "charge": 0,
                                    "attach_atom": "P", "mass_only": False, "mass_kind": None,
                                    **_formula_info(_HPO3)}
            continue
        lib_id = ref[1] if ref[0] == "library" else None
        if ref[0] == "user":
            d = defs[ref[1]]
            if fail.get("end_group_defs"):
                fail["end_group_defs"][ref[1]]["used"] = True
            if d["errors"]:
                errors.extend(d["errors"])
                bad_ends.append(_END_KEY[end])
                continue
            warnings.extend(d["warnings"])
            lib_id = d["library"]
            info = d["info"]
            entry = {"name": ref[1], "source": "user", "id": lib_id,
                     "name_zh": _LIB_END[lib_id]["name_zh"] if lib_id in _LIB_END else None,
                     "given_in": given_in.get(end), "definition": info["definition"],
                     "type": info["type"], "r_formula": info["r_formula"],
                     "charge": info["charge"], "attach_atom": info["attach_atom"],
                     "mass_only": info["mass_only"], "mass_kind": info["mass_kind"],
                     "net_formula": info["net_formula"], "net_mono": info["net_mono"],
                     "net_average": info["net_average"]}
            if d["net"] is None:
                mass_only[end] = (d["mass_kind"], d["mass"])
                warnings.append(f"端基 '{_shown(ref[1], 40)}' 只给出质量：没有组成，因此只有"
                                f"{_MASS_KIND_ZH[d['mass_kind']]}质量，没有同位素分布。")
            else:
                nets[end] = d["net"]
        else:
            lib = _LIB_END[lib_id]
            net = parse_formula(lib["net_formula"], allow_negative=True)
            nets[end] = net
            entry = {"name": lib_id, "source": "library", "id": lib_id, "name_zh": lib["name_zh"],
                     "given_in": given_in.get(end), "definition": lib["smiles"], "type": "library",
                     "r_formula": lib["r_formula"], "charge": 0,
                     "attach_atom": _library_attach_atom(lib_id), "mass_only": False,
                     "mass_kind": None, **_formula_info(net)}
        if lib_id is not None and lib_id in _LIB_END and end not in _LIB_END[lib_id]["ends"]:
            errors.append(f"端基 '{_shown(_end_label(ref), 40)}' 只能用于 {_LIB_END[lib_id]['ends'][0]} 端。")
            bad_ends.append(_END_KEY[end])
        end_details[end] = entry
    if fail.get("end_group_defs"):
        for nm, d in defs.items():
            if not fail["end_group_defs"][nm]["used"] and d["errors"]:
                warnings.append(f"端基定义有误（未使用）：{d['errors'][0]}")
    kinds = {k for k, _m in mass_only.values()}
    if len(kinds) > 1:
        errors.append("5' 端和 3' 端的端基都只给出质量，且质量类型不同（平均/单同位素）：无法合并计算。")
    if len(errors) > n_before:
        bad_ends.extend(_END_KEY[e] for e, ref in ends.items() if ref is None and field_refs[e])
    if errors:
        if kind == "oligo_sequence":  # the chain as read, for the page's preview
            got = chain if chain is not None else oligo_tokens.read(
                spec.get("sequence") or "", backbone=_backbone_given(spec, []),
                user_names=names, convention=conv)
            if got.get("tokens"):
                fail.update(notation="tokens", normalized=got["normalized"], tokens=got["tokens"],
                            unknown_tokens=got.get("unknown_tokens") or [])
            if bad_ends:
                fail["bad_ends"] = sorted(set(bad_ends))
        return Formula(), fail, ""
    # formula, details, description
    if legacy is not None:
        f, details, desc = legacy
        details = dict(details)
        suffix = f"，{_FIVE_ZH['OH']}，{_THREE_ZH['OH']}"
        desc = desc[: -len(suffix)] if desc.endswith(suffix) else desc
    else:
        f, details, desc = _token_formula(kind, chain, conv)
    for end in ("5'", "3'"):
        if end in nets:
            f = f + nets[end]
    ref5, ref3 = ends["5'"] or ("builtin", "OH"), ends["3'"] or ("builtin", "OH")
    details["five_prime"] = ref5[1]
    details["three_prime"] = ref3[1]
    if end_details:
        details["end_groups"] = {("five_prime" if e == "5'" else "three_prime"): v
                                 for e, v in end_details.items()}
    if fail.get("end_group_defs"):
        details["end_group_defs"] = fail["end_group_defs"]
    texts = []
    for end, ref in (("5'", ref5), ("3'", ref3)):
        table = _FIVE_ZH if end == "5'" else _THREE_ZH
        if ref[0] == "builtin":
            texts.append(table[ref[1]])
        elif ref[0] == "library":
            nm = _LIB_END[ref[1]]["name_zh"]
            texts.append(nm if nm.startswith(end) else f"{end}-{nm}")
        else:
            t = f"{end}-{ref[1]}"
            if end in mass_only:
                mk, m = mass_only[end]
                t += f"（仅给出质量：净增 {m:+.2f} Da，{_MASS_KIND_ZH[mk]}）"
            texts.append(t)
    desc = f"{desc}，{texts[0]}，{texts[1]}"
    if mass_only:
        mk = next(iter(kinds))
        details["_mass_only"] = (mk, sum(m for _k, m in mass_only.values()))
    return f, details, desc


def _mixed_case_hint(seq) -> str | None:
    """A hint for a one-letter sequence that fails and mixes upper and lower case: some papers
    mark modified residues by case (lower case 2'-OMe in siRNA, upper case LNA in gapmers),
    which the one-letter reading ignores."""
    if not isinstance(seq, str):
        return None
    t = re.sub(r"[dr](?=[ACGTUI])", "", seq)
    if not (re.search(r"[acgtu]", t) and re.search(r"[ACGTU]", t)):
        return None
    return ("序列中大小写混用：有些写法用大小写表示修饰（siRNA 中小写常表示 2'-OMe，LNA 缺口体中大写常表示 "
            "LNA），单字母写法不区分大小写。修饰核苷酸请写成记号，例如 mU 或 oU（2'-OMe-U）、+A（LNA）、dT。")


def _token_formula(kind: str, chain: dict, conv: str) -> tuple[Formula, dict, str]:
    """The chain's formula (5'-OH, 3'-OH), its details and description (without the end
    groups), from the token reader or a residue-code composition."""
    ps, bb = chain["ps"], chain["backbone"]
    if kind == "oligo_sequence":
        units = chain["units"]
        counts: dict[str, int] = {}
        for u in units:
            counts[u["id"]] = counts.get(u["id"], 0) + 1
    else:
        counts = chain["counts"]
    order = sorted(counts, key=lambda k: _LIB_ORDER[k])
    n = sum(counts.values())
    f = Formula()
    for rid in order:
        f = f + Formula(_LIB_RESIDUE[rid]["formula"]) * counts[rid]
    f = f - _HPO3 + _H2O + _S_FOR_O * ps
    n_sp = sum(k for rid, k in counts.items() if _LIB_RESIDUE[rid]["group"] == "spacer")
    # DNA or RNA: every nucleotide with that sugar (and, in RNA, a natural base); else modified
    nts = [_LIB_RESIDUE[rid] for rid in counts if _LIB_RESIDUE[rid]["group"] != "spacer"]
    if nts and all(r["group"] == "dna" for r in nts):
        prefix = "DNA "
    elif nts and all(r["group"] == "rna" and not r["base_mod"] for r in nts):
        prefix = "RNA "
    else:
        prefix = "修饰"
    nt = f"{n - n_sp} nt" + (f" + {n_sp} 个间隔臂" if n_sp else "")
    details: dict = {"backbone": bb}
    if kind == "oligo_sequence":
        links = chain["links"]
        residues = []
        for i, u in enumerate(units):
            lib = _LIB_RESIDUE[u["id"]]
            item = {"pos": i + 1, "code": u["id"], "id": u["id"], "group": lib["group"],
                    "base_mod": bool(lib.get("base_mod")), "name_zh": lib["name_zh"],
                    "label_en": lib["label_en"], "formula": lib["formula"], "text": u["text"],
                    "start": u["start"], "end": u["end"]}
            if u.get("vendor"):
                item["vendor"] = True
            residues.append(item)
        seq = units[0]["id"] + "".join(("*" if ln == "PS" else " ") + u["id"]
                                       for ln, u in zip(links, units[1:]))
        details.update(n_residues=n, n_linkages=max(n - 1, 0), ps_count=ps,
                       composition={k: counts[k] for k in order}, sequence=seq,
                       ps_positions_known=chain["ps_known"], linkages=links, notation="tokens",
                       linkage_convention=conv, normalized=chain["normalized"],
                       residues=residues, tokens=chain["tokens"])
        src = "序列给定"
    else:
        details.update(n_residues=n, n_linkages=max(n - 1, 0), ps_count=ps,
                       composition={k: counts[k] for k in order}, notation="codes",
                       residues_table={k: {"id": k, "name_zh": _LIB_RESIDUE[k]["name_zh"],
                                           "label_en": _LIB_RESIDUE[k]["label_en"],
                                           "formula": _LIB_RESIDUE[k]["formula"]}
                                       for k in order})
        src = "碱基组成 " + "、".join(f"{k}×{counts[k]}" for k in order)
    if n_sp:
        details["n_spacers"] = n_sp
    desc = (f"{prefix}寡核苷酸，{nt}（{src}），硫代（PS）连接 {details['ps_count']}/{max(n - 1, 0)}")
    return f, details, desc


_THREE_LETTER = {"Ala": "A", "Arg": "R", "Asn": "N", "Asp": "D", "Cys": "C", "Gln": "Q",
                 "Glu": "E", "Gly": "G", "His": "H", "Ile": "I", "Leu": "L", "Lys": "K",
                 "Met": "M", "Phe": "F", "Pro": "P", "Ser": "S", "Thr": "T", "Trp": "W",
                 "Tyr": "Y", "Val": "V", "Sec": "U", "Pyl": "O"}
_THREE_LOWER = {k.lower(): v for k, v in _THREE_LETTER.items()}
_THREE_EXAMPLE_ZH = "例如 H-Asp-Arg-Val-OH 或 AspArgVal"


def _three_letter_residues(codes: list[str], errors: list[str]) -> list[str]:
    """The one-letter residues of three-letter codes (any case); a code the software lacks is
    an error that names it."""
    unknown = list(dict.fromkeys(c for c in codes if c.lower() not in _THREE_LOWER))
    if unknown:
        errors.append(
            f"不支持的三字母代码：{'、'.join(unknown[:8])}{'等' if len(unknown) > 8 else ''}。"
            f"支持的三字母代码：{'、'.join(_THREE_LETTER)}。非标准残基请从序列中去掉，"
            "再把它的残基组成填入附加组成（extra_formula）。")
        return []
    return [_THREE_LOWER[c.lower()] for c in codes]


def _one_letter_residues(s: str, errors: list[str]) -> list[str]:
    """The residues of a one-letter sequence (upper case); characters that are no letter and
    letters that are no residue are errors."""
    n_errors = len(errors)
    bad_chars = [f"第 {i + 1} 个字符 '{c}'" for i, c in enumerate(s) if not c.isalpha()]
    if bad_chars:
        errors.append("序列中有无法识别的字符：" + "、".join(bad_chars[:8])
                      + ("等" if len(bad_chars) > 8 else "") + "。")
    bad: dict[str, list[int]] = {}
    for i, c in enumerate(s):
        if c.isalpha() and (c.upper() not in ONE_LETTER_CODES or c == "u"):
            bad.setdefault(c, []).append(i + 1)
    if bad:
        parts = []
        for c, pos in list(bad.items())[:8]:
            where = "、".join(str(p) for p in pos[:5]) + ("…" if len(pos) > 5 else "")
            parts.append(f"'{c}'（第 {where} 位）")
        notes = []
        if any(c.upper() in "BZXJ" for c in bad):
            notes.append("B、Z、X、J 不是确定的氨基酸，无法计算组成")
        if "O" in bad or "o" in bad:
            notes.append("单字母序列不接受 O：吡咯赖氨酸请写三字母代码 Pyl")
        if "u" in bad:
            notes.append("硒代半胱氨酸请写大写 U（或三字母代码 Sec）")
        errors.append(f"多肽序列中有不允许的字母：{'；'.join(parts)}。允许的单字母代码："
                      f"{'、'.join(ONE_LETTER_CODES)}（不区分大小写，U 须大写）。"
                      + ("；".join(notes) + "。" if notes else ""))
    up = s.upper()
    if len(errors) > n_errors and (up.endswith(("OH", "NH2"))):
        hint = "提示：末尾的 'OH' 或 'NH2' 若是 C 端写法，请删去，并在 C 端选项中选择（游离羧基或酰胺）"
        if up.startswith(("H", "AC")):
            hint += ("；开头的 'H' 或 'Ac' 若是 N 端写法，也请删去并在 N 端选项中选择"
                     "（否则 H 按组氨酸、A 和 C 按丙氨酸和半胱氨酸计算）")
        errors.append(hint + "。")
    return [c.upper() for c in s if c.isalpha()]


def _peptide_sequence_text(text: str, errors: list[str],
                           warnings: list[str]) -> tuple[list[str], str | None, str | None]:
    """A peptide sequence's residues (one-letter codes, upper case) and the termini its notation
    names. Accepted:

    * one-letter codes, case-insensitive (``DRVYIHPF``, ``drvyihpf``); lower case among upper
      case is read as the same residue (``RGDfK``: a D-amino acid has the same composition);
    * three-letter codes separated by '-', '_' or spaces, in any case (``Asp-Arg-Val``,
      ``ASP ARG VAL``), ``D-``/``L-`` configuration prefixes ignored; or written together,
      capitalized (``AspArgVal``, ``HAspArgValOH``, ``AcAspArgNH2``: a form may drop dashes);
    * the end groups ``H-``/``Ac-`` and ``-OH``/``-NH2`` (with their dash, any case);
    * FASTA header lines and position numbers standing alone (``1 DRVYIHPF 8``) are ignored.

    What could be read two ways is an error, not a guess: a three-letter code the software lacks
    (Nle), mixed case that looks like a word (pyroGlu, an undashed Ac), a text in one case that
    reads wholly as two or more three-letter codes (ASPARGVAL), and a one-letter O (pyrrolysine
    only as Pyl: "...PFOH" is an end group typed without its dash)."""
    lines = [ln for ln in _text(text).splitlines() if not ln.strip().startswith(">")]
    s = " ".join(lines)
    s = re.sub(r"(?<![A-Za-z0-9])\d+(?![A-Za-z0-9])", " ", s)  # position numbers
    s = re.sub(r"\s*([-_])\s*", r"\1", s).strip()
    n_term = c_term = None
    m = re.match(r"(H|Ac)[-_]", s, re.IGNORECASE)
    if m:
        n_term = "acetyl" if m.group(1).lower() == "ac" else "H"
        s = s[m.end():]
    m = re.search(r"[-_](OH|NH2)$", s, re.IGNORECASE)
    if m:
        c_term = "amide" if m.group(1).lower() == "nh2" else "OH"
        s = s[:m.start()]
    tokens = [t for t in re.split(r"[\s\-_]+", s) if t]
    joined = "".join(tokens)
    if not joined:
        errors.append("请输入多肽序列。")
        return [], n_term, c_term
    if len(joined) > MAX_SEQUENCE:
        errors.append(f"序列过长（{len(joined)} 个字符，最多 {MAX_SEQUENCE}）。")
        return [], n_term, c_term
    # three-letter codes as separate tokens, any case; D-/L- configuration prefixes dropped
    codes: list[str] = []
    prefixes = 0
    for i, t in enumerate(tokens):
        if (t.lower() in ("d", "l") and i + 1 < len(tokens)
                and tokens[i + 1].lower() in _THREE_LOWER):
            prefixes += 1
            continue
        codes.append(t)
    prefix_note = "D-/L- 构型前缀不影响组成，已忽略。"
    if len(codes) >= 2 and all(len(t) == 3 and t.isalpha() for t in codes):
        if any(t.lower() in _THREE_LOWER for t in codes):
            if prefixes:
                warnings.append(prefix_note)
            return _three_letter_residues(codes, errors), n_term, c_term
        errors.append(f"序列按三个字母一组分隔（{'、'.join(codes[:4])}{'…' if len(codes) > 4 else ''}），"
                      "但都不是支持的三字母代码：若是单字母代码，请去掉分隔符（空格或连字符）；"
                      f"三字母代码{_THREE_EXAMPLE_ZH}，支持：{'、'.join(_THREE_LETTER)}。")
        return [], n_term, c_term
    if len(codes) == 1 and prefixes and re.fullmatch(r"[A-Z][a-z]{2}", codes[0]):  # "D-Ala"
        warnings.append(prefix_note)
        return _three_letter_residues(codes, errors), n_term, c_term
    # capitalized three-letter codes written together, with undashed end groups
    m = re.fullmatch(r"(H|Ac)?((?:[A-Z][a-z]{2})+)(OH|NH2)?", joined)
    if m:
        cs = re.findall(r"[A-Z][a-z]{2}", m.group(2))
        if any(c.lower() in _THREE_LOWER for c in cs):
            if m.group(1):
                if n_term is not None:
                    errors.append("序列的 N 端写了两次。")
                n_term = "acetyl" if m.group(1) == "Ac" else "H"
            if m.group(3):
                if c_term is not None:
                    errors.append("序列的 C 端写了两次。")
                c_term = "amide" if m.group(3) == "NH2" else "OH"
            return _three_letter_residues(cs, errors), n_term, c_term
    if re.search(r"[A-Z]", joined) and re.search(r"[a-z]", joined):
        word = re.search(r"[A-Z][a-z]{2,}", joined)
        if word:
            errors.append(f"序列大小写混用，'{word.group(0)}' 像是三字母代码或其他写法：请用单字母"
                          f"代码（例如 DRVYIHPF），或三字母代码（{_THREE_EXAMPLE_ZH}；支持："
                          f"{'、'.join(_THREE_LETTER)}）；非标准残基请用附加组成（extra_formula）补上。")
            return [], n_term, c_term
        if re.match(r"Ac[A-Z]", joined):
            errors.append("开头的 'Ac' 像是 N 端乙酰基：请删去，并在 N 端选项中选择乙酰化"
                          "（或写成带连字符的 'Ac-'）。")
            return [], n_term, c_term
        warnings.append("序列中大小写混用：小写字母按同一种氨基酸计算"
                        "（D-构型氨基酸与 L-构型的组成相同）。")
    else:
        m = re.fullmatch(r"(H|AC)?((?:[A-Z]{3})+)(OH|NH2)?", joined.upper())
        cs = re.findall(r"[A-Z]{3}", m.group(2)) if m else []
        if cs and all(c.lower() in _THREE_LOWER for c in cs):
            dashed = "-".join(c.capitalize() for c in cs)
            if len(cs) >= 2 or m.group(3):
                errors.append(f"序列 '{joined}' 整段可以读作三字母代码 {dashed}，无法确定是单字母"
                              "还是三字母代码：三字母代码请写成首字母大写（例如 "
                              f"{''.join(c.capitalize() for c in cs)}）或用连字符分隔；"
                              "若确是单字母序列，请改用「多肽氨基酸组成」输入。")
                return [], n_term, c_term
            warnings.append(f"'{joined}' 按单字母代码计算（{'-'.join(joined.upper())}）；"
                            f"若指三字母代码 {dashed}，请写成首字母大写（{cs[0].capitalize()}）。")
    if n_term == "H" and c_term is None:
        warnings.append("开头的 'H-' 按 N 端游离氨基处理（不计为组氨酸）；若是组氨酸，请去掉连字符。")
    return _one_letter_residues(joined, errors), n_term, c_term


def _peptide(spec: Mapping, errors: list[str], warnings: list[str]) -> tuple[Formula, dict, str]:
    kind = spec["kind"]
    n_note = c_note = None
    residues: list[str] = []
    if kind == "peptide_sequence":
        residues, n_note, c_note = _peptide_sequence_text(spec.get("sequence") or "", errors,
                                                          warnings)
        counts = _letter_counts(r for r in residues if r in PEPTIDE_RESIDUES)
    else:
        counts = _composition(spec.get("composition"), PEPTIDE_RESIDUES, "氨基酸组成", errors,
                              _THREE_LETTER)
    n_term = _ends(spec.get("n_term"), _N_TERM, "N 端（n_term）", errors, "H")
    c_term = _ends(spec.get("c_term"), _C_TERM, "C 端（c_term）", errors, "OH")
    # the termini the sequence notation names win over the form's defaults (H, OH); a
    # different choice made in the form is a conflict
    if n_note and n_term != n_note:
        if n_term == "H":
            n_term = n_note
        else:
            errors.append("序列写法标出的 N 端（H-）与所选 N 端（乙酰化）不一致。")
    if c_note and c_term != c_note:
        if c_term == "OH":
            c_term = c_note
        else:
            errors.append("序列写法标出的 C 端（-OH）与所选 C 端（酰胺）不一致。")
    ss = _count(spec.get("disulfides"), "二硫键数（disulfides）", errors) or 0
    n_cys = counts.get("C", 0)
    if ss and 2 * ss > n_cys:
        errors.append(f"二硫键数（{ss}）需要 {2 * ss} 个半胱氨酸（C），组成中只有 {n_cys} 个。")
    scheme = _synthesis_scheme(spec.get("synthesis"), errors)
    extra_pg = _extra_protecting_groups(spec.get("protecting_groups"), errors)
    if errors:
        return Formula(), {}, ""
    f = peptide_composition_formula(counts, n_term, c_term, ss)
    n = sum(counts.values())
    details = {"n_residues": n, "n_term": n_term, "c_term": c_term, "disulfides": ss,
               "composition": {k: counts[k] for k in sorted(counts)}, "synthesis": scheme,
               "protecting_groups": list(extra_pg)}
    if kind == "peptide_sequence":
        details["sequence"] = "".join(residues)
    src = "序列给定" if kind == "peptide_sequence" else "按氨基酸组成"
    desc = (f"多肽，{n} 个残基（{src}），{_N_TERM_ZH[n_term]}，{_C_TERM_ZH[c_term]}，"
            f"二硫键 {ss} 个")
    if scheme != "fmoc":  # the default scheme is not worth a word; another choice is
        desc += f"，合成工艺 {peptide_library.SCHEME_NAMES[scheme]}"
    return f, details, desc


def _synthesis_scheme(value, errors: list[str]) -> str:
    """The protecting-group scheme a peptide spec names (``synthesis``), "fmoc" by default."""
    if value in (None, ""):
        return "fmoc"
    v = str(value).strip().lower()
    if v in peptide_library.SCHEME_NAMES:
        return v
    choices = "、".join(s["id"] for s in peptide_library.SYNTHESIS_SCHEMES)
    errors.append(f"合成工艺（synthesis）'{value}' 无法识别，可选：{choices}"
                  "（分别为 Fmoc/tBu、Boc/Bzl、来源不明由杂质推测）。")
    return "fmoc"


def _extra_protecting_groups(value, errors: list[str]) -> tuple[str, ...]:
    """The protecting groups a peptide spec asks for by id beyond the scheme's own."""
    if value in (None, "", ()):
        return ()
    if isinstance(value, str):
        value = [value]
    try:
        items = [str(v).strip().lower() for v in value]
    except TypeError:
        errors.append("保护基（protecting_groups）需要是一组保护基 id。")
        return ()
    known = {pg["id"] for pg in peptide_library.PROTECTING_GROUPS}
    out: list[str] = []
    for v in items:
        if not v:
            continue
        if v not in known:
            errors.append(f"保护基（protecting_groups）'{v}' 不在保护基表中，"
                          f"可选：{'、'.join(sorted(known))}。")
        elif v not in out:
            out.append(v)
    return tuple(out)


# ------------------------------------------------------------------------------- proteins
#: most chains one protein target may list
MAX_CHAINS = 20
#: most copies of one chain
MAX_CHAIN_COPIES = 50
#: most glycosylation sites in one molecule
MAX_GLYCAN_SITES = 12
#: glycoform combinations are listed for a molecule with at most this many sites
MAX_COMBO_SITES = 4

_GLYCO_STATE_ZH = {"glycosylated": "按所选糖型计", "pngase": "PNGase F 脱糖（位点 Asn→Asp）",
                   "none": "无糖基"}
_GLYCO_STATES = {"glycosylated": ("glycosylated", "糖基化", "glyco", "yes", "糖基化"),
                 "pngase": ("pngase", "pngasef", "pngase_f", "deglycosylated", "脱糖"),
                 "none": ("none", "no", "aglycosylated", "无", "无糖基")}


def _chain(raw, index: int, errors: list[str], warnings: list[str]) -> dict | None:
    """One chain of a protein target: its residues, copies and glycosylation sites."""
    if isinstance(raw, str):
        raw = {"sequence": raw}
    if not isinstance(raw, Mapping):
        errors.append(f"第 {index} 条链的格式不正确（应为一段序列，或一个带 sequence 的对象）。")
        return None
    name = _text(raw.get("name")) or f"链 {index}"
    own: list[str] = []
    residues, n_note, c_note = _peptide_sequence_text(_text(raw.get("sequence")), own, warnings)
    errors.extend(f"{name}：{m}" for m in own)
    copies = _count(raw.get("copies"), f"{name} 的拷贝数（copies）", errors)
    copies = 1 if copies in (None, 0) else copies
    if copies > MAX_CHAIN_COPIES:
        errors.append(f"{name} 的拷贝数过多（{copies}，最多 {MAX_CHAIN_COPIES}）。")
        return None
    sites = _count(raw.get("glycan_sites"), f"{name} 的糖基化位点数（glycan_sites）", errors) or 0
    if own or not residues:
        return None
    counts = _letter_counts(r for r in residues if r in PEPTIDE_RESIDUES)
    n_term = n_note or "H"
    c_term = c_note or "OH"
    f = peptide_composition_formula(counts, n_term, c_term, 0)
    return {"name": name, "sequence": "".join(residues), "n_residues": len(residues),
            "copies": copies, "glycan_sites": sites, "composition": counts,
            "n_term": n_term, "c_term": c_term, "formula": f, "mass": float(f.avg_mass)}


def _glycosylation(spec: Mapping, sites: int, errors: list[str],
                   warnings: list[str]) -> dict:
    """The glycosylation of a protein target: its state, the glycan at every site and the list
    of glycoforms the related products are built from."""
    raw = spec.get("glycan_state")
    state = "glycosylated"
    if raw not in (None, ""):
        key = _text(raw).lower()
        state = next((s for s, al in _GLYCO_STATES.items() if key in al), None)
        if state is None:
            errors.append(f"糖基化状态（glycan_state）只能是 glycosylated、pngase 或 none"
                          f"（收到 {_shown(raw)}）。")
            state = "glycosylated"
    main = glycan_library.DEFAULT_GLYCAN
    if spec.get("glycan") not in (None, ""):
        g = glycan_library.glycan(spec.get("glycan"))
        if g is None:
            errors.append(f"未知的糖型 {_shown(spec.get('glycan'))}。可选："
                          + "、".join(g["id"] for g in glycan_library.GLYCANS) + "。")
        else:
            main = g["id"]
    listed: list[str] = []
    raw_list = spec.get("glycans")
    if raw_list in (None, "", ()):
        listed = list(glycan_library.DEFAULT_LIST)
    else:
        if isinstance(raw_list, str):
            raw_list = re.split(r"[\s,;，；、]+", raw_list.strip())
        if not isinstance(raw_list, (list, tuple)):
            errors.append("糖型列表（glycans）应为一组糖型名称。")
            raw_list = ()
        unknown = []
        for item in raw_list:
            g = glycan_library.glycan(item)
            if g is None:
                unknown.append(_shown(item))
            elif g["id"] not in listed:
                listed.append(g["id"])
        if unknown:
            warnings.append("未知的糖型已忽略：" + "、".join(unknown) + "。可选："
                            + "、".join(g["id"] for g in glycan_library.GLYCANS) + "。")
    if main not in listed:
        listed.insert(0, main)
    if state == "glycosylated" and not sites:
        warnings.append("没有给出糖基化位点数，按无糖基计算；如需列出糖型，请在链上填写位点数。")
    return {"state": state, "glycan": main, "glycans": listed}


def _payload(spec: Mapping, errors: list[str], warnings: list[str]) -> dict | None:
    """An antibody-drug conjugate's payload: what one payload adds and how many to list."""
    raw = spec.get("payload")
    if raw in (None, "", {}):
        return None
    if isinstance(raw, (str, int, float)):
        raw = {"formula": raw} if isinstance(raw, str) else {"mass": raw}
    if not isinstance(raw, Mapping):
        errors.append("载荷（payload）的格式不正确（应为一个对象）。")
        return None
    attach = glycan_library.DEFAULT_ATTACHMENT
    if raw.get("attach") not in (None, ""):
        key = _text(raw.get("attach")).lower()
        if key in glycan_library.ATTACHMENT_BY_ID:
            attach = key
        else:
            errors.append("载荷的连接方式（attach）只能是 "
                          + "、".join(glycan_library.ATTACHMENT_BY_ID)
                          + f"（收到 {_shown(raw.get('attach'))}）。")
    max_dar = _count(raw.get("max_dar"), "最大载荷数（max_dar）", errors)
    if max_dar in (None, 0):
        max_dar = glycan_library.DEFAULT_MAX_DAR
    if max_dar > glycan_library.MAX_DAR:
        errors.append(f"最大载荷数过大（{max_dar}，最多 {glycan_library.MAX_DAR}）。")
        max_dar = glycan_library.MAX_DAR
    bond = parse_formula(glycan_library.ATTACHMENT_BY_ID[attach]["delta"] or "H0",
                         allow_negative=True)
    out = {"attach": attach, "max_dar": max_dar,
           "attach_zh": glycan_library.ATTACHMENT_BY_ID[attach]["name_zh"]}
    nested = raw.get("spec")
    text = raw.get("formula")
    mass = raw.get("mass")
    given = [k for k, v in (("spec", nested), ("formula", text), ("mass", mass))
             if v not in (None, "", {})]
    if len(given) > 1:
        errors.append("载荷只能用一种方式给出：分子式（formula）、质量（mass）或样品信息（spec）。")
        return None
    if not given:
        errors.append("请给出载荷的分子式、质量，或它自身的样品信息（小分子、多肽、寡核苷酸或蛋白）。")
        return None
    if nested not in (None, "", {}):
        if not isinstance(nested, Mapping):
            errors.append("载荷的样品信息（payload.spec）格式不正确（应为一个对象）。")
            return None
        sub = dict(nested)
        if sub.pop("payload", None) is not None:
            warnings.append("载荷自身的载荷（payload）已忽略：载荷不再套载荷。")
        res = compute(sub)
        if not res.get("ok"):
            errors.extend(f"载荷：{m}" for m in res.get("errors_zh") or ["样品信息有误。"])
            return None
        warnings.extend(f"载荷：{m}" for m in res.get("warnings_zh") or ())
        out["spec"] = sub
        out["description_zh"] = res.get("description_zh")
        if res.get("formula"):
            f = Formula(res["formula"]) + bond
            out.update(formula=f.hill(), mono=float(f.mono_mass), average=float(f.avg_mass),
                       mass_kind=None)
        else:  # a payload whose own spec gives one mass kind only
            mk = "mono" if res.get("mono_mass") is not None else "average"
            m = res.get("mono_mass") if mk == "mono" else res.get("average_mass")
            d = float(bond.mono_mass if mk == "mono" else bond.avg_mass)
            out.update(formula=None, mass_kind=mk, **{mk: float(m) + d})
    elif text not in (None, ""):
        try:
            f = parse_formula(text) + bond
        except TargetError as e:
            errors.extend(f"载荷：{m}" for m in e.messages_zh)
            return None
        out.update(formula=f.hill(), mono=float(f.mono_mass), average=float(f.avg_mass),
                   mass_kind=None)
    else:
        m = _mass_number(mass)
        if m is None or m <= 0:
            errors.append(f"载荷的质量必须是正数（收到 {_shown(mass)}）。")
            return None
        mk = _mass_kind(raw.get("mass_kind"), "average") or "average"
        d = float(bond.mono_mass if mk == "mono" else bond.avg_mass)
        out.update(formula=None, mass_kind=mk, **{mk: m + d})
        if mk == "average":
            warnings.append("载荷只给了平均质量：载荷数（DAR）系列只有平均质量，没有单同位素质量。")
    return out


def _protein(spec: Mapping, errors: list[str], warnings: list[str]) -> tuple[Formula, dict, str]:
    """A protein target: one or more chains, their disulfides, glycosylation and payload."""
    raw_chains = spec.get("chains")
    if raw_chains in (None, "", (), []) and spec.get("sequence") not in (None, ""):
        raw_chains = [{"name": "链 1", "sequence": spec.get("sequence")}]
    if isinstance(raw_chains, (str, Mapping)):
        raw_chains = [raw_chains]
    if not isinstance(raw_chains, (list, tuple)) or not raw_chains:
        errors.append("请输入蛋白的链（chains）：每条链一段序列，并给出拷贝数与糖基化位点数"
                      "（一个完整 IgG：重链 2 份、每份 1 个位点，轻链 2 份）。")
        return Formula(), {}, ""
    if len(raw_chains) > MAX_CHAINS:
        errors.append(f"链数过多（{len(raw_chains)}，最多 {MAX_CHAINS}）。")
        return Formula(), {}, ""
    chains = [c for c in (_chain(r, i, errors, warnings)
                          for i, r in enumerate(raw_chains, 1)) if c]
    if errors or not chains:
        return Formula(), {}, ""
    sites = sum(c["glycan_sites"] * c["copies"] for c in chains)
    if sites > MAX_GLYCAN_SITES:
        errors.append(f"糖基化位点过多（{sites} 个，最多 {MAX_GLYCAN_SITES}）。")
        return Formula(), {}, ""
    ss = _count(spec.get("disulfides"), "二硫键数（disulfides）", errors) or 0
    n_cys = sum(c["composition"].get("C", 0) * c["copies"] for c in chains)
    if ss and 2 * ss > n_cys:
        errors.append(f"二硫键数（{ss}）需要 {2 * ss} 个半胱氨酸（C），所有链合计只有 {n_cys} 个。")
    glyco = _glycosylation(spec, sites, errors, warnings)
    payload = _payload(spec, errors, warnings)
    if errors:
        return Formula(), {}, ""
    f = Formula()
    for c in chains:
        f = f + c["formula"] * c["copies"]
    f = f - Formula("H2") * ss
    glyco_f = Formula()
    if sites:
        if glyco["state"] == "glycosylated":
            glyco_f = glycan_library.formula(glyco["glycan"]) * sites
        elif glyco["state"] == "pngase":
            glyco_f = parse_formula(glycan_library.PNGASE_DELTA, allow_negative=True) * sites
    f = f + glyco_f
    n_chains = sum(c["copies"] for c in chains)
    n_res = sum(c["n_residues"] * c["copies"] for c in chains)
    details = {"chains": [{k: v for k, v in c.items() if k != "formula"} for c in chains],
               "n_chains": n_chains, "n_residues": n_res, "disulfides": ss,
               "glycan_sites": sites, "glycan_state": glyco["state"],
               "glycan": glyco["glycan"] if sites and glyco["state"] == "glycosylated" else None,
               "glycans": glyco["glycans"]}
    if payload:
        details["payload"] = {k: v for k, v in payload.items() if k != "spec"}
        if payload.get("spec"):
            details["payload"]["spec"] = payload["spec"]
    kinds = "、".join(f"{c['name']}×{c['copies']}" if c["copies"] > 1 else c["name"]
                      for c in chains)
    desc = (f"蛋白，{len(chains)} 种链（{kinds}），共 {n_chains} 条、{n_res} 个残基，"
            f"二硫键 {ss} 个")
    if sites:
        if glyco["state"] == "glycosylated":
            desc += f"，{sites} 个糖基化位点（每个位点按 {glyco['glycan']} 计）"
        else:
            desc += f"，{sites} 个糖基化位点（{_GLYCO_STATE_ZH[glyco['state']]}）"
    if payload:
        what = payload.get("formula") or (
            f"{payload.get(payload['mass_kind']):.2f} Da" if payload.get("mass_kind") else "")
        desc += f"，载荷 {what}（{payload['attach_zh']}，目标为未偶联形式 DAR 0）"
    return f, details, desc


def compute(spec: Mapping) -> dict:
    """The theoretical values of a target (TargetResult): ``ok``, ``errors_zh``, ``formula``
    (Hill), ``mono_mass``, ``average_mass``, ``most_abundant_mass``, ``pattern`` ({mass,
    abundance}: isotopologue centroid masses and abundances relative to the most abundant = 1,
    the peaks above :data:`PATTERN_THRESHOLD` of it), ``description_zh`` and ``related``
    (:func:`related`); also ``warnings_zh``, ``kind``, ``name``, ``details`` (the parsed spec:
    residue counts, linkages, termini, the conjugate groups as ``{id, name_zh, count}``) and
    ``note_zh``. A spec that cannot be computed gives
    ``ok`` False with the reasons in ``errors_zh`` and None masses; so does a composition larger
    than :data:`MAX_ATOMS` atoms or :data:`MAX_MASS` Da (its isotope pattern would take too
    long). The ``details`` of a failure are empty, except for a nucleic-acid sequence the token
    reader read (or tried as tokens), whose details keep that reading for the page's preview:
    ``notation``, ``normalized``, ``tokens``, ``unknown_tokens``, ``bad_ends`` (the end fields
    whose end group failed) and ``end_group_defs``, the token lists cut to their first
    :data:`MAX_PREVIEW_TOKENS` and 100 items (``tokens_truncated``,
    ``unknown_tokens_truncated``); this holds for a spec in the letter shape too (``dGdG*dA``
    with a wrong backbone). A text in the letter notation that fails keeps ``{}``. It never
    raises: an unforeseen failure is reported the same way, with the original message.
    JSON-able throughout."""
    try:
        return _compute(spec)
    except TargetError as e:
        errors = e.messages_zh
    except Exception as e:  # noqa: BLE001 - a bad spec is reported, never raised
        errors = [f"无法计算样品信息（内部错误；原文：{type(e).__name__}: {e}）。"]
    try:
        return _empty_result(spec, errors, [])
    except Exception:  # noqa: BLE001
        return _empty_result(None, errors, [])


def _mean_offset(el: str) -> float:
    """An element's mean nominal mass above its lightest isotope."""
    m0 = lightest_mass(el)
    return sum(i.abundance * round(i.mass - m0) for i in ISOTOPES[el])


def _size_errors(f: Formula) -> list[str]:
    """Why a composition is too large to compute (empty when it is not)."""
    atoms = sum(v for _, v in f.items() if v > 0)
    mono = f.mono_mass
    if atoms > MAX_ATOMS or not math.isfinite(mono) or mono > MAX_MASS:
        return [f"组成过大（{atoms:.6g} 个原子，单同位素质量约 {mono:.6g} Da；最多 {MAX_ATOMS:,} "
                f"个原子、{MAX_MASS:,.0f} Da）：请检查输入中的数字。"]
    span = sum(v * _mean_offset(el) for el, v in f.items() if v > 0)
    if span > MAX_PATTERN_SPAN:
        heavy = sorted((el for el, v in f.items() if v > 0 and _mean_offset(el) > 0.3),
                       key=lambda el: -f[el] * _mean_offset(el))
        return [f"同位素分布过宽，计算会过慢（约 {span:,.0f} 个质量单位，最多 "
                f"{MAX_PATTERN_SPAN:,}）：{'、'.join(heavy[:3]) or '重元素'} 的原子数过多，"
                "请检查输入中的数字。"]
    return []


def _compute(spec: Mapping) -> dict:
    errors: list[str] = []
    warnings: list[str] = []
    if not isinstance(spec, Mapping):
        return _empty_result(None, ["样品信息格式不正确（应为一个对象）。"], warnings)
    kind = _text(spec.get("kind"))
    if kind not in KINDS:
        msg = ("请选择样品信息的类型。" if not kind else f"未知的样品信息类型 {kind!r}。")
        return _empty_result(spec, [msg + "可选：" + "、".join(_KIND_ZH[k] for k in KINDS)
                                    + "。"], warnings)
    spec = dict(spec, kind=kind)
    name = _text(spec.get("name")) or None
    if kind == "mass":
        return _compute_mass(spec, name, errors, warnings)
    extra = _extra(spec, errors)
    conj_f, conj = _conjugates(spec, kind, errors)
    reference = _reference_spec(spec, errors)
    details: dict = {}
    if kind == "formula":
        text = spec.get("formula")
        if text is None or (isinstance(text, str) and not _text(text)):
            errors.append("请输入分子式。")
            f, desc = Formula(), ""
        else:
            try:
                f = parse_formula(text)
            except TargetError as e:
                errors.extend(e.messages_zh)
                f = Formula()
            desc = "按分子式"
        details.update(_formula_options(spec, errors, warnings))
    elif kind.startswith("oligo"):
        f, details, desc = _oligo(spec, errors, warnings)
    elif kind == "protein":
        f, details, desc = _protein(spec, errors, warnings)
    else:
        f, details, desc = _peptide(spec, errors, warnings)
    failed = details.pop("_failed", False)
    mass_only = details.pop("_mass_only", None)
    if not errors:
        f = _apply_extra(f, extra, errors)
    if not errors and conj:
        f = f + conj_f
    if not errors and not len(f):
        errors.append("组成为空。")
    if not errors:
        errors.extend(_size_errors(f))
    if errors:
        out = _empty_result(spec, oligo_tokens.cap_messages(errors),
                            oligo_tokens.cap_messages(warnings))
        if failed:  # what the page's preview shows of a sequence the token reader failed on
            for key, limit in (("tokens", MAX_PREVIEW_TOKENS), ("unknown_tokens", 100)):
                if len(details.get(key) or ()) > limit:
                    details[key] = details[key][:limit]
                    details[key + "_truncated"] = True
            out["details"] = details
        return out
    out = _empty_result(spec, [], warnings)
    if mass_only:  # an end group given by one mass alone: no formula, one mass kind
        mk, m = mass_only
        out["mono_mass"] = float(f.mono_mass) + m if mk == "mono" else None
        out["average_mass"] = float(f.avg_mass) + m if mk == "average" else None
        details["part_formula"] = f.hill()
    else:
        out.update(_masses(f))
    out["ok"] = True
    if conj:
        details["conjugates"] = conj
        desc += "，缀合 " + "、".join(c["name_zh"] + (f" ×{c['count']}" if c["count"] > 1 else "")
                                     for c in conj)
    if extra is not None:
        details["extra_formula"] = _signed_formula(extra)
        desc += f"，另加组成 {_signed_formula(extra)}"
    out["details"] = details
    title = f"{name}：" if name else ""
    if mass_only:
        mk = mass_only[0]
        m = out["mono_mass"] if mk == "mono" else out["average_mass"]
        mtext = f"{m:.4f}" if mk == "mono" else f"{m:.2f}"
        out["description_zh"] = (f"{title}{desc}；{_MASS_KIND_ZH[mk]}质量 {mtext} Da"
                                 f"（{COMPUTED_NOTE_ZH}；端基只给出质量，没有分子式和同位素分布）")
    else:
        out["description_zh"] = (f"{title}{desc}；分子式 {out['formula']}，单同位素质量 "
                                 f"{out['mono_mass']:.4f} Da，平均质量 {out['average_mass']:.2f} Da"
                                 f"（{COMPUTED_NOTE_ZH}）")
    if reference is not None:
        _compare_reference(out, reference, details, warnings)
    out["related"] = related(out, _formula=f, _warnings=warnings)
    return out


def _formula_options(spec: Mapping, errors: list[str], warnings: list[str]) -> dict:
    """A formula target's ``transformations`` ("small_molecule", the default, or "none") and
    ``groups`` (the protecting and activating groups it carries, by id)."""
    raw = spec.get("transformations")
    mode = "small_molecule" if raw in (None, "") else _text(raw)
    if mode not in ("small_molecule", "none"):
        errors.append(f"转化产物（transformations）应为 small_molecule 或 none，不是 {_shown(raw)}。")
        mode = "none"
    groups, unknown = small_molecule_library.group_ids(spec.get("groups"))
    if unknown:
        warnings.append("未知的保护或活化基团已忽略：" + "、".join(_shown(u) for u in unknown)
                        + "。可选：" + "、".join(small_molecule_library.GROUP_IDS) + "。")
    return {"transformations": mode, "groups": groups}


def _small_molecule_related(base: Formula, det: Mapping) -> list[dict]:
    """The products a formula target's transformations and named groups give, where the
    product's formula has no negative count."""
    if (det.get("transformations") or "small_molecule") == "none":
        return []
    out = []
    for t in small_molecule_library.products(det.get("groups") or ()):
        f = base + parse_formula(small_molecule_library.delta_text(t["gain"], t["loss"]),
                                 allow_negative=True)
        if any(n < 0 for _, n in f.items()) or not len(f):
            continue
        item = _related_item(f"sm_{t['id']}", "目标分子 " + t["label_zh"],
                             "target " + t["label_en"], base, f)
        item["basis_zh"] = t["basis_zh"]
        if t.get("group"):
            item["group"] = t["group"]
        out.append(item)
    return out


def _reference_spec(spec: Mapping, errors: list[str]) -> tuple[float, str] | None:
    """The paper's mass to compare with (``reference_mass``, ``reference_mass_kind``)."""
    raw = spec.get("reference_mass")
    if _blank(raw):
        return None
    m = _mass_number(raw)
    if m is None or math.isnan(m):
        errors.append(f"文献质量（reference_mass）无法读成数字（收到 {_shown(raw)!r}）。")
        return None
    if m <= 0:
        errors.append(f"文献质量（reference_mass）须是正数（收到 {_shown(raw)!r}）。")
        return None
    if m > MAX_MASS:
        errors.append(f"文献质量（reference_mass）过大（收到 {_shown(raw)!r}，最大 {MAX_MASS:,.0f} Da）。")
        return None
    mk = _mass_kind(spec.get("reference_mass_kind"))
    if mk is None:
        errors.append("文献质量类型（reference_mass_kind）只能是 mono 或 average"
                      f"（收到 {_shown(spec.get('reference_mass_kind'))!r}）。")
        return None
    return m, mk


def _reference_tol(mass: float, kind: str) -> float:
    da, ppm = REFERENCE_TOL[kind]
    return max(da, abs(mass) * ppm * 1e-6)


def _compare_reference(out: dict, reference: tuple[float, str], details: dict,
                       warnings: list[str]) -> None:
    """``details.reference`` (the paper's mass against the computed one of the same kind) and,
    where they differ by more than :data:`REFERENCE_TOL`, a warning with the likely cause: a
    whole number of PS<->PO steps (the linkage convention) or the other mass kind."""
    ref, mk = reference
    computed = out["mono_mass" if mk == "mono" else "average_mass"]
    info = {"mass": ref, "kind": mk, "computed": computed, "delta_da": None, "delta_ppm": None}
    details["reference"] = info
    if computed is None:
        have = "单同位素" if out.get("mono_mass") is not None else "平均"
        warnings.append(f"无法与文献质量比较：目标只有{have}质量。")
        return
    d = computed - ref
    info.update(delta_da=d, delta_ppm=d / ref * 1e6)
    tol = _reference_tol(ref, mk)
    if abs(d) <= tol:
        return
    msg = (f"计算的{_MASS_KIND_ZH[mk]}质量与文献质量相差 {d:+.2f} Da（{d / ref * 1e6:+.0f} ppm）。")
    step = float(_S_FOR_O.mono_mass if mk == "mono" else _S_FOR_O.avg_mass)
    k = round(d / step)
    n_link = details.get("n_linkages") if out.get("kind", "").startswith("oligo") else None
    other = "average" if mk == "mono" else "mono"
    other_mass = out.get(f"{other}_mass")
    if n_link and 1 <= abs(k) <= n_link and abs(d - k * step) <= tol:
        msg += (f"差值约为 {abs(k)} 个 PS↔PO 之差：请检查 '*' 表示 PS 还是 PO（连接约定）"
                "以及骨架默认的连接。")
    elif other_mass is not None and abs(other_mass - ref) <= _reference_tol(ref, other):
        msg += (f"文献质量与计算的{_MASS_KIND_ZH[other]}质量相符：文献质量类型是否应为"
                f"{_MASS_KIND_ZH[other]}？")
    warnings.append(msg)


#: alias kinds of optional notation styles the sequence reader does not read yet
_STYLE_ALIASES = ("suffix_ionis", "suffix_alnylam", "suffix_biochem", "case_alnylam")
#: alias kinds whose meaning depends on the backbone
_BACKBONE_ALIASES = ("plain_dna", "plain_rna", "backbone_dependent")
_NOT_PLAIN_ALIASES = _STYLE_ALIASES + _BACKBONE_ALIASES + ("vendor_code",)


def library() -> dict:
    """The residue, spacer and end-group library as the page lists it: ``residues`` and
    ``spacers`` (``{id, code, group, base_mod, name_zh, name_en, label_en, formula, mono,
    average, aliases, backbone_aliases, vendor_codes, style_aliases}``), ``end_groups`` (``{id, name_zh, name_en,
    ends, smiles, r_formula, net_formula, net_mono, net_average, aliases, vendor_codes,
    certainty, impurities}``), ``conjugates`` (the conjugates an oligonucleotide end group is
    known by name only, with their typical impurities: ``{id, name_zh, match, trivalent,
    impurities}``), ``conjugate_groups`` (the conjugate and linker groups a target can name in
    its ``conjugates`` field: ``{id, name_zh, name_en, classes, note_zh, delta_formula,
    delta_mono, delta_average, impurities}``), ``synthesis_schemes`` (the peptide synthesis
    schemes a target can name in its ``synthesis`` field: ``{id, name_zh, name_en, note_zh,
    default}``), ``protecting_groups`` (the peptide protecting groups, those a scheme lists by
    itself and those a target can ask for by id in ``protecting_groups``: ``{id, name_zh,
    name_en, scheme, residues, n_term, backbone, default, basis_zh, delta_formula, delta_mono,
    delta_average}``) and ``styles`` (the optional notation styles that can be switched on:
    none yet). An impurity is ``{id, label_zh,
    label_en, basis_zh, ends, rna_end, dimer, if_trivalent, delta_formula, delta_mono,
    delta_average}`` (the change of the whole product; a dimer's is that of two molecules). ``aliases`` are the forms the sequence reader accepts; ``backbone_aliases`` those
    that mean this residue only on its backbone (``A``, ``MeC``); ``vendor_codes`` are written
    between slashes (``/iMe-dC/``); ``style_aliases`` are forms of styles not read yet. The
    masses come from :class:`Formula`, as the target masses do; the result is static."""
    def unit(r: dict) -> dict:
        f = Formula(r["formula"])
        al = r.get("aliases") or {}
        return {"id": r["id"], "code": r["id"], "group": r["group"],
                "base_mod": bool(r.get("base_mod")), "name_zh": r["name_zh"],
                "name_en": r.get("name_en"), "label_en": r.get("label_en"),
                "formula": f.hill(), "mono": float(f.mono_mass), "average": float(f.avg_mass),
                "aliases": [a for k, v in al.items() if k not in _NOT_PLAIN_ALIASES for a in v],
                "backbone_aliases": [a for k in _BACKBONE_ALIASES for a in al.get(k) or ()],
                "vendor_codes": list(al.get("vendor_code") or ()),
                "style_aliases": {k: list(al[k]) for k in _STYLE_ALIASES if al.get(k)}}

    ends = []
    for e in oligo_library.END_GROUPS:
        net = Formula(e["net_formula"])
        al = e.get("aliases") or {}
        ends.append({"id": e["id"], "name_zh": e["name_zh"], "name_en": e.get("name_en"),
                     "ends": list(e["ends"]), "smiles": e.get("smiles"),
                     "r_formula": e.get("r_formula"), "net_formula": _signed_formula(net),
                     "net_mono": float(net.mono_mass), "net_average": float(net.avg_mass),
                     "aliases": list(al.get("symbol") or ()),
                     "vendor_codes": list(al.get("vendor_code") or ()),
                     "certainty": e.get("certainty"),
                     "impurities": [_impurity_entry(i, net) for i in
                                    oligo_library.END_GROUP_IMPURITIES.get(e["id"], ())]})
    conj = [{"id": c["id"], "name_zh": c["name_zh"], "match": c["match"],
             "trivalent": c.get("trivalent"),
             "impurities": [_impurity_entry(i, Formula()) for i in c["items"]]}
            for c in oligo_library.CONJUGATE_IMPURITIES]
    groups = []
    for c in peptide_library.CONJUGATE_GROUPS:
        d = parse_formula(c["delta"], allow_negative=True)
        groups.append({"id": c["id"], "name_zh": c["name_zh"], "name_en": c["name_en"],
                       "classes": list(c["classes"]), "note_zh": c.get("note_zh"),
                       "delta_formula": _signed_formula(d), "delta_mono": float(d.mono_mass),
                       "delta_average": float(d.avg_mass),
                       "impurities": [_impurity_entry(i, Formula())
                                      for i in c.get("items") or ()]})
    schemes = [{"id": s["id"], "name_zh": s["name_zh"], "name_en": s["name_en"],
                "note_zh": s.get("note_zh"), "default": bool(s.get("default"))}
               for s in peptide_library.SYNTHESIS_SCHEMES]
    pgs = []
    for pg in peptide_library.PROTECTING_GROUPS:
        d = parse_formula(pg["delta"], allow_negative=True)
        pgs.append({"id": pg["id"], "name_zh": pg["name_zh"], "name_en": pg["name_en"],
                    "scheme": pg["scheme"], "residues": pg["residues"],
                    "n_term": bool(pg.get("n_term")), "backbone": bool(pg.get("backbone")),
                    "default": bool(pg.get("default")), "basis_zh": pg.get("basis_zh"),
                    "delta_formula": _signed_formula(d), "delta_mono": float(d.mono_mass),
                    "delta_average": float(d.avg_mass)})
    glycans = []
    for g in glycan_library.GLYCANS:
        f = glycan_library.formula(g["id"])
        glycans.append({"id": g["id"], "name_zh": g["name_zh"], "kind": g["kind"],
                        "kind_zh": glycan_library.KINDS[g["kind"]],
                        "composition": dict(g["composition"]),
                        "formula": f.hill() if len(f) else "",
                        "mono": float(f.mono_mass), "average": float(f.avg_mass),
                        "default": bool(g["default"]), "note_zh": g.get("note_zh")})
    attachments = []
    for at in glycan_library.ATTACHMENTS:
        d = parse_formula(at["delta"] or "H0", allow_negative=True)
        attachments.append({"id": at["id"], "name_zh": at["name_zh"], "name_en": at["name_en"],
                            "delta_formula": _signed_formula(d) if len(d) else "",
                            "delta_mono": float(d.mono_mass), "delta_average": float(d.avg_mass),
                            "default": bool(at.get("default")), "note_zh": at.get("note_zh")})
    return {"residues": [unit(r) for r in oligo_library.RESIDUES],
            "spacers": [unit(r) for r in oligo_library.SPACERS],
            "end_groups": ends, "conjugates": conj, "conjugate_groups": groups,
            "synthesis_schemes": schemes, "protecting_groups": pgs,
            "glycans": glycans, "glycan_kinds": [{"id": k, "name_zh": v}
                                                 for k, v in glycan_library.KINDS.items()],
            "payload_attachments": attachments,
            "glycan_defaults": {"glycan": glycan_library.DEFAULT_GLYCAN,
                                "glycans": list(glycan_library.DEFAULT_LIST),
                                "max_dar": glycan_library.DEFAULT_MAX_DAR,
                                "max_dar_limit": glycan_library.MAX_DAR,
                                "max_sites": MAX_GLYCAN_SITES,
                                "combo_sites": MAX_COMBO_SITES},
            "small_molecule_groups": [
                {"id": g["id"], "name_zh": g["name_zh"],
                 "products": [{"label_zh": x["label_zh"],
                               "delta_formula": small_molecule_library.delta_text(x["gain"],
                                                                                  x["loss"])}
                              for x in g["products"]]}
                for g in small_molecule_library.GROUPS],
            "styles": []}


def _impurity_entry(imp: Mapping, own: Formula) -> dict:
    """A typical impurity as :func:`library` lists it (``own``: the end group's net change)."""
    if "to" in imp:
        d = _net_formula(_LIB_END[imp["to"]]) - own
    else:
        d = parse_formula(imp["delta"], allow_negative=True)
    return {"id": imp["id"], "label_zh": imp["label_zh"], "label_en": imp["label_en"],
            "basis_zh": imp.get("basis_zh"), "ends": list(imp.get("ends") or ()),
            "rna_end": bool(imp.get("rna_end")), "dimer": bool(imp.get("dimer")),
            "if_trivalent": bool(imp.get("if_trivalent")), "delta_formula": _signed_formula(d),
            "delta_mono": float(d.mono_mass), "delta_average": float(d.avg_mass)}


def _signed_formula(f: Formula) -> str:
    """A delta formula as text: gained then lost ("C2H4O-H2O")."""
    pos = Formula({k: v for k, v in f.items() if v > 0})
    neg = Formula({k: -v for k, v in f.items() if v < 0})
    return (pos.hill() if len(pos) else "") + (f"-{neg.hill()}" if len(neg) else "")


def _compute_mass(spec: Mapping, name: str | None, errors: list[str],
                  warnings: list[str]) -> dict:
    raw = spec.get("mass")
    try:
        if isinstance(raw, bool):
            raise TypeError("a bool is no mass")
        mass = float(_text(raw)) if isinstance(raw, str) else float(raw)
    except (TypeError, ValueError, OverflowError):
        mass = float("nan")
        errors.append("请输入预期质量（Da）。" if raw in (None, "") else
                      f"预期质量必须是正数（收到 {_shown(raw)!r}）。")
    if not errors and (not math.isfinite(mass) or mass <= 0):
        errors.append(f"预期质量必须是正数（收到 {_shown(raw)}）。")
    elif not errors and mass > MAX_MASS:
        errors.append(f"预期质量过大（收到 {mass:.6g} Da，最多 {MAX_MASS:,.0f} Da）。")
    mk = _text(spec.get("mass_kind")).lower()
    if mk in ("mono", "monoisotopic", "单同位素"):
        mk = "mono"
    elif mk in ("average", "avg", "平均"):
        mk = "average"
    elif not mk:
        mk = "average"
        warnings.append("未指定质量类型：按平均质量处理。")
    else:
        errors.append(f"质量类型（mass_kind）只能是 mono 或 average（收到 {_shown(spec.get('mass_kind'))!r}）。")
    if spec.get("extra_formula") not in (None, ""):
        warnings.append("预期质量不使用附加组成（extra_formula）。")
    if errors:
        return _empty_result(spec, errors, warnings)
    out = _empty_result(spec, [], warnings)
    out["ok"] = True
    out["mono_mass"] = mass if mk == "mono" else None
    out["average_mass"] = mass if mk == "average" else None
    out["details"] = {"mass_kind": mk}
    kind_zh = "单同位素质量" if mk == "mono" else "平均质量"
    title = f"{name}：" if name else ""
    out["description_zh"] = (f"{title}预期{kind_zh} {mass:.4f} Da（用户输入）；"
                             "没有组成信息，因此没有同位素分布和相关产物。")
    return out


# ---------------------------------------------------------------------------------- related
def _related_item(kind: str, label_zh: str, label_en: str, base: Formula, f: Formula) -> dict:
    """A related product; ``_f`` (its Formula) is removed before :func:`related` returns."""
    d = f - base
    return {"kind": kind, "label_zh": label_zh, "label_en": label_en,
            "delta": float(d.mono_mass), "delta_average": float(d.avg_mass),
            "formula": f.hill(), "mono_mass": float(f.mono_mass),
            "average_mass": float(f.avg_mass), "note_zh": COMPUTED_NOTE_ZH, "_f": f}


def related(target: Mapping, _formula: Formula | None = None,
            _warnings: list[str] | None = None) -> list[dict]:
    """The small, chemically certain set of products related to a computed target, each with its
    computed masses (``label_zh``, ``label_en``, ``kind``, ``delta`` and ``delta_average`` (Da,
    product less target), ``formula``, ``mono_mass``, ``average_mass``, ``note_zh``):

    * oligonucleotides with phosphorothioate linkages: one and two PS -> PO (S replaced by O);
    * oligonucleotides given by sequence: the products lacking the 5'-terminal or the 3'-terminal
      nucleotide (same end groups; the lost linkage's PS is counted where the sequence marks it),
      and, where the 5' end is a free OH, the 5'-O-acetyl of a failure sequence that was capped;
    * peptides with Met: +O (oxidation); with Asn or Gln: deamidation (+O -NH, +0.984 Da);
      the side reactions and degradation products the residues and termini allow (aspartimide
      and its piperidide on Asp, pyro-Glu on an N-terminal Gln or Glu, Trp -> kynurenine,
      dehydroalanine, the hydrolysis of a C-terminal amide, the disulfide dimer of a free thiol,
      a TFA adduct, :data:`lcmsdeconv.chem.peptide_library.SIDE_REACTIONS`);
    * peptides of at most :data:`MAX_SYNTH_RESIDUES` residues, which a solid-phase synthesis
      could have made: one residue of each kind missing (des-X, with the positions it could sit
      at where the sequence is known) or one too many (+X), the truncation sequences of the
      first three residues at either end (and the acetyl-capped ones), and each protecting
      group of the synthesis scheme (``synthesis``: Fmoc/tBu by default, Boc/Bzl, or both where
      the scheme is not known) left on a residue the target holds
      (:data:`lcmsdeconv.chem.peptide_library.PROTECTING_GROUPS`), with the groups
      ``protecting_groups`` names by id;
    * oligonucleotides with an end group other than phosphate (from the library or defined in
      the spec): the product that lost it (5'-OH or 3'-OH);
    * the typical impurities of the end groups (``oligo_library.END_GROUP_IMPURITIES``: an
      uncapped 5'-ppp for a cap, MMT left on an amino linker, the disulfide dimer of a free
      thiol, a 2',3'-cyclic phosphate on an RNA 3'-phosphate, ...) and of conjugates known by
      name (``CONJUGATE_IMPURITIES``: GalNAc lost or an acetyl group left on, a maleimide ring
      opened), kind ``end_impurity_{5|3}p_{id}``.

    Read by the token reader, an oligonucleotide's n-1 products remove the terminal residue's own
    formula and name it (``2'-OMe A``). Where an end group is given by its mass alone the target
    has one mass kind: each product then has that kind only (and no formula), with exact
    ``delta`` and ``delta_average`` where the end group stays (it cancels out). A product whose
    composition would hold a negative count is left out (noted in ``_warnings``).

    Each product carries ``basis_zh`` (why it is expected) where one is known, and
    ``isobaric_zh`` where another product or the target itself has the same mass or one within
    :data:`ISOBARIC_NEAR_DA` of it: MS1 cannot tell those apart, so the note says so and names
    them (:func:`_mark_isobaric`).

    * formula targets (a drug substance or an intermediate): the common transformations its
      formula allows and the loss of the groups ``groups`` names
      (:func:`_small_molecule_related`), unless ``transformations`` is "none".

    Mass targets have none."""
    items = _related_items(target, _formula, _warnings)
    for it in items:
        it.pop("_f", None)
    _mark_isobaric(items, target)
    return items


def _related_items(target: Mapping, _formula: Formula | None,
                   _warnings: list[str] | None) -> list[dict]:
    if not target or not target.get("ok"):
        return []
    det = target.get("details") or {}
    egs = det.get("end_groups") or {}
    if not target.get("formula") and not det.get("part_formula"):
        return []
    if _formula is not None:
        base = _formula
    else:
        base = Formula(target.get("formula") or det["part_formula"])
    kind = target.get("kind")
    out: list[dict] = _conjugate_related(base, det)
    if kind in ("oligo_sequence", "oligo_composition"):
        ps = int(det.get("ps_count") or 0)
        for k in (1, 2):
            if ps >= k:
                out.append(_related_item(
                    f"ps_to_po_{k}", f"PS→PO {k} 处（脱硫，S 换为 O）",
                    ("" if k == 1 else f"{k}x ") + "PS -> PO (desulfurization)",
                    base, base - _S_FOR_O * k))
        seq = det.get("sequence")
        n = int(det.get("n_residues") or 0)
        res = det.get("residues")
        if kind == "oligo_sequence" and isinstance(res, list) and n >= 2 \
                and det.get("ps_positions_known"):
            links = det.get("linkages") or []
            for end, r, lost_ps in (("5", res[0], links[0] == "PS"),
                                    ("3", res[-1], links[-1] == "PS")):
                f = base - Formula(r["formula"]) - (_S_FOR_O if lost_ps else Formula())
                unit = "单元" if r.get("group") == "spacer" else "核苷酸"
                lab = r.get("label_en") or r.get("code")
                out.append(_related_item(
                    f"n_minus_1_{end}p", f"{end}' 端少一个{unit}（缺 {lab}"
                    + ("，含一个 PS 连接" if lost_ps else "") + "）",
                    f"n-1 ({lab}), {end}' end", base, f))
        elif kind == "oligo_sequence" and seq and n >= 2 and det.get("ps_positions_known"):
            bb = det.get("backbone", "dna")
            table = DNA_RESIDUES if bb == "dna" else RNA_RESIDUES
            residues = [c for c in seq if c != "*"]
            if "*" in seq:
                linkages = det.get("linkages") or []
                first_ps, last_ps = linkages[0] == "PS", linkages[-1] == "PS"
            else:  # ps_count given alone: none or every linkage (ps_positions_known)
                first_ps = last_ps = ps > 0
            for end, lost, lost_ps in (("5", residues[0], first_ps), ("3", residues[-1], last_ps)):
                f = base - Formula(table[lost]) - (_S_FOR_O if lost_ps else Formula())
                rn = _residue_name(lost, bb)
                out.append(_related_item(
                    f"n_minus_1_{end}p", f"{end}' 端少一个核苷酸（缺 {rn}"
                    + ("，含一个 PS 连接" if lost_ps else "") + "）",
                    f"n-1 ({rn}), {end}' end", base, f))
        # a failure sequence is capped at the 5'-OH it stopped at (only then: an end group of its
        # own would have been added after the synthesis, so an n-1 that keeps it was not capped)
        if not egs.get("five_prime") and (det.get("five_prime") or "OH") == "OH":
            for it in [x for x in out if x["kind"] == "n_minus_1_5p"]:
                capped = _related_item("n_minus_1_5p_capped",
                                       it["label_zh"] + "，且 5'-OH 已乙酰封端（Ac-）",
                                       it["label_en"] + ", 5'-O-acetyl capped", base,
                                       it["_f"] + _ACETYL)
                capped["basis_zh"] = "合成中偶联失败后封端（capping），失败序列的 5'-OH 带乙酰基"
                out.append(capped)
        if egs or isinstance(res, list) or "phosphate" in (det.get("five_prime"),
                                                           det.get("three_prime")):
            return _related_ext(out, base, target, egs, _warnings)
    elif kind in ("peptide_sequence", "peptide_composition"):
        out += _peptide_related(base, det, _warnings)
    elif kind == "protein":
        out += _protein_related(base, det, target, _warnings)
    elif kind == "formula":
        out += _small_molecule_related(base, det)
    return out


# ------------------------------------------------------------------------- peptide impurities
#: synthesis-related products are listed for a peptide of at most this many residues: beyond it
#: a target is likely a recombinant protein, where the by-products of solid-phase synthesis do
#: not apply
MAX_SYNTH_RESIDUES = 100
#: most related products listed for one peptide target (the rest are left out with a warning)
MAX_PEPTIDE_RELATED = 150
#: residues whose deletion is listed with its positions in the sequence, at most
MAX_POSITIONS_SHOWN = 8


def _peptide_related(base: Formula, det: Mapping, warnings: list[str] | None) -> list[dict]:
    """The products expected beside a peptide target: its chemical modifications, the side
    reactions and protecting groups its residues make possible, and - for a peptide short
    enough to have been made by solid-phase synthesis - the deletion, insertion and truncation
    sequences of that synthesis. A sequence target names the positions a deletion may sit at."""
    comp = det.get("composition") or {}
    seq = str(det.get("sequence") or "")
    n = int(det.get("n_residues") or 0)
    ss = int(det.get("disulfides") or 0)
    n_term = det.get("n_term") or "H"
    c_term = det.get("c_term") or "OH"
    scheme = det.get("synthesis") or "fmoc"
    extra_pg = tuple(det.get("protecting_groups") or ())
    out: list[dict] = []
    if comp.get("M"):
        out.append(_related_item("oxidation", "氧化 +O（Met）", "oxidation", base,
                                 base + _OXIDATION))
        out[-1]["basis_zh"] = "甲硫氨酸的硫醚易氧化成亚砜"
    if comp.get("N") or comp.get("Q"):
        which = "/".join(x for x, k in (("Asn", "N"), ("Gln", "Q")) if comp.get(k))
        out.append(_related_item("deamidation", f"脱酰胺 +0.984 Da（{which}）",
                                 "deamidation", base, base + _DEAMIDATION))
        out[-1]["basis_zh"] = "Asn（尤其 Asn-Gly）与 Gln 的酰胺水解，常伴随 Asp/isoAsp 异构体"
    synth = 0 < n <= MAX_SYNTH_RESIDUES
    out += _peptide_side_reactions(base, comp, seq, n_term, c_term, ss, synth, scheme)
    if synth:
        out += _peptide_sequence_errors(base, comp, seq, ss, n_term, warnings)
        out += _peptide_protecting_groups(base, comp, n, n_term, scheme, extra_pg)
    if len(out) > MAX_PEPTIDE_RELATED:
        if warnings is not None:
            warnings.append(f"相关产物过多（{len(out)} 个），只列出前 {MAX_PEPTIDE_RELATED} 个。")
        out = out[:MAX_PEPTIDE_RELATED]
    return out


def _peptide_side_reactions(base: Formula, comp: Mapping, seq: str, n_term: str, c_term: str,
                            ss: int, synth: bool, scheme: str = "fmoc") -> list[dict]:
    """The side reactions and degradation products the target's residues and termini allow
    (:data:`lcmsdeconv.chem.peptide_library.SIDE_REACTIONS`). A reaction only one synthesis
    scheme makes is listed for that scheme (and, where the scheme is not known, for both, tagged
    with ``scheme`` so that :func:`match` can read it as evidence of one)."""
    free_thiol = comp.get("C", 0) > 2 * ss
    basic = n_term == "H" or any(comp.get(c) for c in peptide_library.BASIC_RESIDUES)
    out = []
    for sr in peptide_library.SIDE_REACTIONS:
        req = sr.get("requires") or {}
        if sr.get("synthesis") and not synth:
            continue
        if sr.get("scheme") and scheme not in (sr["scheme"], "unknown"):
            continue
        if req.get("residues") and not any(comp.get(c) for c in req["residues"]):
            continue
        if req.get("first") and (not seq or seq[0] not in req["first"]):
            continue
        if req.get("last") and (not seq or seq[-1] not in req["last"]):
            continue
        if req.get("n_term") and n_term != req["n_term"]:
            continue
        if req.get("c_term") and c_term != req["c_term"]:
            continue
        if req.get("free_thiol") and not free_thiol:
            continue
        if req.get("disulfides") and not ss:
            continue
        if req.get("basic") and not basic:
            continue
        d = parse_formula(sr["delta"], allow_negative=True)
        f = (base * 2 if sr.get("dimer") else base) + d
        label_zh = sr["label_zh"]
        if sr.get("scheme") and scheme == "unknown":
            label_zh += f"〔{peptide_library.SCHEME_NAMES[sr['scheme']]} 工艺〕"
        it = _related_item(f"side_{sr['id']}", label_zh, sr["label_en"], base, f)
        it["basis_zh"] = sr.get("basis_zh")
        if sr.get("scheme"):
            it["scheme"] = sr["scheme"]
        out.append(it)
    return out


def _peptide_sequence_errors(base: Formula, comp: Mapping, seq: str, ss: int,
                             n_term: str, warnings: list[str] | None) -> list[dict]:
    """The sequences a solid-phase synthesis leaves beside the target: one residue missing
    (des-X) or one too many (+X), and the chains that stopped growing (truncation sequences,
    capped with an acetyl where the synthesis caps)."""
    out: list[dict] = []
    skipped_cys = False
    for code in sorted(c for c in comp if comp.get(c) and c in PEPTIDE_RESIDUES):
        r = Formula(PEPTIDE_RESIDUES[code])
        name = peptide_library.residue_name(code)
        if code == "C" and ss:
            skipped_cys = True  # the partner cysteine's disulfide would open: not a simple loss
        else:
            where = ""
            if seq:
                pos = [i + 1 for i, c in enumerate(seq) if c == code]
                shown = "、".join(str(p) for p in pos[:MAX_POSITIONS_SHOWN])
                where = f"（可能位置 {shown}{'…' if len(pos) > MAX_POSITIONS_SHOWN else ''}）"
            it = _related_item(f"deletion_{code}", f"缺 1 个 {name}{where}",
                               f"deletion (-{name})", base, base - r)
            it["basis_zh"] = "偶联不完全产生的缺失序列（des-" + name + "）"
            out.append(it)
        it = _related_item(f"insertion_{code}", f"多 1 个 {name}", f"insertion (+{name})",
                           base, base + r)
        it["basis_zh"] = "同一残基重复偶联产生的插入序列"
        out.append(it)
    if skipped_cys and warnings is not None:
        warnings.append("目标含二硫键，缺 1 个 Cys 的产物未列出：其组成取决于剩下的巯基是否仍成键。")
    if not seq:
        return out
    for k in (1, 2, 3):
        # the length of the sequence as it was read, which is the residue count unless a letter
        # of it is no residue the software knows (then the products of that end are left out)
        if len(seq) - k < 2:
            break
        for end, lost in (("n", seq[:k]), ("c", seq[len(seq) - k:])):
            if len(lost) != k or any(c not in PEPTIDE_RESIDUES for c in lost):
                continue
            if ss and "C" in lost:
                continue
            f = base
            for c in lost:
                f = f - Formula(PEPTIDE_RESIDUES[c])
            names = "-".join(peptide_library.residue_name(c) for c in lost)
            side = "N" if end == "n" else "C"
            basis = "链延长不完全留下的截短序列（未封端）"
            if end == "n" and k == 2 and n_term == "H":
                basis += "；也可能来自二酮哌嗪（DKP）脱去的前两个残基"
            it = _related_item(f"truncation_{end}_{k}", f"{side} 端缺 {k} 个残基（{names}）",
                               f"{side}-terminal truncation (-{names})", base, f)
            it["basis_zh"] = basis
            out.append(it)
            if end == "n" and n_term == "H":
                it = _related_item(f"truncation_n_ac_{k}", f"N 端缺 {k} 个残基且乙酰封端（Ac-）",
                                   f"capped N-terminal truncation (-{names}, +Ac)", base,
                                   f + _ACETYL)
                it["basis_zh"] = "偶联后封端（capping）的截短序列，N 端为乙酰基"
                out.append(it)
    return out


def _peptide_protecting_groups(base: Formula, comp: Mapping, n_residues: int, n_term: str,
                               scheme: str = "fmoc",
                               extra: tuple[str, ...] = ()) -> list[dict]:
    """The protecting groups the target's residues carry during synthesis, one left on
    (:func:`lcmsdeconv.chem.peptide_library.protecting_groups`): the scheme's own groups, or
    both schemes' where the scheme is not known, plus the groups ``extra`` names by id. Each
    product carries the ``scheme`` its group belongs to, and - where the scheme is not known -
    says so in its label, so that a report (and :func:`match`) can tell the two apart."""
    out = []
    for pg in peptide_library.protecting_groups(scheme, extra):
        sites = [c for c in pg["residues"] if comp.get(c)]
        on_n_term = bool(pg.get("n_term")) and n_term == "H"
        # a backbone amide protecting group needs no particular residue, only a peptide bond
        on_backbone = bool(pg.get("backbone")) and n_residues >= 2
        if not sites and not on_n_term and not on_backbone:
            continue
        where = "、".join(x for x in (peptide_library.residue_names("".join(sites)) if sites
                                     else "", "N 端" if on_n_term else "",
                                     "主链酰胺" if on_backbone else "") if x)
        label_zh = f"{pg['name_zh']}未脱尽（{where}）"
        if scheme == "unknown" and pg["scheme"] != "any":
            label_zh += f"〔{peptide_library.SCHEME_NAMES[pg['scheme']]} 工艺〕"
        f = base + parse_formula(pg["delta"], allow_negative=True)
        it = _related_item(f"protecting_{pg['id']}", label_zh,
                           f"{pg['name_en']} not removed", base, f)
        it["basis_zh"] = pg.get("basis_zh")
        it["scheme"] = pg["scheme"]
        out.append(it)
    return out


# ------------------------------------------------------------------- protein heterogeneity
#: most glycoform combinations crossed with the payload (DAR) series
MAX_DAR_GLYCOFORMS = 6
#: most related products listed for one protein target (the rest are left out with a warning)
MAX_PROTEIN_RELATED = 300
#: C-terminal lysine and N-terminal pyroglutamate are listed on at most this many chain copies
MAX_TERMINAL_VARIANTS = 2

_LYS = Formula(PEPTIDE_RESIDUES["K"])
_HEX = Formula(glycan_library.RESIDUES["Hex"][0])


def _payload_item(base: Formula, payload: Mapping, n: int, label_zh: str, label_en: str,
                  kind: str, extra: Formula | None = None) -> dict:
    """One rung of the payload (DAR) series: the target with ``n`` payloads (and ``extra``, the
    change of a glycoform). A payload known by its mass alone gives that mass kind only."""
    extra = extra if extra is not None else Formula()
    if payload.get("formula"):
        return _related_item(kind, label_zh, label_en, base,
                             base + extra + Formula(payload["formula"]) * n)
    mk = payload["mass_kind"]
    d = payload[mk] * n + float(extra.mono_mass if mk == "mono" else extra.avg_mass)
    bm = float(base.mono_mass if mk == "mono" else base.avg_mass)
    return {"kind": kind, "label_zh": label_zh, "label_en": label_en,
            "delta": d if mk == "mono" else None,
            "delta_average": d if mk == "average" else None, "formula": None,
            "mono_mass": bm + d if mk == "mono" else None,
            "average_mass": bm + d if mk == "average" else None,
            "note_zh": COMPUTED_NOTE_ZH, "_f": None}


def _glycoform_combos(det: Mapping, warnings: list[str] | None) -> list[tuple[str, ...]]:
    """The glycoform combinations of a target's sites: every combination of the listed glycans
    where the sites are few, else the uniform ones (the same glycan at every site)."""
    sites = int(det.get("glycan_sites") or 0)
    if not sites or det.get("glycan_state") != "glycosylated":
        return []
    listed = [g for g in (det.get("glycans") or ()) if g in glycan_library.GLYCAN_BY_ID]
    if sites > MAX_COMBO_SITES:
        if warnings is not None:
            warnings.append(f"糖基化位点有 {sites} 个，组合过多：只列出每个位点糖型相同的组合"
                            f"（位点数不超过 {MAX_COMBO_SITES} 时列出全部组合）。")
        return [tuple([g] * sites) for g in listed]
    combos = glycan_library.combinations(listed, sites)
    if warnings is not None and len(combos) >= glycan_library.MAX_COMBINATIONS:
        warnings.append(f"糖型组合过多，只列出前 {glycan_library.MAX_COMBINATIONS} 组；"
                        "可减少所选糖型。")
    return combos


def _protein_related(base: Formula, det: Mapping, target: Mapping,
                     warnings: list[str] | None) -> list[dict]:
    """The forms a protein target is expected to show beside itself: its glycoforms, the payload
    (DAR) series of a conjugate, the C-terminal lysine and N-terminal pyroglutamate variants of
    its chains, glycation, deamidation and oxidation."""
    out: list[dict] = []
    chains = [c for c in (det.get("chains") or ()) if isinstance(c, Mapping)]
    sites = int(det.get("glycan_sites") or 0)
    payload = det.get("payload") if isinstance(det.get("payload"), Mapping) else None
    combos = _glycoform_combos(det, warnings)
    base_combo = tuple([det.get("glycan")] * sites) if sites and det.get("glycan") else ()
    base_glyco = glycan_library.combination_formula(base_combo) if base_combo else Formula()
    glyco_deltas: list[tuple[str, Formula]] = []
    for combo in combos:
        if combo == base_combo:
            continue
        label = glycan_library.combination_label(combo)
        d = glycan_library.combination_formula(combo) - base_glyco
        glyco_deltas.append((label, d))
        it = _related_item("glycoform", f"糖型 {label}", f"glycoform {label}", base, base + d)
        it["basis_zh"] = "N-糖基化的糖型分布（同一位点可带不同糖链，位点之间组合）"
        it["glycoform"] = label
        if payload:
            it["payload_count"] = 0
        out.append(it)
    if payload:
        n_max = int(payload.get("max_dar") or glycan_library.DEFAULT_MAX_DAR)
        main = glycan_library.combination_label(base_combo) if base_combo else None
        for n in range(1, n_max + 1):
            suffix = f"（主糖型 {main}）" if main else ""
            it = _payload_item(base, payload, n, f"DAR {n}：偶联 {n} 个载荷{suffix}",
                               f"DAR {n}", f"dar_{n}")
            it["basis_zh"] = "抗体偶联药物的载荷分布（DAR），由偶联反应的随机性产生"
            it["payload_count"] = n
            if main:
                it["glycoform"] = main
            out.append(it)
            for label, d in glyco_deltas[:MAX_DAR_GLYCOFORMS]:
                it = _payload_item(base, payload, n, f"DAR {n}，糖型 {label}",
                                   f"DAR {n}, glycoform {label}", f"dar_{n}_glycoform", d)
                it["payload_count"] = n
                it["glycoform"] = label
                out.append(it)
    # C-terminal lysine: the heavy chain is written with it, the product mostly lacks it
    lys_copies = sum(c.get("copies") or 1 for c in chains
                     if str(c.get("sequence") or "").endswith("K"))
    for k in range(1, min(lys_copies, MAX_TERMINAL_VARIANTS) + 1):
        it = _related_item(f"c_term_lys_{k}", f"C 端赖氨酸切除 {k} 处（−Lys）",
                           f"C-terminal Lys loss x{k}" if k > 1 else "C-terminal Lys loss",
                           base, base - _LYS * k)
        it["basis_zh"] = "表达过程中羧肽酶切去重链 C 端赖氨酸，常以 K0 为主"
        out.append(it)
    # N-terminal pyroglutamate: Gln loses ammonia, Glu loses water
    for first, lost, zh in (("Q", Formula("NH3"), "谷氨酰胺环化为焦谷氨酸（−NH3）"),
                            ("E", Formula("H2O"), "谷氨酸环化为焦谷氨酸（−H2O）")):
        copies = sum(c.get("copies") or 1 for c in chains
                     if str(c.get("sequence") or "").startswith(first))
        for k in range(1, min(copies, MAX_TERMINAL_VARIANTS) + 1):
            it = _related_item(f"pyroglu_{first}_{k}", f"N 端焦谷氨酸 {k} 处（{zh}）",
                               f"pyroglutamate x{k}" if k > 1 else "pyroglutamate",
                               base, base - lost * k)
            it["basis_zh"] = "N 端 Gln/Glu 自发环化，常在表达与贮存过程中产生"
            out.append(it)
    for k in (1, 2):
        it = _related_item(f"glycation_{k}", f"糖化 {k} 处（+Hex，赖氨酸的美拉德加成）",
                           f"glycation (+Hex) x{k}" if k > 1 else "glycation (+Hex)",
                           base, base + _HEX * k)
        it["basis_zh"] = "培养基中的还原糖与赖氨酸加成（糖化），与糖基化不同"
        out.append(it)
    for k in (1, 2):
        it = _related_item(f"deamidation_{k}", f"脱酰胺 {k} 处（+0.98 Da）",
                           f"deamidation x{k}" if k > 1 else "deamidation",
                           base, base + _DEAMIDATION * k)
        it["basis_zh"] = "Asn/Gln 水解为 Asp/Glu，碱性条件与贮存过程中常见"
        out.append(it)
    has_met = any((c.get("composition") or {}).get("M") for c in chains)
    if has_met:
        it = _related_item("oxidation_1", "氧化 1 处（+O，甲硫氨酸亚砜）", "oxidation (+O)",
                           base, base + _OXIDATION)
        it["basis_zh"] = "Met 氧化为亚砜，光照与氧化性杂质下常见"
        out.append(it)
    if len(out) > MAX_PROTEIN_RELATED:
        if warnings is not None:
            warnings.append(f"相关产物过多（{len(out)} 条），只列出前 {MAX_PROTEIN_RELATED} 条。")
        out = out[:MAX_PROTEIN_RELATED]
    return out


# ------------------------------------------------------------------------------ isobaric notes
#: related products whose masses differ by less than this (Da) cannot be told apart by MS1
ISOBARIC_SAME_DA = 5e-4
#: ... and by less than this are close enough to be confused at the usual match tolerances
ISOBARIC_NEAR_DA = 0.05
#: at most this many names are listed in one isobaric note
MAX_ISOBARIC_SHOWN = 3


def _iso_mass(item: Mapping) -> tuple[float | None, str]:
    """The mass two related products are compared on: the monoisotopic one where it is known."""
    m = item.get("mono_mass")
    if m is not None:
        return float(m), "mono"
    m = item.get("average_mass")
    return (float(m), "average") if m is not None else (None, "mono")


def _mark_isobaric(items: list[dict], target: Mapping) -> None:
    """Note on each related product the others it cannot be told apart from (``isobaric_zh``):
    the same mass (MS1 cannot separate them at all) or a mass close enough to fall within the
    usual match tolerance. The target itself counts as one of them."""
    refs = [("目标分子", *_iso_mass(target))]
    refs += [(it.get("label_zh") or "", *_iso_mass(it)) for it in items]
    for i, it in enumerate(items):
        m, kind = _iso_mass(it)
        if m is None:
            continue
        same: list[str] = []
        near: list[tuple[float, str]] = []
        for j, (label, om, okind) in enumerate(refs):
            if j == i + 1 or om is None or okind != kind:
                continue
            d = abs(m - om)
            if d <= ISOBARIC_SAME_DA:
                same.append(label)
            elif d <= ISOBARIC_NEAR_DA:
                near.append((d, label))
        notes = []
        if same:
            shown = "、".join(f"「{x}」" for x in same[:MAX_ISOBARIC_SHOWN])
            more = "等" if len(same) > MAX_ISOBARIC_SHOWN else ""
            notes.append(f"与{shown}{more}质量相同，MS1 无法区分（需二级质谱或色谱分离）")
        for d, label in sorted(near)[:MAX_ISOBARIC_SHOWN]:
            notes.append(f"与「{label}」质量接近（相差 {d * 1000:.1f} mDa，{d / m * 1e6:.1f} ppm）")
        if notes:
            it["isobaric_zh"] = "；".join(notes)


def _net_formula(group: Mapping) -> Formula:
    t = group.get("net_formula")
    return Formula() if t in (None, "", "0") else parse_formula(t, allow_negative=True)


def _related_ext(items: list[dict], base: Formula, target: Mapping, egs: Mapping,
                 warnings: list[str] | None) -> list[dict]:
    """The related products of an oligonucleotide with end groups or read by the token reader:
    ``items`` (computed on ``base``) plus the products that lost an end group and the end
    groups' typical impurities; products with a negative count are left out; for an end group
    given by its mass alone, each product's masses are completed (one kind, no formula)."""
    mo = {k: g for k, g in egs.items() if isinstance(g, Mapping) and g.get("mass_only")}
    lost: dict[int, str] = {}
    copies: dict[int, int] = {}  # a dimer holds the target twice
    for end, key in (("5", "five_prime"), ("3", "three_prime")):
        g = egs.get(key)
        if not isinstance(g, Mapping) or g.get("source") == "builtin" or g.get("id") == "phosphate":
            continue
        name = g["name"] if g.get("source") == "user" else _end_label(("library", g["id"]))
        f = base if g.get("mass_only") else base - _net_formula(g)
        if not g.get("mass_only") and f == base:
            continue
        lost[len(items)] = key
        items.append(_related_item(f"end_group_lost_{end}p", f"缺 {end}' 端基 {name}（{end}'-OH）",
                                   f"{end}' end group {name} lost", base, f))
    det = target.get("details") or {}
    for end, key in (("5", "five_prime"), ("3", "three_prime")):
        for imp, name_zh, name_en, f in _end_impurities(base, det, egs, end, key):
            if imp.get("dimer"):
                copies[len(items)] = 2
            items.append(_related_item(f"end_impurity_{end}p_{imp['id']}",
                                       f"{end}' 端 {name_zh}：{imp['label_zh']}",
                                       f"{end}' {name_en}: {imp['label_en']}", base, f))
            items[-1]["basis_zh"] = imp.get("basis_zh")
    out = []
    for i, it in enumerate(items):
        if any(v < 0 for _el, v in it["_f"].items()):
            if warnings is not None:
                warnings.append(f"相关产物 '{it['label_zh']}' 的组成出现负数，未列出。")
            continue
        if mo:
            mk = next(iter(mo.values()))["mass_kind"]
            key = "net_mono" if mk == "mono" else "net_average"
            total = sum(float(g[key]) for g in mo.values())
            kept = total - (float(mo[lost[i]][key]) if lost.get(i) in mo else 0.0)
            mass_key = "mono_mass" if mk == "mono" else "average_mass"
            t_mass = target.get(mass_key)
            p_mass = it[mass_key] + kept * copies.get(i, 1)
            if lost.get(i) in mo:  # the end group given by mass is lost
                if kept:  # the other end's group is given by mass too
                    it.update(formula=None, mono_mass=None, average_mass=None)
                    it[mass_key] = p_mass
                d = p_mass - t_mass
                it["delta"] = d if mk == "mono" else None
                it["delta_average"] = d if mk == "average" else None
            else:  # one mass kind: the change of the other kind would sit beside no mass
                it.update(formula=None, mono_mass=None, average_mass=None)
                it[mass_key] = p_mass
                it["delta_average" if mk == "mono" else "delta"] = None
                if copies.get(i, 1) != 1:  # a dimer holds the end groups given by mass twice
                    it["delta" if mk == "mono" else "delta_average"] += kept * (copies[i] - 1)
        out.append(it)
    return out


def _rna_3_end(det: Mapping) -> bool:
    """Whether the 3'-terminal residue has a 2'-OH (an RNA residue)."""
    res = det.get("residues")
    if isinstance(res, list) and res:
        return isinstance(res[-1], Mapping) and res[-1].get("group") == "rna"
    return det.get("backbone") == "rna"


def _end_impurities(base: Formula, det: Mapping, egs: Mapping, end: str,
                    key: str) -> list[tuple[dict, str, str, Formula]]:
    """The typical impurities of the end group at one end: ``(entry, name_zh, name_en,
    formula)``, from the library entry the end group is (or whose structure a user definition
    has) and from the conjugate names a user end group matches."""
    g = egs.get(key)
    g = g if isinstance(g, Mapping) else None
    eid = g.get("id") if g else ("phosphate" if det.get(key) == "phosphate" else None)
    user = g is not None and g.get("source") == "user"
    if user:
        name_zh = name_en = str(g.get("name"))
    elif eid == "phosphate":
        name_zh, name_en = "磷酸", "phosphate"
    elif eid in _LIB_END:
        name_zh = name_en = _end_label(("library", eid))
    else:
        return []
    out = []
    lib_items = oligo_library.END_GROUP_IMPURITIES.get(eid, ()) if eid else ()
    if lib_items and not (g is not None and g.get("mass_only")):
        own = _net_formula(g) if g is not None else _HPO3
        for imp in lib_items:
            if imp.get("ends") and f"{end}'" not in imp["ends"]:
                continue
            if imp.get("rna_end") and (end != "3" or not _rna_3_end(det)):
                continue
            if "to" in imp:
                f = base - own + _net_formula(_LIB_END[imp["to"]])
            else:
                f = (base * 2 if imp.get("dimer") else base) + parse_formula(imp["delta"],
                                                                             allow_negative=True)
            out.append((imp, name_zh, name_en, f))
    if user:
        name = str(g.get("name") or "")
        for conj in oligo_library.CONJUGATE_IMPURITIES:
            if not re.search(conj["match"], name, re.I):
                continue
            tri = bool(conj.get("trivalent") and re.search(conj["trivalent"], name, re.I))
            for imp in conj["items"]:
                if imp.get("if_trivalent") and not tri:
                    continue
                out.append((imp, name_zh, name_en,
                            base + parse_formula(imp["delta"], allow_negative=True)))
    return out


# ---------------------------------------------------------------------------------- match
def _tolerance(mass: float, basis: str, tol_da: float | None, tol_ppm: float | None) -> float:
    if tol_da is None and tol_ppm is None:
        if basis == "mono":
            return abs(mass) * DEFAULT_TOL_MONO_PPM * 1e-6
        return max(DEFAULT_TOL_AVERAGE_DA, abs(mass) * DEFAULT_TOL_AVERAGE_PPM * 1e-6)
    return max(float(tol_da or 0.0), abs(mass) * float(tol_ppm or 0.0) * 1e-6)


def _num(v) -> float | None:
    if isinstance(v, bool):
        return None
    try:
        x = float(v)
    except (TypeError, ValueError, OverflowError):
        return None
    return x if math.isfinite(x) and x > 0 else None


def _tol_value(v, what: str, notes: list[str]) -> float | None:
    """A tolerance given to :func:`match` (None: not given); a bad one is noted and dropped."""
    if v is None:
        return None
    try:
        x = float(v)
    except (TypeError, ValueError, OverflowError):
        x = float("nan")
    if isinstance(v, bool) or not math.isfinite(x) or x < 0:
        notes.append(f"容差 {what} 必须是不小于 0 的数（收到 {v!r}），已忽略。")
        return None
    return x


def _species_masses(sp: Mapping) -> tuple[float | None, float | None]:
    """A species' monoisotopic and average masses (either may be None)."""
    mt = sp.get("mass_type")
    mono = _num(sp.get("mass_mono"))
    avg = _num(sp.get("mass_average"))
    mass = _num(sp.get("mass"))
    if mono is None and mt == "mono":
        mono = mass
    if avg is None and mt != "mono":
        avg = mass
    return mono, avg


def _species_list(species) -> list[tuple[object, Mapping]]:
    if species is None:
        return []
    if isinstance(species, Mapping):
        items = []
        for k, v in species.items():
            if isinstance(v, Mapping):
                sid = v.get("id", k)
                items.append((sid, v))
        return items
    try:
        return [(sp.get("id"), sp) for sp in species if isinstance(sp, Mapping)]
    except TypeError:  # not iterable
        return []


def _amount(sp: Mapping) -> tuple[float | None, str]:
    """How much of a species there is, for the weighted averages: its peak area where the
    species table has one, else its share of the total."""
    a = _num(sp.get("area_all_forms"))
    if a is None:
        a = _num(sp.get("area"))
    if a is not None and a > 0:
        return a, "area"
    p = _num(sp.get("percent"))
    if p is not None and p > 0:
        return p, "percent"
    return None, "count"


_AMOUNT_ZH = {"area": "峰面积", "percent": "占比", "count": "物种个数（没有峰面积可用）"}


def _by_reference(tgt: Mapping, matches: list[dict], amounts: Mapping, field: str,
                  base) -> tuple[list[tuple[object, float]], str, float]:
    """The matched species grouped by one field of the reference they matched (``payload_count``
    or ``glycoform``), with the amount of each group: ``(groups, basis, total)``. The target
    itself counts as ``base``: no payload, the main glycoform."""
    related = tgt.get("related") or []
    got: dict[object, float] = {}
    kinds: set[str] = set()
    total = 0.0
    for m in matches:
        idx = m.get("related_index")
        if idx is None:
            value = base
        else:
            r = related[idx] if 0 <= idx < len(related) else {}
            if field not in r:
                continue
            value = r[field]
        if value is None:
            continue
        a, kind = amounts.get(m.get("species_id"), (None, "count"))
        if a is None:
            a, kind = 1.0, "count"
        kinds.add(kind)
        got[value] = got.get(value, 0.0) + a
        total += a
    # amounts of two kinds cannot be added up: the weaker basis then counts the species
    basis = "count" if "count" in kinds or len(kinds) > 1 else kinds.pop() if kinds else "count"
    if basis == "count":
        got = {k: 0.0 for k in got}
        total = 0.0
        for m in matches:
            idx = m.get("related_index")
            r = related[idx] if idx is not None and 0 <= idx < len(related) else {}
            value = base if idx is None else r.get(field)
            if value is None or (idx is not None and field not in r):
                continue
            got[value] = got.get(value, 0.0) + 1.0
            total += 1.0
    return sorted(got.items(), key=lambda kv: (kv[0] is None, kv[0])), basis, total


def _dar_summary(tgt: Mapping, matches: list[dict], amounts: Mapping) -> dict | None:
    """The payload distribution of a conjugate and its average (DAR): the share of the matched
    species at each payload count, weighted by their peak areas. The whole molecule's DAR is
    this value for an intact conjugate; for a reduced one it is the sum over the chains
    (2 x light + 2 x heavy for an IgG), which the report leaves to the user."""
    payload = ((tgt.get("details") or {}).get("payload")) or None
    if not payload or not matches:
        return None
    groups, basis, total = _by_reference(tgt, matches, amounts, "payload_count", 0)
    if not groups or total <= 0:
        return None
    dist = [{"n": int(n), "amount": float(a), "percent": float(a / total * 100.0)}
            for n, a in groups]
    average = sum(d["n"] * d["amount"] for d in dist) / total
    return {"average": float(average), "distribution": dist, "basis": basis,
            "max_dar": int(payload.get("max_dar") or 0),
            "basis_zh": f"按匹配物种的{_AMOUNT_ZH[basis]}加权（{len(dist)} 种载荷数）；"
                        "仅统计容差内匹配上的物种，未匹配的信号不计入"}


def _glycoform_summary(tgt: Mapping, matches: list[dict], amounts: Mapping) -> dict | None:
    """The glycoform distribution: the share of the matched species at each glycoform (or pair
    of glycoforms), weighted by their peak areas."""
    det = tgt.get("details") or {}
    if not det.get("glycan") or not matches:
        return None
    sites = int(det.get("glycan_sites") or 0)
    main = glycan_library.combination_label([det["glycan"]] * sites) if sites else None
    groups, basis, total = _by_reference(tgt, matches, amounts, "glycoform", main)
    if len(groups) < 1 or total <= 0:
        return None
    dist = [{"label": str(g), "amount": float(a), "percent": float(a / total * 100.0)}
            for g, a in groups]
    dist.sort(key=lambda d: -d["percent"])
    return {"distribution": dist, "basis": basis,
            "basis_zh": f"按匹配物种的{_AMOUNT_ZH[basis]}加权；同质量的糖型组合"
                        "（例如 G0F/G2F 与 G1F/G1F）无法区分，按列在前的一组计"}


def _isotope_offset(d_mono: float, tol: float) -> int | None:
    """The isotope step k (:data:`ISOTOPE_OFFSETS`) whose k x 13C spacing a monoisotopic mass
    difference is within ``tol`` of, or None."""
    for k in ISOTOPE_OFFSETS:
        if abs(d_mono - k * ISOTOPE_STEP) <= tol:
            return k
    return None


def match(target_result: Mapping, species, tol_da: float | None = None,
          tol_ppm: float | None = None) -> dict:
    """Species matching a target and its related products (MatchResult).

    ``target_result`` is a :func:`compute` result (a spec is computed first); ``species`` the
    bundle's species (a mapping of id to species dict, or a list), each with ``id``, ``name``,
    ``mass``, ``mass_type``, ``mass_mono`` and ``mass_average``.

    Masses are compared like with like. Where the species and the reference (the target or a
    related product) both have a monoisotopic mass, those are compared. Average masses are
    compared where that is not possible (the species has no monoisotopic mass, or the target is
    a ``mass`` of the average kind), and, as a fallback, where the species' monoisotopic mass
    lies a whole number of isotope steps from the reference's (k x 1.00336 Da, k = +-1, +-2:
    a misassigned monoisotopic peak; the hit carries ``isotope_offset`` k). A monoisotopic
    mass that rules a reference out otherwise is final. A ``mass`` target of the monoisotopic
    kind has no average mass: species without a monoisotopic mass are then not compared.
    Tolerances: 20 ppm for monoisotopic masses and max(0.5 Da, 50 ppm) for average masses by
    default; ``tol_da`` and/or ``tol_ppm`` replace both with max(tol_da, tol_ppm x mass).

    Each species is listed once, under the reference it fits best: a direct monoisotopic
    agreement before an average one, then the smallest difference in ppm. The other references
    within tolerance are kept in the hit's ``alternatives``; so a species that is exactly a
    related product on its monoisotopic mass is labelled as that product, even where its
    average mass is also within the (wider) tolerance of the target.

    Returns ``{target, matches, best, tolerance, notes_zh}``: ``matches`` lists, per species,
    ``species_id``, ``species_name``, ``label_zh`` ("目标分子" or the related product's label),
    ``label_en``, ``related_index`` (None for the target itself), ``delta_da`` and ``delta_ppm``
    (species less theoretical), ``basis`` ("mono" or "average"), ``isotope_offset`` (None, or
    the k of an average fallback), ``species_mass``, ``theoretical_mass``, ``tolerance_da`` and
    ``alternatives`` (the same fields but the species', for the other references within
    tolerance); the target's matches first, closest first. ``best`` is the species id of the
    closest of the species listed under the target itself (by ppm), or None.

    A peptide target whose synthesis scheme is not known (``synthesis`` "unknown") also gets
    ``scheme_guess`` (:func:`_scheme_guess`): which scheme the matched impurities point to and
    the products that say so; its note is added to ``notes_zh``.
    """
    notes: list[str] = []
    tol_da = _tol_value(tol_da, "tol_da", notes)
    tol_ppm = _tol_value(tol_ppm, "tol_ppm", notes)
    if isinstance(target_result, Mapping) and "ok" not in target_result and "kind" in target_result:
        target_result = compute(target_result)
    tgt = dict(target_result) if isinstance(target_result, Mapping) else _empty_result(
        None, ["样品信息格式不正确。"], [])
    tol_info = ({"mono_ppm": DEFAULT_TOL_MONO_PPM, "average_da": DEFAULT_TOL_AVERAGE_DA,
                 "average_ppm": DEFAULT_TOL_AVERAGE_PPM}
                if tol_da is None and tol_ppm is None else {"da": tol_da, "ppm": tol_ppm})
    out = {"target": tgt, "matches": [], "best": None, "tolerance": tol_info, "notes_zh": notes}
    if not tgt.get("ok"):
        notes.append("样品信息有误，未比对。")
        return out
    refs = [(None, "目标分子", "target", _num(tgt.get("mono_mass")),
             _num(tgt.get("average_mass")))]
    for i, r in enumerate(tgt.get("related") or []):
        if isinstance(r, Mapping):
            refs.append((i, r.get("label_zh", ""), r.get("label_en", ""), _num(r.get("mono_mass")),
                         _num(r.get("average_mass"))))
    skipped = 0
    shadowed = 0
    matches: list[dict] = []
    amounts: dict = {}
    for sid, sp in _species_list(species):
        s_mono, s_avg = _species_masses(sp)
        amounts[sid] = _amount(sp)
        compared = False
        direct: list[dict] = []
        fallback: list[dict] = []
        for idx, label_zh, label_en, t_mono, t_avg in refs:
            k = None
            if s_mono is not None and t_mono is not None:
                compared = True
                tol = _tolerance(t_mono, "mono", tol_da, tol_ppm)
                d = s_mono - t_mono
                if abs(d) <= tol:
                    direct.append(_hit(sid, sp, idx, label_zh, label_en, "mono", s_mono, t_mono,
                                       tol, None))
                    continue
                k = _isotope_offset(d, tol)
                if k is None:  # the monoisotopic mass rules this reference out
                    continue
            if s_avg is not None and t_avg is not None:
                compared = True
                tol = _tolerance(t_avg, "average", tol_da, tol_ppm)
                if abs(s_avg - t_avg) <= tol:
                    fallback.append(_hit(sid, sp, idx, label_zh, label_en, "average", s_avg,
                                         t_avg, tol, k))
        if not compared:
            skipped += 1
        hits = (sorted(direct, key=_closeness) + sorted(fallback, key=_closeness))
        if not hits:
            continue
        primary = hits[0]
        primary["alternatives"] = [
            {key: h[key] for key in ("label_zh", "label_en", "related_index", "delta_da",
                                     "delta_ppm", "basis", "isotope_offset",
                                     "theoretical_mass", "tolerance_da")}
            for h in hits[1:]]
        if primary["related_index"] is not None and any(
                h["related_index"] is None for h in hits[1:]):
            shadowed += 1
        matches.append(primary)
    matches.sort(key=lambda m: (m["related_index"] is not None,
                                m["related_index"] if m["related_index"] is not None else -1,
                                abs(m["delta_ppm"])))
    out["matches"] = matches
    own = [m for m in matches if m["related_index"] is None]
    if own:
        out["best"] = min(own, key=_closeness)["species_id"]
    else:
        notes.append("容差内没有与目标分子相符的物种。")
    if shadowed:
        notes.append(f"{shadowed} 个物种也在目标分子的容差内，但与某个相关产物更相符（单同位素质量"
                     "直接相符，或差值更小），按该相关产物标注；目标分子列在其备选"
                     "（alternatives）中。")
    if skipped:
        notes.append(f"{skipped} 个物种没有可比的质量类型（例如目标只给了单同位素质量，"
                     "而该物种只有平均质量），未比对。")
    guess = _scheme_guess(tgt, matches)
    if guess is not None:
        out["scheme_guess"] = guess
        notes.append(guess["note_zh"])
    dar = _dar_summary(tgt, matches, amounts)
    if dar is not None:
        out["dar"] = dar
        notes.append(f"载荷分布（DAR）：平均 {dar['average']:.2f}（{dar['basis_zh']}）。")
    glyco = _glycoform_summary(tgt, matches, amounts)
    if glyco is not None:
        out["glycoforms"] = glyco
        top = glyco["distribution"][0]
        notes.append(f"糖型分布：以 {top['label']} 为主（{top['percent']:.1f}%，"
                     f"{glyco['basis_zh']}）。")
    return out


#: at most this many matched products are named per scheme in the guess's note
MAX_SCHEME_EVIDENCE = 3


def _scheme_guess(tgt: Mapping, matches: list[dict]) -> dict | None:
    """Which synthesis scheme the matched impurities point to, for a peptide target whose
    scheme is not known (``synthesis`` "unknown"); None for every other target.

    Only the products one scheme alone makes count as evidence: a protecting group of that
    scheme left on, or a side reaction only its chemistry allows. A species that fits products
    of both schemes equally well (the same mass, as Mob and Bom have) is evidence of neither and
    is listed under ``ambiguous``. Returns ``{scheme, scheme_zh, evidence, ambiguous, note_zh}``:
    ``scheme`` is the id of the scheme with the most evidence, or None where there is none or
    both have as much; ``evidence`` maps each scheme id to the labels of its matched products.
    The guess rests on masses alone, so it is a hint for the person reading the report."""
    det = tgt.get("details") or {}
    if (det.get("synthesis") or "") != "unknown":
        return None
    related = tgt.get("related") or []

    def scheme_of(idx) -> str | None:
        if idx is None or not isinstance(idx, int) or not 0 <= idx < len(related):
            return None
        r = related[idx]
        return r.get("scheme") if isinstance(r, Mapping) else None

    evidence: dict[str, list[str]] = {s["id"]: [] for s in peptide_library.SYNTHESIS_SCHEMES
                                      if s["id"] != "unknown"}
    ambiguous: list[str] = []
    for m in matches:
        s = scheme_of(m.get("related_index"))
        if s is None or s not in evidence:
            continue
        others = {scheme_of(a.get("related_index")) for a in m.get("alternatives") or []}
        others = {o for o in others if o in evidence}
        if others - {s}:  # another scheme's product has the same mass: tells them apart no more
            ambiguous.append(m.get("label_zh") or "")
            continue
        evidence[s].append(m.get("label_zh") or "")
    ranked = sorted(evidence.items(), key=lambda kv: -len(kv[1]))
    best = ranked[0][0] if ranked and ranked[0][1] else None
    if best is not None and len(ranked) > 1 and len(ranked[1][1]) == len(ranked[0][1]):
        best = None
    names = peptide_library.SCHEME_NAMES

    def listing(ids) -> str:
        # the scheme is named once, so the label's own scheme tag is dropped from the note
        out = []
        for i in ids:
            labels = [re.sub(r"〔[^〕]*〕", "", x) for x in evidence[i][:MAX_SCHEME_EVIDENCE]]
            more = (f"等 {len(evidence[i])} 个" if len(evidence[i]) > MAX_SCHEME_EVIDENCE else "")
            if labels:
                out.append(f"{names[i]}：{'、'.join(labels)}{more}")
        return "；".join(out)

    hit = [i for i, labels in evidence.items() if labels]
    if best is not None:
        note = (f"合成工艺推测为 {names[best]}：命中了该工艺特有的杂质（{listing([best])}）"
                + ("；另一工艺的特征杂质也有命中（" + listing([i for i in hit if i != best]) + "）"
                   if len(hit) > 1 else "")
                + "。推测只基于质量，必要时需二级质谱或与已知工艺样品对照确认。")
    elif hit:
        note = (f"两种工艺的特征杂质命中数相同（{listing(hit)}），无法判断合成工艺。")
    else:
        note = "未命中任何工艺特有的保护基或副产物，无法判断合成工艺。"
    if ambiguous:
        note += f"（{len(ambiguous)} 个物种同时符合两种工艺的产物，未计入依据。）"
    return {"scheme": best, "scheme_zh": names[best] if best else None, "evidence": evidence,
            "ambiguous": ambiguous, "note_zh": note}


def _closeness(h: Mapping) -> float:
    return abs(h["delta_ppm"])


def _hit(sid, sp: Mapping, idx, label_zh: str, label_en: str, basis: str, s_m: float,
         t_m: float, tol: float, k: int | None) -> dict:
    d = s_m - t_m
    return {"species_id": sid, "species_name": str(sp.get("name") or ""), "label_zh": label_zh,
            "label_en": label_en, "related_index": idx, "delta_da": float(d),
            "delta_ppm": float(d / t_m * 1e6), "basis": basis, "isotope_offset": k,
            "species_mass": float(s_m), "theoretical_mass": float(t_m),
            "tolerance_da": float(tol)}
