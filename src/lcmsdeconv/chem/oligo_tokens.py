"""Reading oligonucleotide sequences written with modified residues, spacers and end groups.

The plain letter notation (``A*C*GT``, ``d(ACGT)``) is read by
:func:`lcmsdeconv.chem.target.parse_oligo_sequence`. This module reads the token notation of
papers and order forms:

* one token per residue, separated by spaces or written together: ``dG dMeC dA``, ``dAdG``,
  ``mA*mC*rG*+T*dA``, ``oC fA oA *oG``; names (``2'-OMe-A``, ``MOE-A``, ``LNA-MeC``,
  ``cEt-A``, ``5-Me-dC``), base modifications (``Ψ``, ``m1Ψ``, ``m6A``, ``m5C``), spacers
  (``SpC3``, ``Sp18``, ``dSpacer``); plain letters ``A C G T U I`` and ``MeC`` take the sugar
  of the backbone, or of a ``d(...)``/``r(...)`` group;
* end groups at the 5' or 3' end: library names (``p``, ``ppp``, ``Cap0``, ``Amino-C6``,
  ``inv-dT`` ...), names the user defines, and vendor codes between slashes (``/5Phos/``,
  ``/iMe-dC/``, ``/3InvdT/``);
* ``*`` marks one linkage; what it means (PS or PO) is the caller's choice
  (``linkage_convention``), never guessed here. The ``5'-``/``-3'`` marks at the ends are
  dropped.

Residue tokens are case-sensitive; end-group names of three or more characters are not. The
text is segmented by a dynamic programme over character positions with a trie of every name
(longest names need no separators); a text with two readings of equal preference is an error
that names both. Positions in messages are 1-based in the normalized text (:func:`normalize`).
"""

from __future__ import annotations

import re
import unicodedata

from .oligo_library import END_GROUPS, RESIDUES, SPACERS

#: characters read as separators between tokens
SEPARATORS = frozenset(" -_,;")
#: longest text read
MAX_TEXT = 100000
#: longest unknown head or tail read as an undefined end group (characters)
_MAX_UNKNOWN = 80

#: degenerate base codes: a position without one composition
IUPAC = {"N": "任意碱基", "R": "A/G", "Y": "C/T", "S": "G/C", "W": "A/T", "K": "G/T", "M": "A/C",
         "B": "C/G/T", "D": "A/G/T", "H": "A/C/T", "V": "A/C/G"}

RESIDUE_BY_ID = {r["id"]: r for r in RESIDUES + SPACERS}
END_BY_ID = {e["id"]: e for e in END_GROUPS}
#: end groups a cap token names (the biochemical 2'-OMe suffix ``Am`` is preferred after them)
_CAPS = frozenset({"cap0", "arca"})
#: plain letters by sugar
_PLAIN = {"dna": {"A": "dA", "C": "dC", "G": "dG", "T": "dT", "I": "dI"},
          "rna": {"A": "rA", "C": "rC", "G": "rG", "U": "rU", "I": "rI"}}
#: names whose sugar is the chain's (MeC, m5C, m5U, m6A): the residue each stands for by sugar
#: (None: the library has no such residue on that sugar)
_BBDEP = {"MeC": {"dna": "d5mC", "rna": "rm5C"}, "m5U": {"dna": "dT", "rna": "rm5U"},
          "m6A": {"dna": None, "rna": "rm6A"}}
#: the family a backbone-dependent alias of a residue belongs to
_BBDEP_KEY = {"d5mC": "MeC", "rm5C": "MeC", "dT": "m5U", "rm5U": "m5U", "rm6A": "m6A"}
#: the residue a plain letter (by sugar) and a backbone-dependent token stand for
PLAIN = _PLAIN
BBDEP = _BBDEP
#: ribonucleotides with a modified base written explicitly, and end groups found only on RNA:
#: with plain letters they say the chain is RNA
RNA_ONLY = frozenset({"rPsi", "rm1Psi", "rmo5U", "rm6A", "rm5C", "rm5U"})
RNA_ENDS = frozenset({"cap0", "arca", "triphosphate"})
#: most messages of one kind listed for a text (the rest are counted)
MAX_MESSAGES = 20
#: the letters the legacy reader knows: a text made only of them (and d-prefixed DNA letters)
#: carries no evidence of the token notation
_LEGACY_TOKENS = frozenset("ACGTU") | {"dA", "dC", "dG", "dT"}
_LNA_LITERAL = {"lC": ("+C", "lC", "LNA-C")}
_MOE_LITERAL = {"eC": ("eC", "moeC", "MOE-C"), "eU": ("eU", "moeU", "MOE-U")}

_ZERO_WIDTH = dict.fromkeys(map(ord, "​‌‍⁠﻿­"), None)
_QUOTE_MAP = str.maketrans({c: "'" for c in "’′‘´`ʼ"})
_DASH_MAP = str.maketrans({c: "-" for c in "‐‑‒–—―−"})
_STAR_MAP = str.maketrans({c: "*" for c in "∗⁎✱"})


def normalize(text) -> str:
    """The text the reader works on: quote marks before NFKC (NFKC turns an acute accent
    into a space and a combining mark), NFKC (full-width letters, digits, ``＊``, ``（）`` and
    spaces become ASCII), quote marks, dashes and asterisk-like marks unified, zero-width
    characters and soft hyphens removed, each run of whitespace one space, stripped."""
    t = "" if text is None else str(text)
    t = t.translate(_QUOTE_MAP)
    t = unicodedata.normalize("NFKC", t)
    t = t.translate(_QUOTE_MAP).translate(_DASH_MAP).translate(_STAR_MAP).translate(_ZERO_WIDTH)
    return re.sub(r"\s+", " ", t).strip()


# ---------------------------------------------------------------------------- vocabulary
class _Trie:
    __slots__ = ("root",)

    def __init__(self):
        self.root: dict = {}

    def add(self, name: str, entry: tuple) -> None:
        node = self.root
        for ch in name:
            node = node.setdefault(ch, {})
        lst = node.setdefault("", [])
        if entry not in lst:
            lst.append(entry)

    def matches(self, text: str, i: int, limit: int = 64) -> list[tuple[int, tuple]]:
        """(end, entry) for every name that matches ``text`` at ``i``."""
        out = []
        node = self.root
        n = len(text)
        j = i
        while j < n and j - i < limit:
            node = node.get(text[j])
            if node is None:
                break
            j += 1
            for e in node.get("", ()):
                out.append((j, e))
        return out


