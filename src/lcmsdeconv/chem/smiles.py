"""A SMILES subset that gives an elemental composition (end groups of oligonucleotides).

Pure Python (no toolkit): the browser version runs it in the same worker as the rest of the
package. It reads what an end group typed or pasted by a person needs:

* atoms of the organic subset (``B C N O P S F Cl Br I``) with their default valences, the
  aromatic forms ``b c n o p s``, bracket atoms ``[isotope? symbol chirality? H? charge?
  class?]`` and the attachment point ``*`` (also ``[*]``, ``[1*]``, ``[*:1]``);
* bonds ``- = # $ : / \\`` (``/`` and ``\\`` count as single bonds), branches, ring closures
  ``1``-``9`` and ``%10``-``%99``, and dots between parts;
* stereo marks and atom classes are checked for syntax and otherwise ignored.

Implicit hydrogens follow the organic-subset valences (B 3; C 4; N 3, 5; O 2; P 3, 5;
S 2, 4, 6; halogens 1). Valences are checked more strictly than the plain OpenSMILES rule (a
carbon with five bonds is an error, not a carbon with no hydrogen), and an aromatic system must
be expressible with alternating single and double bonds (a perfect matching of the atoms that
need a double bond: a pyrrole-type nitrogen must be written ``[nH]``). An aromatic atom takes no
triple bond and no more bonds than its highest valence. A charged bracket atom has the valences
of the element its charge makes it isoelectronic with (``[N+]`` as C, ``[O-]`` as F); a charge
that moves it out of its row of the table leaves the one valence of that group (``[C+2]`` 2,
``[O-2]`` and ``[F-]`` 0, ``[N+5]`` 0). ``[2H]`` is read as D (the
package's pseudo-element); any other isotope label is refused, because a :class:`Formula` cannot
hold it.

Hard limits keep any input fast: :data:`MAX_LEN` characters, :data:`MAX_ATOMS` atoms,
:data:`MAX_DEPTH` nested branches and :data:`MAX_PI` atoms in the alternating-bond test.

Every error is a :class:`SmilesError` with a code, the 1-based character position (after NFKC
normalization and stripping; None where no single character applies) and a Chinese message.
"""

from __future__ import annotations

import unicodedata

from .elements import ISOTOPES
from .formula import Formula

#: every element symbol (a bracket atom may name any of them; the package's table is smaller)
ELEMENT_SYMBOLS = frozenset("""
H He Li Be B C N O F Ne Na Mg Al Si P S Cl Ar K Ca Sc Ti V Cr Mn Fe Co Ni Cu Zn Ga Ge As Se Br
Kr Rb Sr Y Zr Nb Mo Tc Ru Rh Pd Ag Cd In Sn Sb Te I Xe Cs Ba La Ce Pr Nd Pm Sm Eu Gd Tb Dy Ho Er
Tm Yb Lu Hf Ta W Re Os Ir Pt Au Hg Tl Pb Bi Po At Rn Fr Ra Ac Th Pa U Np Pu Am Cm Bk Cf Es Fm Md
No Lr Rf Db Sg Bh Hs Mt Ds Rg Cn Nh Fl Mc Lv Ts Og""".split())

#: longest SMILES read (characters, after normalization)
MAX_LEN = 4000
#: most atoms as written (implicit hydrogens not counted)
MAX_ATOMS = 1000
#: deepest branch nesting
MAX_DEPTH = 100
#: most aromatic atoms that need a double bond in the alternating-bond test
MAX_PI = 400

_ORGANIC = {"B": (3,), "C": (4,), "N": (3, 5), "O": (2,), "P": (3, 5), "S": (2, 4, 6),
            "F": (1,), "Cl": (1,), "Br": (1,), "I": (1,)}
