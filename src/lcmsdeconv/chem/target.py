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
  phosphorothioate linkage replaces one non-bridging O by S.
* Peptides are the residues of :data:`lcmsdeconv.synth.compounds.AA_FORMULA` (and
  selenocysteine U, pyrrolysine as Pyl) plus H2O (free acid) or NH3 (C-terminal amide); an
  N-terminal acetyl adds C2H2O, a disulfide removes H2. Sequences are one-letter or three-letter
  codes (:func:`_peptide_sequence_text`); a notation that could be read two ways is an error.
* ``extra_formula`` adds a composition (negative counts allowed) to any composition kind: a
  conjugate, a protecting group or a modification the sequence notation does not carry.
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
from .elements import ISOTOPES, lightest_mass
from .formula import Formula
from .isotopes import isotope_pattern

KINDS = ("formula", "oligo_sequence", "oligo_composition", "peptide_sequence",
         "peptide_composition", "mass")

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
_KIND_ZH = {"formula": "分子式", "oligo_sequence": "核酸序列", "oligo_composition": "核酸碱基组成",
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


def _oligo(spec: Mapping, errors: list[str], warnings: list[str]) -> tuple[Formula, dict, str]:
    """An oligonucleotide's composition, its details and its description."""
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
    if errors:
        return Formula(), {}, ""
    f = peptide_composition_formula(counts, n_term, c_term, ss)
    n = sum(counts.values())
    details = {"n_residues": n, "n_term": n_term, "c_term": c_term, "disulfides": ss,
               "composition": {k: counts[k] for k in sorted(counts)}}
    if kind == "peptide_sequence":
        details["sequence"] = "".join(residues)
    src = "序列给定" if kind == "peptide_sequence" else "按氨基酸组成"
    desc = (f"多肽，{n} 个残基（{src}），{_N_TERM_ZH[n_term]}，{_C_TERM_ZH[c_term]}，"
            f"二硫键 {ss} 个")
    return f, details, desc


def compute(spec: Mapping) -> dict:
    """The theoretical values of a target (TargetResult): ``ok``, ``errors_zh``, ``formula``
    (Hill), ``mono_mass``, ``average_mass``, ``most_abundant_mass``, ``pattern`` ({mass,
    abundance}: isotopologue centroid masses and abundances relative to the most abundant = 1,
    the peaks above :data:`PATTERN_THRESHOLD` of it), ``description_zh`` and ``related``
    (:func:`related`); also ``warnings_zh``, ``kind``, ``name``, ``details`` (the parsed spec:
    residue counts, linkages, termini) and ``note_zh``. A spec that cannot be computed gives
    ``ok`` False with the reasons in ``errors_zh`` and None masses; so does a composition larger
    than :data:`MAX_ATOMS` atoms or :data:`MAX_MASS` Da (its isotope pattern would take too
    long). It never raises: an unforeseen failure is reported the same way, with the
    original message. JSON-able throughout."""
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
    elif kind.startswith("oligo"):
        f, details, desc = _oligo(spec, errors, warnings)
    else:
        f, details, desc = _peptide(spec, errors, warnings)
    if not errors:
        f = _apply_extra(f, extra, errors)
    if not errors and not len(f):
        errors.append("组成为空。")
    if not errors:
        errors.extend(_size_errors(f))
    if errors:
        return _empty_result(spec, errors, warnings)
    out = _empty_result(spec, [], warnings)
    out.update(_masses(f))
    out["ok"] = True
    if extra is not None:
        details["extra_formula"] = _signed_formula(extra)
        desc += f"，另加组成 {_signed_formula(extra)}"
    out["details"] = details
    title = f"{name}：" if name else ""
    out["description_zh"] = (f"{title}{desc}；分子式 {out['formula']}，单同位素质量 "
                             f"{out['mono_mass']:.4f} Da，平均质量 {out['average_mass']:.2f} Da"
                             f"（{COMPUTED_NOTE_ZH}）")
    out["related"] = related(out, _formula=f)
    return out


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
    d = f - base
    return {"kind": kind, "label_zh": label_zh, "label_en": label_en,
            "delta": float(d.mono_mass), "delta_average": float(d.avg_mass),
            "formula": f.hill(), "mono_mass": float(f.mono_mass),
            "average_mass": float(f.avg_mass), "note_zh": COMPUTED_NOTE_ZH}


def related(target: Mapping, _formula: Formula | None = None) -> list[dict]:
    """The small, chemically certain set of products related to a computed target, each with its
    computed masses (``label_zh``, ``label_en``, ``kind``, ``delta`` and ``delta_average`` (Da,
    product less target), ``formula``, ``mono_mass``, ``average_mass``, ``note_zh``):

    * oligonucleotides with phosphorothioate linkages: one and two PS -> PO (S replaced by O);
    * oligonucleotides given by sequence: the products lacking the 5'-terminal or the 3'-terminal
      nucleotide (same end groups; the lost linkage's PS is counted where the sequence marks it);
    * peptides with Met: +O (oxidation); with Asn or Gln: deamidation (+O -NH, +0.984 Da).

    Formula and mass targets have none."""
    if not target or not target.get("ok") or not target.get("formula"):
        return []
    base = _formula if _formula is not None else Formula(target["formula"])
    kind = target.get("kind")
    det = target.get("details") or {}
    out: list[dict] = []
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
        if kind == "oligo_sequence" and seq and n >= 2 and det.get("ps_positions_known"):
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
    elif kind in ("peptide_sequence", "peptide_composition"):
        comp = det.get("composition") or {}
        if comp.get("M"):
            out.append(_related_item("oxidation", "氧化 +O（Met）", "oxidation", base,
                                     base + _OXIDATION))
        if comp.get("N") or comp.get("Q"):
            which = "/".join(x for x, k in (("Asn", "N"), ("Gln", "Q")) if comp.get(k))
            out.append(_related_item("deamidation", f"脱酰胺 +0.984 Da（{which}）",
                                     "deamidation", base, base + _DEAMIDATION))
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
    for sid, sp in _species_list(species):
        s_mono, s_avg = _species_masses(sp)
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
    return out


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