def _build_library():
    exact = _Trie()      # residue tokens and short end-group symbols: case-sensitive
    folded = _Trie()     # end-group names of three or more characters: case-insensitive
    vendor: dict[str, tuple] = {}
    for r in RESIDUES + SPACERS:
        rid = r["id"]
        ent = ("res", rid)
        exact.add(rid, ent)
        for style in ("prefix", "name", "base_mod"):
            for a in r["aliases"].get(style, ()):
                exact.add(a, ent)
        for style in ("plain_dna", "plain_rna"):
            for a in r["aliases"].get(style, ()):
                exact.add(a, ("plain", a))
        for a in r["aliases"].get("backbone_dependent", ()):
            exact.add(a, ("bbdep", _BBDEP_KEY[rid]))
        for a in r["aliases"].get("suffix_biochem", ()):
            exact.add(a, ("sfx", rid))
        for a in r["aliases"].get("vendor_code", ()):
            vendor[a.lower()] = ("res", rid)
    for e in END_GROUPS:
        ent = ("end", e["id"])
        for a in [e["id"]] + list(e["aliases"].get("symbol", ())):
            if set(a) == {"p"} or len(a) < 3:
                exact.add(a, ent)
            else:
                folded.add(a.lower(), ent)
        for a in e["aliases"].get("vendor_code", ()):
            vendor[a.lower()] = ent
    # brackets may enclose a residue name ([dMeC]); [C3] is a spacer name of its own
    for r in RESIDUES + SPACERS:
        for style in ("prefix", "name", "base_mod"):
            for a in r["aliases"].get(style, ()):
                if not a.startswith("["):
                    exact.add(f"[{a}]", ("res", r["id"]))
    return exact, folded, vendor


_EXACT, _FOLDED, _VENDOR = _build_library()
#: every residue token and library id, by its lower-case form (case hints in messages)
_CASE_HINT: dict[str, str] = {}
for _r in RESIDUES + SPACERS:
    for _style in ("prefix", "name", "base_mod"):
        for _a in [_r["id"]] + list(_r["aliases"].get(_style, ())):
            _CASE_HINT.setdefault(_a.lower(), _a)


def residue_tokens(rid: str) -> list[str]:
    """The tokens the reader accepts for a residue (id first)."""
    r = RESIDUE_BY_ID[rid]
    out = [rid]
    for style in ("prefix", "name", "base_mod", "plain_dna", "plain_rna", "backbone_dependent"):
        for a in r["aliases"].get(style, ()):
            if a not in out:
                out.append(a)
    return out


def end_group_tokens(eid: str) -> list[str]:
    e = END_BY_ID[eid]
    return [eid] + [a for a in e["aliases"].get("symbol", ()) if a != eid]


def user_trie(names) -> _Trie:
    t = _Trie()
    for nm in names:
        t.add(nm.lower(), ("user", nm))
    return t


def lookup_end_name(text: str, user_names=()) -> tuple | None:
    """An end-group name (a form value): ("user", name), ("end", id) or None. User names win
    over library names; case is ignored for names of three or more characters."""
    t = normalize(text)
    low = t.lower()
    for nm in user_names:
        if nm.lower() == low:
            return ("user", nm)
    for m_end, ent in _FOLDED.matches(low, 0, 200):
        if m_end == len(low):
            return ent
    for m_end, ent in _EXACT.matches(t, 0, 200):
        if m_end == len(t) and ent[0] == "end":
            return ent
    v = _VENDOR.get(_strip_slashes(t).lower())
    if v and v[0] == "end":
        return v
    return None


def _strip_slashes(t: str) -> str:
    return t[1:-1] if len(t) > 2 and t[0] == "/" and t[-1] == "/" else t


def vendor_end(text) -> str | None:
    """The end a vendor code of an end group is written for ("5'" for ``/5Phos/`` or
    ``5Phos``, "3'" for ``3Phos``); None for any other text."""
    code = _strip_slashes(normalize(text))
    v = _VENDOR.get(code.lower())
    if v and v[0] == "end" and code[:1] in "53":
        return code[0] + "'"
    return None


def lookup_residue_code(text: str) -> tuple | None:
    """A residue code (a composition key): ("res", id), ("plain", letter), ("bbdep", "MeC")
    or ("sfx", id); None for anything else."""
    t = normalize(text)
    for m_end, ent in _EXACT.matches(t, 0, 200):
        if m_end == len(t) and ent[0] in ("res", "plain", "bbdep", "sfx"):
            return ent
    v = _VENDOR.get(t.strip("/").lower())
    if v and v[0] == "res" and t.startswith("/"):
        return v
    return None


def is_residue_text(text: str) -> bool:
    """Whether a name reads wholly as residue tokens (``ACG``, ``dAdC``): such a name would make
    sequence texts ambiguous."""
    t = normalize(text)
    n = len(t)
    ok = [False] * (n + 1)
    ok[0] = True
    for i in range(n):
        if not ok[i]:
            continue
        for j, ent in _EXACT.matches(t, i):
            if ent[0] in ("res", "plain", "bbdep", "sfx"):
                ok[j] = True
    return n > 0 and ok[n]


#: every residue token in lower case (plain letters included): no user end-group name
_RESIDUE_LOWER = frozenset(
    {a.lower() for r in RESIDUES + SPACERS
     for a in [r["id"]] + [x for st in ("prefix", "name", "base_mod", "plain_dna", "plain_rna",
                                        "backbone_dependent", "suffix_biochem")
                           for x in r["aliases"].get(st, ())]})
_UNIT_KINDS = ("res", "plain", "bbdep", "sfx")


def clashes_with_residue(name: str) -> bool:
    """Whether a user end-group name equals a residue token or library id (in any case) or
    reads wholly as residue tokens as written, in upper or in lower case: user names match in
    any case, so such a name would make ordinary sequence texts ambiguous."""
    t = normalize(name)
    return t.lower() in _RESIDUE_LOWER or any(is_residue_text(v) for v in (t, t.upper(), t.lower()))


def composition_pairs(text) -> tuple[list[tuple[str, tuple, str]], list[str]]:
    """The (code, entry, count text) pairs of a residue composition written as text
    (``dA 3, dMeC:2, Sp18 1``, ``dA×3``): the longest code first, then an optional ``:``,
    ``=``, ``×`` or ``x`` and the count. A code that ends in a digit needs ``:`` or a space
    before its count. Returns the pairs and the errors (Chinese); after an error the pairs
    read so far, the last with the count None when the error is about a library code."""
    t = normalize(text)
    out: list[tuple[str, tuple, str]] = []
    i, n = 0, len(t)
    while i < n:
        if t[i] in " ,;":
            i += 1
            continue
        cands = [(j, e) for j, e in _EXACT.matches(t, i) if e[0] in _UNIT_KINDS]
        if not cands:
            m = re.match(r"[^\s,;:=×\d]+", t[i:])
            word = m.group(0) if m else t[i]
            return out, [f"碱基组成中的 '{_q(word)}' 不是库中的残基记号。"]
        j, ent = max(cands, key=lambda c: c[0])
        code = t[i:j]
        if code[-1].isdigit() and t[j:j + 1].isdigit():
            return out + [(code, ent, None)], [
                f"组成文字中 '{_q(code)}' 以数字结尾，个数前请加 ':' 或空格（例如 Sp18:2）。"]
        m = re.match(r" ?(?:[:=×xX] ?)?(\d+)", t[j:])
        if not m:
            return out + [(code, ent, None)], [
                f"组成文字中 '{_q(code)}' 后缺少个数（例如 dA 3 或 dMeC:2）。"]
        out.append((code, ent, m.group(1)))
        i = j + m.end()
    return out, []