_AROM_ORGANIC = {"b": "B", "c": "C", "n": "N", "o": "O", "p": "P", "s": "S"}
_AROM_BRACKET = {"se": "Se", "as": "As", "te": "Te", **_AROM_ORGANIC}
#: valences used for checks of neutral main-group atoms (the lowest one is also the aromatic
#: double-bond rule's valence)
_VALENCE = {"H": (1,), "B": (3,), "C": (4,), "N": (3, 5), "O": (2,), "F": (1,), "Si": (4,),
            "P": (3, 5), "S": (2, 4, 6), "Cl": (1,), "As": (3, 5), "Se": (2, 4, 6), "Br": (1,),
            "Te": (2, 4, 6), "I": (1,)}
#: rows for charged atoms: an atom of charge q is checked as the element q places to its left
#: (N+ as C, O- as F, B- as C); the group (13-17) of each row's first element
_ROWS = (("B", "C", "N", "O", "F"), ("Si", "P", "S", "Cl"), ("As", "Se", "Br"), ("Te", "I"))
_ROW_GROUP = (13, 14, 15, 16)
_BOND = {"-": 1, "=": 2, "#": 3, "$": 4, ":": "ar", "/": 1, "\\": 1}
#: mass number of each element's most abundant isotope in the package's table: a bracket atom
#: labelled with it (or with 0) is a plain atom
_MAIN_ISOTOPE = {el: round(max(isos, key=lambda i: i.abundance).mass)
                 for el, isos in ISOTOPES.items() if el != "D"}

_N5_MSG = ("氮连了 5 个键：只接受硝基、N-氧化物（带 =O）和叠氮、重氮（带三键）的不带电荷写法；"
           "其他情况请写出电荷，例如 [N+]。")


class SmilesError(ValueError):
    """A SMILES the subset cannot read: ``code`` (see the module docs), ``pos`` (1-based, or
    None) and ``msg_zh`` (Chinese, with the position)."""

    def __init__(self, code: str, pos: int | None, msg_zh: str):
        super().__init__(f"{code} at {pos}: {msg_zh}")
        self.code = code
        self.pos = pos
        self.msg_zh = msg_zh


def _err(code: str, pos: int | None, msg: str):
    where = f"第 {pos} 个字符：" if pos else ""
    raise SmilesError(code, pos, f"SMILES {where}{msg}")


def normalize(text) -> str:
    """The text the parser reads: NFKC (full-width characters typed with a Chinese input method
    become ASCII), stripped."""
    return unicodedata.normalize("NFKC", "" if text is None else str(text)).strip()


def _check_valence(el: str, charge: int) -> tuple[int, ...] | None:
    """The valences an atom of element ``el`` and charge ``charge`` may have (None: no check)."""
    if el == "H":
        return (0,) if charge else (1,)
    if charge == 0 and el in _VALENCE:
        return _VALENCE[el]
    for r, row in enumerate(_ROWS):
        if el in row:
            i = row.index(el) - charge
            if 0 <= i < len(row):
                return _VALENCE[row[i]]
            group = _ROW_GROUP[r] + i
            if group >= 18 and r > 0:
                return None  # past the noble gas in period 3 and below: hypervalent ions (I3-)
            return _group_valence(group)
    return None


def _group_valence(group: int) -> tuple[int, ...]:
    """The one valence of an atom whose charge moves it out of its row: the main-group valence
    of the group it is isoelectronic with (O-2 and a bonded F- have none, N+5 has none, C+2
    has 2)."""
    if group >= 18 or group <= 10:
        return (0,)
    return (18 - group,) if group >= 14 else (group - 10,)


def parse(text) -> dict:
    """A SMILES read: ``counts`` (element -> count, implicit H included, ``*`` not counted, any
    element), ``charge`` (sum of formal charges), ``attachments`` (number of ``*``), ``parts``
    (dot-separated parts), ``smiles`` (the normalized text), ``formula`` (a :class:`Formula`, or
    None when an element is not in the package's table) and ``unsupported`` (those elements).
    Raises :class:`SmilesError`."""
    raw = "" if text is None else str(text)
    if len(raw) > 4 * MAX_LEN:
        _err("too_long", None, f"过长（{len(raw)} 个字符，最多 {MAX_LEN}）。")
    s = normalize(raw)
    if not s:
        _err("empty", None, "为空。")
    if len(s) > MAX_LEN:
        _err("too_long", None, f"过长（{len(s)} 个字符，最多 {MAX_LEN}）。")
    r = _read(s)
    counts = r["counts"]
    unsupported = sorted(el for el in counts if el not in ISOTOPES)
    r["unsupported"] = unsupported
    r["formula"] = None if unsupported else Formula({k: float(v) for k, v in counts.items()})
    return r