# ---------------------------------------------------------------------------- segmentation
def _cut_marks(t: str, errors: list[str], tokens: list[dict]) -> str:
    """The text with the 5'/3' end marks blanked (positions kept); a sequence written 3'->5'
    is an error. Names that begin with 5'/3' (5'-p, 3'-inverted dT ...) are not marks."""
    out = t
    m = re.match(r"5'\s*-?", t)
    if m and not _name_starting(t, 0, "5'"):
        out = " " * m.end() + out[m.end():]
        tokens.append({"text": t[:m.end()], "start": 0, "end": m.end(), "role": "mark"})
    m = re.search(r"-?\s*3'$", t)
    if m and m.start() >= len(t) - len(out.lstrip()) and out[:m.start()].strip():
        out = out[:m.start()] + " " * (len(t) - m.start())
        tokens.append({"text": t[m.start():], "start": m.start(), "end": len(t), "role": "mark"})
    if (re.match(r"3'", t) and not _name_starting(t, 0, "3'")) or (
            re.search(r"5'$", t) and not t.endswith("(5')")):
        errors.append("序列按 3'→5' 书写（以 3' 开头或以 5' 结尾）：请按 5'→3' 方向输入。")
    # HO- at the start and -OH at the end name the free hydroxyl termini (the default)
    i0 = len(out) - len(out.lstrip())
    m = re.match(r"HO(?:\s*-\s*|\s+)", out[i0:])
    if m and out[i0 + m.end():].strip():
        tokens.append({"text": t[i0:i0 + m.end()].strip(), "start": i0, "end": i0 + m.end(),
                       "role": "mark"})
        out = out[:i0] + " " * m.end() + out[i0 + m.end():]
    j0 = len(out.rstrip())
    m = re.search(r"(?:\s*-\s*|\s+)OH$", out[:j0])
    if m and out[:m.start()].strip():
        tokens.append({"text": t[m.start():j0].strip(), "start": m.start(), "end": j0,
                       "role": "mark"})
        out = out[:m.start()] + " " * (j0 - m.start()) + out[j0:]
    return out


def _name_starting(t: str, i: int, prefix: str) -> bool:
    """Whether a library name that begins with ``prefix`` matches ``t`` at ``i``."""
    for j, _e in _EXACT.matches(t, i):
        if t[i:j].startswith(prefix):
            return True
    low = t.lower()
    for j, _e in _FOLDED.matches(low, i):
        if low[i:j].startswith(prefix):
            return True
    return False


def _candidates(t: str, low: str, i: int, user: _Trie) -> list[tuple[int, tuple]]:
    """Every name matching at ``i``; a user name hides a library end group of the same span."""
    mine = user.matches(low, i)
    spans = {j for j, _e in mine}
    lib = [(j, e) for j, e in _EXACT.matches(t, i) + _FOLDED.matches(low, i)
           if not (e[0] == "end" and j in spans)]
    return lib + mine


def _sep_only_suffix(t: str) -> list[bool]:
    """``out[j]``: whether ``t[j:]`` holds only separators."""
    n = len(t)
    out = [False] * (n + 1)
    out[n] = True
    for j in range(n - 1, -1, -1):
        out[j] = out[j + 1] and t[j] in SEPARATORS
    return out


def _segment(t: str, user: _Trie) -> tuple[list | None, list | None]:
    """The preferred segmentation of ``t`` (a list of tokens) and, where a second one of equal
    preference exists, that one; (None, None) when the text has none.

    A token is (kind, ref, start, end): kinds res, plain, bbdep, sfx (residues), end, user
    (end groups), unknown (an undefined end group at the start or the end), star, code
    (``/.../``), gopen (``d(``/``r(``), gclose. Costs: an end group anywhere but first or last
    10, an unknown end group 100 plus its length, a 2'-OMe suffix token (``Am``) 1, or -1 right
    after a cap."""
    n = len(t)
    low = t.lower()
    tail_ok = _sep_only_suffix(t)
    first_content = 0
    while first_content < n and t[first_content] in SEPARATORS:
        first_content += 1
    last_content = n
    while last_content > 0 and t[last_content - 1] in SEPARATORS:
        last_content -= 1
    # state: (pos, seen content, after cap); value: [cost, ways, [(prev_state, token)...]]
    best: dict[tuple, list] = {(0, False, False): [0, 1, []]}

    def relax(state, cost, ways, prev, tok):
        cur = best.get(state)
        if cur is None or cost < cur[0]:
            best[state] = [cost, ways, [(prev, tok)]]
        elif cost == cur[0]:
            cur[1] = min(2, cur[1] + ways)
            if len(cur[2]) < 2:
                cur[2].append((prev, tok))

    for i in range(n):
        cands = None
        for seen in (False, True):
            for cap in (False, True):
                st = (i, seen, cap)
                cur = best.get(st)
                if cur is None:
                    continue
                cost, ways = cur[0], cur[1]
                c = t[i]
                if c in SEPARATORS:
                    relax((i + 1, seen, cap), cost, ways, st, None)
                    continue
                if c == "*":
                    relax((i + 1, seen, False), cost, ways, st, ("star", "*", i, i + 1))
                    continue
                if c == "/":
                    j = t.find("/", i + 1)
                    if j > i + 1:
                        relax((j + 1, True, False), cost, ways, st, ("code", t[i + 1:j], i, j + 1))
                    continue
                if c in "dr" and t[i + 1:i + 2] == "(":
                    relax((i + 2, seen, False), cost, ways, st, ("gopen", c, i, i + 2))
                if c == ")":
                    relax((i + 1, seen, False), cost, ways, st, ("gclose", ")", i, i + 1))
                if cands is None:
                    cands = _candidates(t, low, i, user)
                for j, (kind, ref) in cands:
                    tok = (kind, ref, i, j)
                    if kind in ("end", "user"):
                        placed = (not seen) or tail_ok[j]
                        relax((j, True, ref in _CAPS), cost + (0 if placed else 10), ways, st, tok)
                    elif kind == "sfx":
                        relax((j, True, False), cost + (-1 if cap else 1), ways, st, tok)
                    else:
                        relax((j, True, False), cost, ways, st, tok)
                # an undefined end group: the first chunk's head, or the last chunk's tail
                if not seen and i == first_content:
                    # the whole first chunk, or a head followed by a prefixed token (GalNAcdMeC)
                    k = i
                    while k < n and t[k] not in SEPARATORS and t[k] not in "*/" and k - i < _MAX_UNKNOWN:
                        k += 1
                        nxt = t[k:k + 1]
                        if k - i >= 2 and (not nxt or nxt in SEPARATORS or nxt in "*/"
                                           or nxt.islower() or nxt in "+["):
                            relax((k, True, False), cost + 100 + (k - i), ways, st,
                                  ("unknown", t[i:k], i, k))
                if seen and 2 <= last_content - i <= _MAX_UNKNOWN:
                    # the whole last chunk, or a tail that starts upper case and holds a lower
                    # case letter or a digit (dCChol)
                    span = t[i:last_content]
                    whole = t[i - 1] in SEPARATORS or t[i - 1] in "*/"
                    if not any(ch in SEPARATORS or ch in "*/" for ch in span) and (
                            whole or (span[0].isupper()
                                      and any(ch.islower() or ch.isdigit() for ch in span))):
                        relax((last_content, True, False), cost + 100 + len(span), ways, st,
                              ("unknown", span, i, last_content))
    finals = [(st, v) for st, v in best.items() if st[0] == n]
    if not finals:
        return None, None
    low_cost = min(v[0] for _st, v in finals)
    ends = [(st, v) for st, v in finals if v[0] == low_cost]
    total_ways = min(2, sum(v[1] for _st, v in ends))

    def walk(st, pick_alt: bool) -> list:
        """Tokens back from ``st``; with ``pick_alt``, the second entry at the latest state
        on the path that has two."""
        toks = []
        alt_used = not pick_alt
        while True:
            entries = best[st][2]
            if not entries:
                break
            if not alt_used and len(entries) > 1:
                prev, tok = entries[1]
                alt_used = True
            else:
                prev, tok = entries[0]
            if tok is not None:
                toks.append(tok)
            st = prev
        toks.reverse()
        return toks

    primary = walk(ends[0][0], False)
    if total_ways < 2:
        return primary, None
    if len(ends) > 1:
        alt = walk(ends[1][0], False)
    else:
        alt = walk(ends[0][0], True)
    return primary, alt


def _best_effort(t: str, user: _Trie) -> list[tuple]:
    """Left to right by longest match, separators skipped; text that matches nothing is an
    unknown token up to the next separator, '*' or '/'."""
    out = []
    n = len(t)
    low = t.lower()
    i = 0
    while i < n:
        c = t[i]
        if c in SEPARATORS:
            i += 1
            continue
        if c == "*":
            out.append(("star", "*", i, i + 1))
            i += 1
            continue
        if c == "/":
            j = t.find("/", i + 1)
            if j < 0:
                out.append(("open_code", t[i + 1:], i, n))
                break
            out.append(("code", t[i + 1:j], i, j + 1))
            i = j + 1
            continue
        if c in "dr" and t[i + 1:i + 2] == "(":
            out.append(("gopen", c, i, i + 2))
            i += 2
            continue
        if c == ")":
            out.append(("gclose", ")", i, i + 1))
            i += 1
            continue
        cands = _candidates(t, low, i, user)
        if cands:
            j, (kind, ref) = max(cands, key=lambda x: x[0])
            out.append((kind, ref, i, j))
            i = j
            continue
        j = i + 1
        while j < n and t[j] not in SEPARATORS and t[j] not in "*/":
            j += 1
        out.append(("unknown", t[i:j], i, j))
        i = j
    return out


# ---------------------------------------------------------------------------- reading
def _meaning(toks: list) -> tuple:
    return tuple((k, r) for k, r, _s, _e in toks if k not in ("gopen", "gclose"))


def _canon(toks: list) -> str:
    out = []
    for k, r, _s, _e in toks:
        if k in ("res", "sfx"):
            out.append(r)
        elif k in ("plain", "bbdep", "user", "unknown"):
            out.append(r)
        elif k == "end":
            out.append(r)
        elif k == "star":
            out.append("*")
        elif k == "code":
            out.append(f"/{r}/")
    return " ".join(out)


def _q(text: str, limit: int = 24) -> str:
    """A token as echoed in a message: cut to ``limit`` characters."""
    return text if len(text) <= limit else text[:limit] + "…"


def _unknown_hint(text: str) -> str:
    lowered = _CASE_HINT.get(text.lower())
    if lowered and lowered != text:
        return f"记号区分大小写：是否指 '{lowered}'？"
    return ("修饰核苷酸可写成 dMeC（5-甲基-dC）、mA 或 oA（2'-OMe）、fA（2'-F）、+A（LNA）、"
            "eA（MOE）等，见“可用的记号”。")


def _unknown_messages(text: str, start: int, where: str) -> str:
    """The message for one unrecognized token."""
    pos = start + 1
    if "5'" in text or "3'" in text:
        return "'5''/'3'' 标记只能出现在序列两端。"
    if text == "Y":
        return "'Y' 可能指简并碱基（C/T）或假尿苷：假尿苷请写成 Ψ 或 psi。"
    if len(text) == 1 and text in IUPAC:
        return (f"'{_q(text)}' 是简并碱基代码（{IUPAC[text]}）：一个位置没有确定的组成，无法计算质量；"
                "请写出确定的碱基。")
    if len(text) == 1 and text.islower() and text.isalpha():
        return (f"'{_q(text)}'：小写字母单独出现时不表示核苷酸（有些写法用小写表示 2'-OMe 等修饰）；"
                "请写成明确的记号，如 dA、mA。")
    if text == "6mA":
        return ("'6mA' 可指 DNA 中的 N6-甲基脱氧腺苷，也可指 RNA 中的 m6A；库中只有 m6A（RNA），"
                "请写明，或用 SMILES 定义。")
    if text.startswith("+"):
        return "'+' 只能直接写在碱基字母或 MeC 前（表示 LNA，例如 +A、+MeC）。"
    hint = _CASE_HINT.get(text.lower())
    if hint and hint != text:
        return f"无法识别的记号 '{_q(text)}'（第 {pos} 个字符起）。记号区分大小写：是否指 '{hint}'？"
    if where in ("5'", "3'") and len(text) >= 2:
        side = "开头" if where == "5'" else "末尾"
        return (f"序列{side}的 '{_q(text)}' 不是库中的核苷酸或端基：如为端基（偶联物），请在“端基定义”中"
                f"以名称 '{_q(text)}' 定义（SMILES、R 的分子式、净增组成或质量）。")
    return f"无法识别的记号 '{_q(text)}'（第 {pos} 个字符起）。" + _unknown_hint(text)