def _read(s: str) -> dict:
    atoms: list[dict] = []
    bonds: list[list] = []  # [a, b, order, pos, ring_closure]
    pairs: set = set()
    stack: list[int] = []
    rings: dict[int, tuple[int, object, int]] = {}
    prev: int | None = None
    bond_sym: tuple[object, int] | None = None
    last = "start"  # start, atom, bond, open, close, dot, ring
    parent: dict[int, int] = {}
    i, n = 0, len(s)

    def add_bond(a: int, b: int, order, pos: int, ring: bool) -> None:
        if a == b:
            _err("ring_self", pos, "环闭合把原子连到它自己。")
        key = (min(a, b), max(a, b))
        if key in pairs:
            _err("ring_duplicate", pos, "两个原子之间重复成键（同一对原子用了两个环闭合）。")
        pairs.add(key)
        bonds.append([a, b, order, pos, ring])

    def default_order(a: int, b: int):
        return "ar" if atoms[a]["arom"] and atoms[b]["arom"] else 1

    while i < n:
        c = s[i]
        pos = i + 1
        if c.isspace():
            _err("space", pos, "中间不能有空格或换行（一个 SMILES 须连续书写）。")
        if c in _BOND:
            if last not in ("atom", "close", "ring", "open"):
                _err("bond_position", pos, f"键符号 '{c}' 前面没有原子。")
            bond_sym = (_BOND[c], pos)
            last = "bond"
            i += 1
            continue
        if c == "(":
            if prev is None or last in ("bond", "open", "start", "dot"):
                _err("branch_position", pos, "'(' 前面须是原子。")
            if len(stack) >= MAX_DEPTH:
                _err("too_deep", pos, f"括号嵌套过深（最多 {MAX_DEPTH} 层）。")
            stack.append(prev)
            last = "open"
            i += 1
            continue
        if c == ")":
            if not stack:
                _err("branch_unbalanced", pos, "多余的 ')'。")
            if last in ("open", "bond", "dot"):
                _err("branch_empty", pos, "括号内为空，或括号内以键符号或 '.' 结尾。")
            prev = stack.pop()
            last = "close"
            i += 1
            continue
        if c == ".":
            if last in ("start", "bond", "open", "dot"):
                _err("dot_position", pos, "'.' 前面须是原子。")
            prev = None
            last = "dot"
            i += 1
            continue
        if c.isdigit() or c == "%":
            if not c.isascii():
                _err("unknown_char", pos, f"无法识别的字符 '{c}'。")
            if prev is None or last not in ("atom", "ring", "bond", "close"):
                _err("ring_position", pos, "环闭合编号前面须是原子。")
            if c == "%":
                if s[i + 1:i + 2] == "(":
                    _err("ring_paren", pos, "不支持 %(…) 形式的环编号：请用 1–9 或 %10–%99。")
                two = s[i + 1:i + 3]
                if not (len(two) == 2 and two.isascii() and two.isdigit()) or two[0] == "0":
                    _err("ring_percent", pos, "'%' 后须是两位数字（%10–%99）。")
                num, width = int(two), 3
            else:
                num, width = int(c), 1
            sym = bond_sym
            bond_sym = None
            if num in rings:
                a, osym, _opos = rings.pop(num)
                o1 = osym[0] if osym else None
                o2 = sym[0] if sym else None
                if o1 is not None and o2 is not None and o1 != o2:
                    _err("ring_bond_conflict", pos, f"环闭合 {num} 两端的键符号不一致。")
                order = o1 if o1 is not None else o2
                if order is None:
                    order = default_order(a, prev)
                elif order == "ar" and not (atoms[a]["arom"] and atoms[prev]["arom"]):
                    _err("aromatic_bond", pos, "':'（芳香键）只能连接两个芳香原子（小写）。")
                add_bond(a, prev, order, pos, True)
            else:
                rings[num] = (prev, sym, pos)
            last = "ring"
            i += width
            continue
        # an atom
        start = i
        if c == "[":
            j = s.find("]", i)
            if j < 0:
                _err("bracket_unclosed", pos, "'[' 没有对应的 ']'。")
            atom = _bracket(s[i + 1:j], pos)
            i = j + 1
        elif c == "*":
            atom = {"el": "*", "arom": False, "h": 0, "charge": 0, "iso": None, "bracket": False}
            i += 1
        elif s[i:i + 2] in ("Cl", "Br"):
            atom = {"el": s[i:i + 2], "arom": False, "h": None, "charge": 0, "iso": None,
                    "bracket": False}
            i += 2
        elif c in _ORGANIC:
            atom = {"el": c, "arom": False, "h": None, "charge": 0, "iso": None, "bracket": False}
            i += 1
        elif c in _AROM_ORGANIC:
            atom = {"el": _AROM_ORGANIC[c], "arom": True, "h": None, "charge": 0, "iso": None,
                    "bracket": False}
            i += 1
        elif c == "]":
            _err("bracket_unbalanced", pos, "多余的 ']'。")
        elif c.isascii() and c.isalpha():
            two = s[i:i + 2]
            if two in ELEMENT_SYMBOLS or c.upper() + s[i + 1:i + 2] in ELEMENT_SYMBOLS \
                    or c in ELEMENT_SYMBOLS:
                shown = two if two in ELEMENT_SYMBOLS else c
                _err("bracket_needed", pos, f"'{shown}' 不在可省略方括号的原子之列（B C N O P S F "
                     "Cl Br I 及芳香 b c n o p s）：其他元素须写在方括号内，例如 [Na+]、[Se]。")
            _err("unknown_char", pos, f"无法识别的字符 '{c}'。")
        else:
            _err("unknown_char", pos, f"无法识别的字符 '{c}'。")
        atom["pos"] = start + 1
        idx = len(atoms)
        if idx >= MAX_ATOMS:
            _err("too_many_atoms", pos, f"原子过多（最多 {MAX_ATOMS} 个）。")
        atoms.append(atom)
        if prev is not None and last != "dot":
            if bond_sym:
                order = bond_sym[0]
                if order == "ar" and not (atoms[prev]["arom"] and atom["arom"]):
                    _err("aromatic_bond", bond_sym[1], "':'（芳香键）只能连接两个芳香原子（小写）。")
            else:
                order = default_order(prev, idx)
            add_bond(prev, idx, order, bond_sym[1] if bond_sym else atom["pos"], False)
            parent[idx] = prev
        bond_sym = None
        prev = idx
        last = "atom"
    if last == "bond":
        _err("bond_dangling", n, "以键符号结尾。")
    if last == "dot":
        _err("dot_dangling", n, "以 '.' 结尾。")
    if stack:
        _err("branch_unclosed", None, "括号不配对：缺少 ')'。")
    if rings:
        num, (_a, _sym, rpos) = next(iter(rings.items()))
        _err("ring_unclosed", rpos, f"环闭合编号 {num} 没有闭合。")
    if not atoms:
        _err("empty", None, "没有原子。")
    return _finish(s, atoms, bonds, parent)