def read(text, *, backbone: str | None = None, user_names=(), convention: str = "star_ps",
         rna_ends=()) -> dict:
    """Read a sequence in the token notation (see :func:`_read`); each message once, at most
    :data:`MAX_MESSAGES` of them."""
    res = _read(text, backbone=backbone, user_names=user_names, convention=convention,
                rna_ends=rna_ends)
    res["errors"][:] = cap_messages(res["errors"])
    res["warnings"][:] = cap_messages(res["warnings"])
    return res


def _read(text, *, backbone: str | None = None, user_names=(), convention: str = "star_ps",
          rna_ends=()) -> dict:
    """Read a sequence in the token notation.

    ``backbone`` is the backbone the spec gives ("dna", "rna" or None: inferred from plain T or
    U); ``user_names`` the end-group names the spec defines; ``convention`` what ``*`` marks
    ("star_ps": PS, unmarked PO; "star_po": PO, unmarked PS); ``rna_ends`` the RNA-only end
    groups given in the 5'/3' fields (as typed), which weigh on the backbone as such a group
    written in the sequence does.

    Returns a dict: ``ok``, ``errors`` and ``warnings`` (Chinese), ``normalized``, ``tokens``
    (``{text, start, end, role, ref}`` for the page's preview: role residue, end5, end3, star,
    mark, group or unknown), ``units`` (``{id, text, start, end}`` in 5'->3' order),
    ``stars`` (per linkage: marked), ``linkages`` ("PS"/"PO" per linkage), ``five`` and
    ``three`` (the end-group tokens: ``{kind: library|user|unknown, ref, text, start, end}``
    or None), ``unknown_tokens``, ``backbone`` (the sugar of plain letters), ``backbone_given``
    and ``evidence`` (whether the text holds anything only this reader knows)."""
    errors: list[str] = []
    warnings: list[str] = []
    t = normalize(text)
    res = {"ok": False, "errors": errors, "warnings": warnings, "normalized": t, "tokens": [],
           "units": [], "stars": [], "linkages": [], "five": None, "three": None,
           "unknown_tokens": [], "backbone": backbone or "dna", "backbone_given": bool(backbone),
           "evidence": False}
    if not t:
        errors.append("请输入核酸序列。")
        return res
    if len(t) > MAX_TEXT:
        errors.append(f"序列过长（{len(t)} 个字符，最多 {MAX_TEXT}）。")
        return res
    user = user_trie(user_names)
    marks: list[dict] = []
    if re.search(r"(?:^|[\s*/])6mA", t):
        errors.append(_unknown_messages("6mA", t.find("6mA"), "internal"))
    body = _cut_marks(t, errors, marks)
    toks, alt = _segment(body, user)
    effort = _best_effort(body, user)
    res["evidence"] = (_evidence(t, toks, body) if toks is not None
                       else _evidence(t, effort, body, whole=False))
    if errors:
        res["tokens"] = _preview(t, effort, marks, None, None)
        return res
    if toks is None:
        _explain_failure(body, effort, errors)
        res["tokens"] = _preview(t, effort, marks, None, None)
        content = [x for x in effort if x[0] not in ("star", "gopen", "gclose")]
        has_unit = any(x[0] in _UNIT_KINDS for x in content)
        for x in effort:
            if x[0] == "unknown":
                where = ("5'" if has_unit and x is content[0] else
                         "3'" if has_unit and x is content[-1] else "internal")
                res["unknown_tokens"].append({"text": x[1], "start": x[2], "end": x[3],
                                              "where": where,
                                              "hint_zh": _unknown_messages(x[1], x[2], where)})
        return res
    if alt is not None and _meaning(alt) != _meaning(toks):
        a, b = _diff_span(toks, alt)
        span = body[a:b].strip() or body.strip()
        errors.append(f"'{_q(span, 40)}' 有多种读法：{_canon(_window(toks, a, b))}；"
                      f"{_canon(_window(alt, a, b))}。请用空格分开，或改用明确的记号。")
        res["tokens"] = _preview(t, toks, marks, None, None)
        return res
    _structure(body, toks, res, user_names, convention, backbone, rna_ends)
    res["tokens"] = _preview(t, toks, marks, res.get("_five_tok"), res.get("_three_tok"),
                             res.get("_unit_index"))
    res.pop("_five_tok", None)
    res.pop("_three_tok", None)
    res.pop("_unit_index", None)
    res["ok"] = not errors
    return res


def _window(toks: list, a: int, b: int) -> list:
    return [x for x in toks if x[3] > a and x[2] < b]


def _diff_span(t1: list, t2: list) -> tuple[int, int]:
    """The character span where two segmentations differ."""
    i = 0
    while i < min(len(t1), len(t2)) and t1[i] == t2[i]:
        i += 1
    j1, j2 = len(t1) - 1, len(t2) - 1
    while j1 >= i and j2 >= i and t1[j1] == t2[j2]:
        j1 -= 1
        j2 -= 1
    starts = [x[2] for x in t1[i:j1 + 1]] + [x[2] for x in t2[i:j2 + 1]]
    ends = [x[3] for x in t1[i:j1 + 1]] + [x[3] for x in t2[i:j2 + 1]]
    if not starts:
        return 0, 0
    return min(starts), max(ends)


def _evidence(t: str, effort: list, body: str | None = None, whole: bool = True) -> bool:
    """Whether the text holds anything only the token reader knows: '/', '+', Ψ, a 5'/3' mark
    inside, an end-group name, a residue token the letter reader lacks. In a reading of the
    whole text (``body``: the text with its end marks blanked) also a d-prefixed residue (the
    letter reader takes those only as the whole text, ``dAdCdG``) and an unknown word of two
    or more characters standing alone at an end of a chain (``GalNAc dA dC``: an undefined
    end group). In a partial reading (``whole`` false) only a d-prefixed residue standing
    alone between separators counts (``dA dX dC``)."""
    if any(c in t for c in "/+Ψψ"):
        return True
    if "'" in re.sub(r"-?3'$", "", re.sub(r"^5'-?", "", t)):
        return True
    chain = any(x[0] in _UNIT_KINDS for x in effort)
    for k, r, s, e in effort:
        if body is not None and not whole:
            if k == "res" and body[s:s + 1] == "d" and (s == 0 or body[s - 1] in " *-") \
                    and (e == len(body) or body[e] in " *-"):
                return True
            continue
        if body is not None and k == "res" and body[s:s + 1] == "d":
            return True
        if body is not None and chain and k == "unknown" and e - s >= 2 \
                and (s == 0 or body[s - 1] == " ") and (e == len(body) or body[e] == " ") \
                and not _letter_typo(body[s:e]):
            return True
        if k == "gopen" and r == "r":
            return True
        if k in ("end", "user", "sfx", "code", "bbdep"):
            return True
        if k == "res" and r not in _LEGACY_TOKENS:
            return True
        if k == "plain" and r not in _LEGACY_TOKENS:
            return True
    return False


def _letter_typo(word: str) -> bool:
    """Whether a word reads as a group of one-letter residues but for one or two letters
    (``TCANGTAT``, ``AXGT``): a typo in plain letters, not an undefined end group."""
    if not (word.isascii() and word.isalpha() and (word.isupper() or word.islower())):
        return False
    bad = sum(1 for c in word.upper() if c not in "ACGTUI")
    return bad <= 2 and len(word) - bad >= bad


def cap_messages(msgs: list[str], limit: int = MAX_MESSAGES) -> list[str]:
    """Messages once each, at most ``limit`` of them, then how many more there are."""
    seen: set[str] = set()
    out = [m for m in msgs if not (m in seen or seen.add(m))]
    if len(out) > limit:
        out = out[:limit] + [f"另有 {len(out) - limit} 条提示未列出。"]
    return out


def _explain_failure(t: str, effort: list, errors: list[str]) -> None:
    """Messages for a text with no reading: unknown tokens, unclosed codes."""
    n0 = len(errors)
    content = [x for x in effort if x[0] not in ("star", "gopen", "gclose")]
    unknown = [x for x in effort if x[0] == "unknown"]
    has_unit = any(x[0] in _UNIT_KINDS for x in content)
    for k, _r, s, _e in effort:
        if k == "open_code":
            errors.append(f"修饰代码缺少结尾的 '/'（第 {s + 1} 个字符起）。")
    shown = 0
    for x in unknown:
        if shown >= 5:
            break
        where = "internal"
        if has_unit and x is content[0]:
            where = "5'"
        elif has_unit and x is content[-1]:
            where = "3'"
        errors.append(_unknown_messages(x[1], x[2], where))
        shown += 1
    if len(unknown) > shown:
        errors.append(f"另有 {len(unknown) - shown} 处无法识别的记号。")
    if len(errors) == n0:
        errors.append("无法识别序列的写法：请检查记号之间的分隔，或改用明确的记号（见“可用的记号”）。")


def _resolve_code(code: str, user_names) -> tuple:
    """A vendor code: ("res"|"end"|"user", ref) or ("badcode", code)."""
    v = _VENDOR.get(code.lower())
    if v:
        return v
    for nm in user_names:
        if nm.lower() == code.lower():
            return ("user", nm)
    return ("badcode", code)