def _bracket(t: str, pos: int) -> dict:
    """A bracket atom's fields; ``pos`` is the position of '['."""
    j = 0
    while j < len(t) and t[j].isascii() and t[j].isdigit():
        j += 1
    iso = None
    if j:
        digits = t[:j]
        if len(digits) > 3 or (len(digits) > 1 and digits[0] == "0"):
            _err("isotope_syntax", pos, f"方括号原子的同位素写法 '{digits}' 无效。")
        iso = int(digits) or None
    rest = t[j:]
    if rest.startswith("*"):
        el, arom, j = "*", False, j + 1
    elif rest[:2] in ("se", "as", "te"):
        el, arom, j = _AROM_BRACKET[rest[:2]], True, j + 2
    elif len(rest) >= 2 and rest[1].islower() and rest[:2] in ELEMENT_SYMBOLS:
        el, arom, j = rest[:2], False, j + 2
    elif rest[:1] in ELEMENT_SYMBOLS:
        el, arom, j = rest[:1], False, j + 1
    elif rest[:1] in _AROM_BRACKET:
        el, arom, j = _AROM_BRACKET[rest[:1]], True, j + 1
    else:
        sym = rest[:2] if len(rest) >= 2 and rest[1].isalpha() and rest[1].islower() else rest[:1]
        _err("unknown_element", pos, f"方括号内无法识别的元素符号 '{sym or ']'}'。")
    if t[j:j + 1] == "@":  # chirality: checked, then ignored
        j += 1
        if t[j:j + 1] == "@":
            j += 1
        else:
            for cls, lo, hi in (("TH", 1, 2), ("AL", 1, 2), ("SP", 1, 3), ("TB", 1, 20),
                                ("OH", 1, 30)):
                if t[j:j + 2] == cls:
                    k = j + 2
                    while k < len(t) and t[k].isascii() and t[k].isdigit() and k - j < 5:
                        k += 1
                    if k == j + 2 or not lo <= int(t[j + 2:k]) <= hi:
                        _err("chirality", pos, f"手性标记 '@{t[j:k]}' 无效。")
                    j = k
                    break
    h = 0
    if t[j:j + 1] == "H":
        j += 1
        h = 1
        if t[j:j + 1].isascii() and t[j:j + 1].isdigit():
            h = int(t[j])
            j += 1
    charge = 0
    if t[j:j + 1] in ("+", "-"):
        sign = 1 if t[j] == "+" else -1
        j += 1
        if t[j:j + 1] == t[j - 1]:
            charge = 2 * sign
            j += 1
        elif t[j:j + 1].isascii() and t[j:j + 1].isdigit():
            k = j
            while k < len(t) and t[k].isascii() and t[k].isdigit() and k - j < 2:
                k += 1
            charge = sign * int(t[j:k])
            j = k
        else:
            charge = sign
    if t[j:j + 1] == ":":
        k = j + 1
        while k < len(t) and t[k].isascii() and t[k].isdigit() and k - j < 9:
            k += 1
        if k == j + 1:
            _err("atom_class", pos, "原子类 ':' 后须是数字。")
        j = k
    if j != len(t):
        _err("bracket_syntax", pos, f"方括号原子 '[{t}]' 的写法无效（'{t[j]}' 处）。")
    return {"el": el, "arom": arom, "h": h, "charge": charge, "iso": iso, "bracket": True}