def _structure(t: str, toks: list, res: dict, user_names, convention: str,
               backbone: str | None, rna_ends=()) -> None:
    """Units, linkages and end groups of a segmentation; errors for misplaced tokens."""
    errors, warnings = res["errors"], res["warnings"]
    items = []  # (kind, ref, start, end, text, vendor)
    for k, r, s, e in toks:
        vendor = False
        if k == "code":
            vendor = True
            k, r = _resolve_code(r, user_names)
        items.append([k, r, s, e, t[s:e], vendor])
    content_idx = [i for i, x in enumerate(items) if x[0] not in ("star", "gopen", "gclose")]
    five = three = None
    if not any(x[0] in _UNIT_KINDS for x in items):  # no chain: nothing to call an end group
        content_idx = [i for i in content_idx if items[i][0] == "end"]
    if content_idx:
        first, last = items[content_idx[0]], items[content_idx[-1]]
        if first[0] in ("end", "user", "unknown") or (first[0] == "badcode"):
            five = content_idx[0]
        if len(content_idx) > 1 and (last[0] in ("end", "user", "unknown")
                                     or last[0] == "badcode"):
            three = content_idx[-1]
        elif len(content_idx) == 1 and five is not None and first[0] == "end" \
                and "5'" not in END_BY_ID[first[1]]["ends"]:
            three, five = five, None
    for idx, where in ((five, "5'"), (three, "3'")):
        if idx is None:
            continue
        k, r, s, _e, text, vendor = items[idx]
        if k == "badcode":
            hint = _badcode_hint(r)
            errors.append(f"无法识别的修饰代码 /{_q(r)}/。" + hint)
            res["unknown_tokens"].append({"text": text, "start": s, "end": _e, "where": where,
                                          "hint_zh": hint})
        elif k == "unknown":
            msg = _unknown_messages(r, s, where)
            errors.append(msg)
            res["unknown_tokens"].append({"text": r, "start": s, "end": _e, "where": where,
                                          "hint_zh": msg})
        elif k == "end":
            ends = END_BY_ID[r]["ends"]
            if where not in ends:
                errors.append(f"端基 '{_q(text)}' 只能用于 {ends[0]} 端。")
            elif not vendor and text[:2] in ("5'", "3'") and text[:2] != where:
                # an alias that names the other end (5'-p written at the 3' end)
                other = where + text[2:]
                fit = other if any(a == other for a in end_group_tokens(r)) else end_group_tokens(r)[1]
                side = "开头" if where == "5'" else "末尾"
                errors.append(f"端基 '{_q(text)}' 写明是 {text[:2]} 端的，却写在序列{side}（{where} 端）："
                              f"{where} 端请写成 '{_q(fit)}'。")
        if vendor and k != "badcode":
            code = text.strip("/")
            if code[:1] == "5" and where != "5'":
                errors.append(f"修饰代码 /{_q(code)}/ 只能用于5' 端。")
            elif code[:1] == "3" and where != "3'":
                errors.append(f"修饰代码 /{_q(code)}/ 只能用于3' 端。")
            elif code[:1].lower() == "i":
                errors.append(f"修饰代码 /{_q(code)}/ 只能用于链中间。")
    res["_five_tok"] = five
    res["_three_tok"] = three
    # chain units, groups and stars
    units: list[dict] = []
    unit_index: dict[int, int] = {}
    stars_between: list[int] = []
    pending_stars = 0
    stars_before_first = 0
    group = None
    group_units = 0
    unit_items = [i for i, x in enumerate(items) if x[0] in _UNIT_KINDS]
    first_unit = unit_items[0] if unit_items else len(items)
    last_unit = unit_items[-1] if unit_items else -1
    for i, (k, r, s, e, text, vendor) in enumerate(items):
        if i in (five, three):
            if pending_stars and i == three and units:
                errors.append(f"'*' 位于端基 '{_q(text)}' 与核苷酸之间：端基与链之间的连接属于端基本身"
                              "（例如 5'-硫代磷酸请选端基“硫代磷酸”），不能用 '*' 标记。")
                pending_stars = 0
            continue
        if k == "star":
            pending_stars += 1
            if not units:
                stars_before_first += 1
            continue
        if k == "gopen":
            if group is not None:
                errors.append("'d(' 或 'r(' 不能嵌套。")
            group, group_units = r, 0
            continue
        if k == "gclose":
            if group is None:
                errors.append(f"多余的 ')'（第 {s + 1} 个字符）。")
            elif not group_units:
                errors.append(f"'{group}(' 与 ')' 之间没有核苷酸。")
            group = None
            continue
        if k in ("end", "user", "unknown", "badcode"):
            if k == "badcode":
                errors.append(f"无法识别的修饰代码 /{_q(r)}/。链中间只接受库中的修饰核苷酸和间隔臂"
                              "（如 /iMe-dC/、/iSpC3/、/i2FU/）。")
            elif k == "unknown":
                msg = _unknown_messages(r, s, "internal")
                errors.append(msg)
                res["unknown_tokens"].append({"text": r, "start": s, "end": e,
                                              "where": "internal", "hint_zh": msg})
            elif i < first_unit and five is not None:
                errors.append(f"5' 端写了两个端基（'{_q(items[five][4])}' 和 '{_q(text)}'）：每端只能有一个"
                              "端基；组合结构请定义为一个端基。")
            elif i > last_unit and three is not None:
                errors.append(f"3' 端写了两个端基（'{_q(text)}' 和 '{_q(items[three][4])}'）：每端只能有一个"
                              "端基；组合结构请定义为一个端基。")
            elif k == "end" and r == "phosphate" and text == "p":
                errors.append("'p' 只能写在序列开头（5'-磷酸）或末尾（3'-磷酸）。")
            else:
                errors.append(f"链中间的 '{_q(text)}' 不是核苷酸或间隔臂：端基只能写在 5' 端或 3' 端；"
                              "链中间只接受库中的核苷酸和间隔臂（SpC3、Sp9、Sp18、dSpacer）。")
            continue
        # a chain unit
        if units:
            if pending_stars > 1:
                errors.append(f"同一个连接标了两个 '*'（第 {len(units)} 个连接）。")
            stars_between.append(min(pending_stars, 1))
        pending_stars = 0
        unit_index[i] = len(units)
        units.append({"kind": k, "ref": r, "start": s, "end": e, "text": text,
                      "group": group, "vendor": vendor})
        if group is not None:
            group_units += 1
    if group is not None:
        errors.append("'d(' 或 'r(' 缺少对应的 ')'。")
    if stars_before_first:
        if five is not None:
            errors.append(f"'*' 位于端基 '{_q(items[five][4])}' 与核苷酸之间：端基与链之间的连接属于端基本身"
                          "（例如 5'-硫代磷酸请选端基“硫代磷酸”），不能用 '*' 标记。")
        else:
            errors.append("第一个核苷酸前的 '*' 没有对应的连接（'*' 标记它前后两个核苷酸之间的连接）。")
    if pending_stars and units:
        errors.append("最后一个核苷酸后的 '*' 没有对应的连接。")
    if not units:
        if not res["unknown_tokens"]:
            errors.append("序列中没有核苷酸。")
        return
    res["_unit_index"] = unit_index
    # vendor codes of residues: /52FU/ is the first nucleotide, /32FG/ the last
    for i, u in enumerate(units):
        code = u["text"].strip("/")
        if not u["vendor"] or code[:1] not in "53":
            continue
        if code[0] == "5" and (i != 0 or five is not None):
            errors.append(f"修饰代码 /{_q(code)}/ 表示 5' 端的第一个核苷酸，只能写在序列开头。")
        elif code[0] == "3" and (i != len(units) - 1 or three is not None):
            errors.append(f"修饰代码 /{_q(code)}/ 表示 3' 端的最后一个核苷酸，只能写在序列末尾。")
    # sugars of plain letters and of the backbone-dependent names (MeC, m5C, m5U, m6A): the
    # spec's backbone, else plain T/U, else the other nucleotides of the chain
    plain_outside = [u for u in units if u["kind"] in ("plain", "bbdep") and u["group"] is None]
    letters = {u["ref"] for u in plain_outside if u["kind"] == "plain"}
    fixed = [RESIDUE_BY_ID[u["ref"]]["group"] for u in units if u["kind"] in ("res", "sfx")]
    has_dna, has_rna = "dna" in fixed, "rna" in fixed
    rna_marks = [u["text"] for u in units if u["kind"] == "res" and u["ref"] in RNA_ONLY]
    rna_marks += [items[i][4] for i in (five, three)
                  if i is not None and items[i][0] == "end" and items[i][1] in RNA_ENDS]
    rna_marks += [x for x in rna_ends if x not in rna_marks]
    bb = backbone
    if not bb:
        if "T" in letters and "U" in letters:
            errors.append("序列中同时有 T 和 U：请选择骨架（DNA 或 RNA）。")
            bb = "dna"
        elif "U" in letters:
            bb = "rna"
        elif "T" in letters:
            bb = "dna"
        elif (has_rna or rna_marks) and not has_dna:
            bb = "rna"
            if plain_outside:
                shown = rna_marks or [u["text"] for u in units if u["kind"] in ("res", "sfx")
                                      and RESIDUE_BY_ID[u["ref"]]["group"] == "rna"]
                warnings.append("未指定骨架：序列中有 RNA 核苷酸或端基（"
                                + "、".join(f"'{_q(x)}'" for x in shown[:3])
                                + "），普通字母按 RNA 计算。")
        elif has_dna and not (has_rna or rna_marks):
            bb = "dna"
        else:
            bb = "dna"
            if plain_outside:
                warnings.append("未指定骨架，序列中也没有 T 或 U：按 DNA 计算。")
    elif bb == "dna" and plain_outside and rna_marks and "T" not in letters:
        errors.append(f"序列中有 RNA 特有的 '{_q(rna_marks[0])}'，而普通字母（及 MeC、m5C 等）按 DNA"
                      "（脱氧核糖）计算：如为 RNA，请把骨架改为 RNA；如确为 DNA/RNA 嵌合，请把这些"
                      "字母写成 dA、dC 等明确的记号。")
    res["backbone"] = bb
    bad_t = bad_u = False
    bad_m6a = []
    for u in units:
        sugar = {"d": "dna", "r": "rna"}.get(u["group"] or "", bb)
        if u["kind"] == "plain":
            rid = _PLAIN[sugar].get(u["ref"])
            if rid is None:
                if u["ref"] == "T":
                    bad_t = True
                else:
                    bad_u = True
            u["id"] = rid
        elif u["kind"] == "bbdep":
            u["id"] = _BBDEP[u["ref"]][sugar]
            if u["id"] is None:
                bad_m6a.append(u["text"])
        else:
            u["id"] = u["ref"]
    if bad_t:
        errors.append("RNA 骨架中的 'T'：请写成 dT（脱氧胸苷）或 m5U（5-甲基尿苷），或把骨架改为 DNA。")
    if bad_u:
        errors.append("DNA 骨架中的 'U'：请写成 dU（脱氧尿苷）或 rU，或把骨架改为 RNA。")
    if bad_m6a:
        errors.append(f"DNA 中的 '{_q(bad_m6a[0])}'：库中只有 RNA 的 N6-甲基腺苷（rm6A）。如为 RNA，请写成 "
                      "rm6A 或把骨架改为 RNA；DNA 中的 N6-甲基脱氧腺苷请写成 dA，并在附加组成中加 CH2。")
    # 'mC' among DNA: 2'-OMe-C or 5-Me-dC (spacers and other bare 'mC' give no context)
    bare = [u for u in units if u.get("id") == "mC" and u["text"].strip("[]") == "mC"]
    others = [u for u in units if u not in bare
              and RESIDUE_BY_ID.get(u.get("id") or "", {}).get("group") not in (None, "spacer")]
    if bare and others and all(RESIDUE_BY_ID[u["id"]]["group"] == "dna" for u in others):
        errors.append(MC_AMBIGUOUS)
    _run_together_m(items, warnings)
    # literal LNA/MOE C and U
    n_lna = sum(1 for u in units if u.get("id") in _LNA_LITERAL and u["text"] in _LNA_LITERAL[u["id"]])
    if n_lna:
        warnings.append(f"{n_lna} 个 LNA 胞嘧啶按未甲基化的 C 计算；如为 5-甲基-C，请写成 +MeC"
                        "（每个 +14.016 Da）。")
    n_moe = sum(1 for u in units if u.get("id") in _MOE_LITERAL and u["text"] in _MOE_LITERAL[u["id"]])
    if n_moe:
        warnings.append(f"{n_moe} 个 MOE 胞嘧啶或尿嘧啶按未甲基化的碱基计算；如为 5-甲基-C 或 T，请写成 "
                        "eMeC 或 eT（每个 +14.016 Da）。")
    res["units"] = [{"id": u.get("id"), "text": u["text"], "start": u["start"], "end": u["end"],
                     "vendor": u["vendor"]} for u in units]
    res["stars"] = [bool(x) for x in stars_between]
    star_kind, other = ("PS", "PO") if convention == "star_ps" else ("PO", "PS")
    res["linkages"] = [star_kind if x else other for x in stars_between]
    for idx, key in ((five, "five"), (three, "three")):
        if idx is None:
            continue
        k, r, s, e, text, vendor = items[idx]
        kind = {"end": "library", "user": "user"}.get(k, "unknown")
        res[key] = {"kind": kind, "ref": r, "text": text, "start": s, "end": e, "vendor": vendor}


MC_AMBIGUOUS = ("'mC' 在 DNA 序列中有两种可能：2'-OMe-C（残基 319.06 Da）或 5-甲基-dC（残基 303.06 Da）；"
                "请写成 oC 或 2'-OMe-C，或写成 dMeC。")


def _badcode_hint(code: str) -> str:
    """What to do about an unknown vendor code at an end: a code that ends in a base letter is
    most likely a modified nucleotide, not an end group."""
    if re.fullmatch(r"[53i][A-Za-z0-9+-]*[ACGTU]", code):
        return ("这看起来是一个修饰核苷酸：请写成库中的记号（如 fU、mA、dMeC，见“可用的记号”）；"
                f"若确为端基，可在“端基定义”中以名称 '{_q(code)}' 定义。")
    return f"如为端基，可在“端基定义”中以名称 '{_q(code)}' 定义。"


_OME_PREFIX = re.compile(r"m[ACGU]")


def _run_together_m(items: list, warnings: list[str]) -> None:
    """A warning where a residue ending in a base letter is written right before a 2'-OMe
    token (``AmCmG``): the 'm' may belong to either nucleotide (A mC mG or Am Cm G). The two
    readings have the same composition, but different n-1 products."""
    runs = []
    i = 0
    units = [x for x in items if x[0] in _UNIT_KINDS]
    while i < len(units) - 1:
        a = units[i]
        j = i
        while (j + 1 < len(units) and units[j][3] == units[j + 1][2]
               and _OME_PREFIX.fullmatch(units[j + 1][4]) and units[j][4][-1:] in "ACGU"):
            j += 1
        if j > i and not _OME_PREFIX.fullmatch(a[4]):
            runs.append(units[i:j + 1])
        i = j + 1 if j > i else i + 1
    if not runs:
        return
    shown = []
    for run in runs[:3]:
        texts = [x[4] for x in run]
        alt = [texts[0] + "m"] + [t[1:] + "m" for t in texts[1:-1]] + [texts[-1][1:]]
        shown.append(f"'{''.join(texts)}' 读作 {' '.join(texts)}，也可读作 {' '.join(alt)}")
    warnings.append("；".join(shown) + "（连写时 'm' 可属于前一个或后一个核苷酸，即 2'-OMe 在哪一个上）："
                    "两种读法组成相同，但缺一个核苷酸的相关产物不同；已按前一种读取，如指后一种，"
                    "请用空格分开或写成明确的记号（如 oA、2'-OMe-A）。")


def _preview(t: str, toks: list, marks: list, five, three, unit_index=None) -> list[dict]:
    """The token list for the page: ``{text, start, end, role, ref}``."""
    out = [dict(m, ref=None) for m in marks]
    unit_index = unit_index or {}
    for i, (k, _r, s, e) in enumerate(toks):
        item = {"text": t[s:e], "start": s, "end": e, "ref": None}
        if k == "star":
            item["role"] = "star"
        elif k in ("gopen", "gclose"):
            item["role"] = "group"
        elif k in ("unknown", "open_code"):
            item["role"] = "unknown"
        elif i == five:
            item["role"], item["ref"] = "end5", "five_prime"
        elif i == three:
            item["role"], item["ref"] = "end3", "three_prime"
        elif i in unit_index:
            item["role"], item["ref"] = "residue", unit_index[i]
        elif k in ("res", "plain", "bbdep", "sfx"):
            item["role"] = "residue"
        elif k == "code":
            item["role"] = "residue"
        else:
            item["role"] = "unknown"
        if k == "code":
            item["vendor"] = True
        out.append(item)
    out.sort(key=lambda x: x["start"])
    return out