def _finish(s: str, atoms: list[dict], bonds: list[list], parent: dict) -> dict:
    nbrs: list[list] = [[] for _ in atoms]
    for k, (a, b, order, _pos, _ring) in enumerate(bonds):
        nbrs[a].append((b, order, k))
        nbrs[b].append((a, order, k))
    # ring bonds: each ring closure and the tree path between its two ends
    ring_bond = [bool(b[4]) for b in bonds]
    tree_bond = {}
    for k, (_a, b, _o, _p, ring) in enumerate(bonds):
        if not ring:
            tree_bond[b] = k  # the bond to b's parent (b is the later atom)
    depth = [0] * len(atoms)
    for idx in range(len(atoms)):  # a parent is always an earlier atom
        if idx in parent:
            depth[idx] = depth[parent[idx]] + 1
    for k, (a, b, _o, _p, ring) in enumerate(bonds):
        if not ring:
            continue
        x, y, path = a, b, []
        while x != y:
            if depth[x] >= depth[y] and x in parent:
                path.append(tree_bond[x])
                x = parent[x]
            elif y in parent:
                path.append(tree_bond[y])
                y = parent[y]
            else:
                break
        if x == y:
            for t in path:
                ring_bond[t] = True
        else:  # a ring closure across '.': a plain bond, in no ring
            ring_bond[k] = False
    counts: dict[str, int] = {}
    charge = 0
    attach = []
    pi_atoms = []
    for idx, at in enumerate(atoms):
        el = at["el"]
        bsum = 0
        for _b, order, _k in nbrs[idx]:
            bsum += 1 if order == "ar" else order
        if el == "*":
            if at["h"] or at["charge"]:
                _err("dummy", at["pos"], "连接点 * 不能带氢或电荷。")
            attach.append(idx)
            continue
        if at["arom"] and not any(ring_bond[k] for _b, _o, k in nbrs[idx]):
            _err("aromatic_ring", at["pos"], f"芳香原子 {el.lower()} 不在环中：环外的原子请用大写"
                 "（脂肪族）写法。")
        if at["arom"] and any(o in (3, 4) for _b, o, _k in nbrs[idx]):
            _err("valence", at["pos"], f"芳香原子 {el.lower()} 不能连三键或四键。")
        if at["bracket"]:
            h = at["h"]
            allowed = _check_valence(el, at["charge"])
            if allowed is not None and bsum + h > max(allowed):
                _err("valence", at["pos"], f"原子 [{el}] 的键和氢共 {bsum + h} 个，超过允许的化合价"
                     f"（{max(allowed)}）。")
            if el == "N" and at["charge"] == 0 and bsum + h == 4:
                _err("valence", at["pos"], "中性氮连了 4 个键（含氢）：带正电荷的氮请写成 [N+] 或 "
                     "[NH4+]。")
            if el == "N" and at["charge"] == 0 and bsum + h == 5 and not _n5_ok(idx, atoms, nbrs):
                _err("valence", at["pos"], _N5_MSG)
            if at["arom"] and allowed is not None and bsum + h + 1 <= min(allowed):
                pi_atoms.append(idx)
        else:
            vals = _ORGANIC[el]
            if at["arom"]:
                v = vals[0]
                h = max(0, v - bsum - 1)
                if bsum + 1 <= v or bsum + 1 in vals:  # takes a double bond in the ring
                    pi_atoms.append(idx)
                elif not (bsum == v or (el == "S" and bsum in vals)):
                    _err("valence", at["pos"], f"芳香原子 {el.lower()} 连了 {bsum} 个键（芳香键各算 1 "
                         "个），超过允许的化合价；带电荷的原子请写在方括号内，例如 [n+]。")
                if el == "N" and bsum == 4 and not _n5_ok(idx, atoms, nbrs):
                    _err("valence", at["pos"], _N5_MSG)
            else:
                h = None
                for v in vals:
                    if v >= bsum:
                        h = v - bsum
                        break
                if h is None:
                    _err("valence", at["pos"], f"原子 {el} 连了 {bsum} 个键，超过允许的化合价"
                         f"（{max(vals)}）；带电荷的原子请写在方括号内，例如 [N+]。")
                if el == "N" and bsum == 4:
                    _err("valence", at["pos"], "氮连了 4 个键：带正电荷的氮请写成 [N+]（例如 "
                         "C[N+](C)(C)C）。")
                if el == "N" and bsum == 5 and not _n5_ok(idx, atoms, nbrs):
                    _err("valence", at["pos"], _N5_MSG)
        at["hcalc"] = h
        iso = at["iso"]
        key = el
        if iso is not None:
            if el == "H" and iso == 2:
                key = "D"
            elif _MAIN_ISOTOPE.get(el) != iso:
                _err("isotope", at["pos"], f"不支持同位素标记 [{iso}{el}]：仅接受 [2H]（记为 D）；"
                     "同位素标记引起的质量差可用附加组成或预期质量输入。")
        at["key"] = key
        counts[key] = counts.get(key, 0) + 1
        if h:
            counts["H"] = counts.get("H", 0) + h
        charge += at["charge"]
    for idx in attach:
        if len(nbrs[idx]) != 1:
            _err("dummy_bonds", atoms[idx]["pos"],
                 f"连接点 * 须恰好连一个原子（这里连了 {len(nbrs[idx])} 个）。")
    _kekule(atoms, bonds, ring_bond, pi_atoms)
    comp = list(range(len(atoms)))

    def find(x: int) -> int:
        while comp[x] != x:
            comp[x] = comp[comp[x]]
            x = comp[x]
        return x

    for a, b, *_ in bonds:
        ra, rb = find(a), find(b)
        if ra != rb:
            comp[ra] = rb
    roots = [find(x) for x in range(len(atoms))]
    return {"smiles": s, "counts": counts, "charge": charge, "attachments": len(attach),
            "parts": len(set(roots)), "_atoms": atoms, "_nbrs": nbrs, "_roots": roots}


def _n5_ok(idx: int, atoms: list[dict], nbrs: list[list]) -> bool:
    """A neutral N with five bonds written without charges: accepted for a double bond to O
    (nitro, N-oxide) or a triple bond (azide N=N#N, diazo C=N#N), the charge-separated forms of
    which have the same composition; anything else is an error."""
    return any((o == 2 and atoms[b]["el"] == "O") or o == 3 for b, o, _k in nbrs[idx])


def _kekule(atoms: list[dict], bonds: list[list], ring_bond: list[bool],
            pi_atoms: list[int]) -> None:
    """Whether the aromatic atoms that need a double bond can be paired along aromatic ring
    bonds (a perfect matching; general-graph augmenting paths after a greedy start)."""
    if not pi_atoms:
        return
    if len(pi_atoms) > MAX_PI:
        at = atoms[pi_atoms[MAX_PI]]
        _err("too_many_aromatic", at["pos"], f"芳香原子过多（需要排单双键的芳香原子最多 {MAX_PI} 个）。")
    index = {a: i for i, a in enumerate(pi_atoms)}
    m = len(pi_atoms)
    adj: list[list[int]] = [[] for _ in range(m)]
    for k, (a, b, order, _p, _r) in enumerate(bonds):
        if order == "ar" and ring_bond[k] and a in index and b in index:
            adj[index[a]].append(index[b])
            adj[index[b]].append(index[a])
    match = [-1] * m
    for v in range(m):  # greedy start
        if match[v] < 0:
            for u in adj[v]:
                if match[u] < 0:
                    match[v], match[u] = u, v
                    break
    for root in range(m):
        if match[root] < 0 and not _augment(root, adj, match):
            at = atoms[pi_atoms[root]]
            _err("kekulize", at["pos"], f"芳香环无法排成单双键交替（第 {at['pos']} 个字符的 "
                 f"{at['el'].lower()} 附近）：芳香环中带氢的氮请写成 [nH]，或检查环的写法。")


def _augment(root: int, adj: list[list[int]], match: list[int]) -> bool:
    """One augmenting path from ``root`` (breadth-first, with blossom contraction); applies it
    to ``match`` and returns True, or False if there is none."""
    m = len(adj)
    base = list(range(m))
    p = [-1] * m
    used = [False] * m
    blossom = [False] * m

    def lca(a: int, b: int) -> int:
        seen = [False] * m
        while True:
            a = base[a]
            seen[a] = True
            if match[a] < 0:
                break
            a = p[match[a]]
        while True:
            b = base[b]
            if seen[b]:
                return b
            b = p[match[b]]

    def mark(v: int, b: int, child: int) -> None:
        while base[v] != b:
            blossom[base[v]] = blossom[base[match[v]]] = True
            p[v] = child
            child = match[v]
            v = p[match[v]]

    used[root] = True
    q = [root]
    qi = 0
    while qi < len(q):
        v = q[qi]
        qi += 1
        for to in adj[v]:
            if base[v] == base[to] or match[v] == to:
                continue
            if to == root or (match[to] >= 0 and p[match[to]] >= 0):
                cur = lca(v, to)
                for i in range(m):
                    blossom[i] = False
                mark(v, cur, to)
                mark(to, cur, v)
                for i in range(m):
                    if blossom[base[i]]:
                        base[i] = cur
                        if not used[i]:
                            used[i] = True
                            q.append(i)
            elif p[to] < 0:
                p[to] = v
                if match[to] < 0:
                    v2 = to
                    while v2 >= 0:
                        pv = p[v2]
                        ppv = match[pv]
                        match[v2], match[pv] = pv, v2
                        v2 = ppv
                    return True
                used[match[to]] = True
                q.append(match[to])
    return False


def signed_formula(f: Formula) -> str:
    """A composition change as text: the gains in Hill order, then '-' and the losses
    ("C2H4O-H2O", "CD3-H")."""
    gained = Formula({k: v for k, v in f.items() if v > 0})
    lost = Formula({k: -v for k, v in f.items() if v < 0})
    return (gained.hill() if len(gained) else "") + (f"-{lost.hill()}" if len(lost) else "")


def end_group(text) -> dict:
    """An end group R written as SMILES with one attachment point ``*``, which stands for the
    oligonucleotide's terminal oxygen: R replaces the H of that hydroxyl.

    Returns ``r_counts``, ``r_formula`` (Hill), ``charge`` (R's formal charge), ``attach_atom``
    (the element bonded to ``*``), ``dropped_parts`` (dot-separated parts without ``*``, such as
    counter-ions, which are ignored), ``net`` (the change to the molecule as a
    :class:`Formula`: R - H - charge x H, i.e. a charged R in its proton-neutral form),
    ``net_formula`` (signed text), ``unsupported`` (elements outside the package's table) and
    ``warnings`` (codes: ``attach_oxygen``, ``charged``, ``dropped_parts``). Raises
    :class:`SmilesError`."""
    r = parse(text)
    if r["attachments"] != 1:
        _err("attachments", None, f"端基须恰好有一个连接点 *（这里有 {r['attachments']} 个）。")
    atoms, nbrs, roots = r["_atoms"], r["_nbrs"], r["_roots"]
    star = next(i for i, a in enumerate(atoms) if a["el"] == "*")
    nb, order, _k = nbrs[star][0]
    if order != 1:
        _err("attach_bond", atoms[star]["pos"], "连接点 * 只能以单键相连。")
    root = roots[star]
    counts: dict[str, int] = {}
    charge = 0
    for idx, at in enumerate(atoms):
        if roots[idx] != root or at["el"] == "*":
            continue
        counts[at["key"]] = counts.get(at["key"], 0) + 1
        if at["hcalc"]:
            counts["H"] = counts.get("H", 0) + at["hcalc"]
        charge += at["charge"]
    if not counts:
        _err("attach_empty", None, "端基除连接点 * 外没有原子。")
    unsupported = sorted(el for el in counts if el not in ISOTOPES)
    warnings = []
    if atoms[nb]["el"] == "O":
        warnings.append("attach_oxygen")
    if charge:
        warnings.append("charged")
    dropped = r["parts"] - 1
    if dropped:
        warnings.append("dropped_parts")
    out = {"r_counts": counts, "charge": charge, "attach_atom": atoms[nb]["el"],
           "dropped_parts": dropped, "unsupported": unsupported, "warnings": warnings,
           "smiles": r["smiles"]}
    if unsupported:
        out.update(r_formula=_hill(counts), net=None, net_formula=None)
        return out
    rf = Formula({k: float(v) for k, v in counts.items()})
    net = rf - Formula({"H": float(1 + charge)})
    out.update(r_formula=rf.hill(), r=rf, net=net, net_formula=signed_formula(net))
    return out


def _hill(counts: dict) -> str:
    keys = sorted(counts)
    order = (["C"] + (["H"] if "H" in counts else []) + [k for k in keys if k not in ("C", "H")]
             if "C" in counts else keys)
    return "".join(k if counts[k] == 1 else f"{k}{counts[k]}" for k in order if counts[k])
