"""Rows of a pasted table of oligonucleotides: name, sequence and mass of each row.

A table copied from a paper's supplement (a PDF copy, or tab-separated from a spreadsheet) is
split into rows; each row's sequence is read by the token notation (:mod:`.oligo_tokens`) and
computed by :func:`lcmsdeconv.chem.target.compute`, with the table's mass as the reference mass.
Header lines set the kind of the table's masses; a footnote that says what ``*`` marks is
reported as a hint and never switches the convention. A row whose sequence holds exactly one
undefined end-group name (a conjugate the paper names but does not draw) is computed without it,
and the net mass the table implies for it is reported. Pure Python (standard library and the
package): it runs in the browser too.
"""

from __future__ import annotations

import re
from collections.abc import Mapping

from . import oligo_tokens
from . import target as _target

#: longest pasted text (characters) and most rows read
MAX_TABLE_TEXT = 200_000
MAX_TABLE_ROWS = 200
#: most non-empty lines looked at, and most words a row's name may have (the split points tried)
MAX_TABLE_LINES = 1000
MAX_NAME_WORDS = 8

_HEADER = re.compile(r"\b(?:name|sequences?|mass|mw|avg|average|mono|monoisotopic|calc(?:ulated)?"
                     r"|found|observed|exact|molecular\s+weight|theor(?:etical)?)\b"
                     r"|序列|分子量|名称|质量|平均|单同位素|精确质量", re.I)
_AVG = re.compile(r"\bavg\b\.?|\baverage\b|\bmw\b|molecular\s+weight|平均|分子量", re.I)
_MONO = re.compile(r"\bmono(?:isotopic)?\b|\bexact\b|单同位素|精确质量", re.I)
# a footnote marker may stand right before the word (¹PO, ᵃPO; NFKC turns ¹ into 1)
_PO_WORD = re.compile(r"(?<![A-Za-z])PO(?![A-Za-z])|phosphodiester|磷酸二酯", re.I)
_PS_WORD = re.compile(r"(?<![A-Za-z])PS(?![A-Za-z])|phosphorothioate|硫代", re.I)
_NUMBER = re.compile(r"[+-]?(?:\d{1,3}(?:,\d{3})+(?:\.\d+)?|\d+(?:[.,]\d+)?)")
#: a number that is a mass, not part of a name (Spacer 18, Cap 0): decimals or three digits
_MASS_LIKE = re.compile(r"[+-]?(?:\d{3,}|\d[\d,]*[.,]\d+)")
#: a mass unit after a number (case kept: ``dA`` is a residue)
_UNIT = re.compile(r"\(?(?:Da|kDa|g/mol)\)?\.?")
_KIND_ZH = {"average": "平均", "mono": "单同位素"}
#: conjugates papers name without a structure: a row that starts with one keeps it in the
#: sequence (an undefined 5' end group), it is not the row's name
_CONJUGATE = re.compile(
    r"(?:tri-?)?galnac\d*|l96|(?:teg-?)?chol(?:esterol|esteryl)?(?:-?teg)?|toc(?:opherol)?"
    r"|palm(?:itoyl)?|c16|[56]?-?fam|cy[357](?:\.5)?|hex|tamra|rox|joe|bhq-?[123]|dabcyl"
    r"|biotin(?:-?teg)?|peg\d*|dbco|azide|alkyne|maleimide|vitamin-?e", re.I)
#: a word of plain one-letter residues (a row name such as 'CT' or 'TAG' reads as one)
_PLAIN_WORD = re.compile(r"[ACGTUI]+")


def _number(word: str) -> float | None:
    """A table number: ``1,234.56``, ``1234.56`` or ``1234,56`` (a comma before exactly three
    digits separates thousands); None for any other word."""
    w = word.strip()
    if not _NUMBER.fullmatch(w):
        return None
    if re.fullmatch(r"[+-]?\d{1,3}(?:,\d{3})+(?:\.\d+)?", w):
        w = w.replace(",", "")
    else:
        w = w.replace(",", ".")
    try:
        return float(w)
    except ValueError:
        return None


def _read(text: str, names: list[str], conv: str, backbone: str | None) -> dict:
    return oligo_tokens.read(text, backbone=backbone, user_names=names, convention=conv)


def _parse_sequence(text: str, names: list[str], conv: str, backbone: str | None):
    """(sequence, unknown) when ``text`` reads as a sequence: with no unknown token, or with
    exactly one unknown name at an end that reads once removed (``unknown``: ``{text, where}``
    and the sequence without it in ``rest``); None otherwise. A number is never a token."""
    words = text.split()
    if not words or _MASS_LIKE.fullmatch(words[0]) or _MASS_LIKE.fullmatch(words[-1]):
        return None
    r = _read(text, names, conv, backbone)
    if r["ok"] and r["units"]:
        return r["normalized"], None
    unk = r.get("unknown_tokens") or []
    if len(unk) == 1 and unk[0].get("where") in ("5'", "3'") and _number(unk[0]["text"]) is None \
            and not unk[0]["text"].startswith("*"):
        t = r["normalized"]
        rest = (t[:unk[0]["start"]] + t[unk[0]["end"]:]).strip(" -")
        r2 = _read(rest, names, conv, backbone) if rest else None
        if r2 and r2["ok"] and r2["units"]:
            return t, {"text": unk[0]["text"], "where": unk[0]["where"], "rest": r2["normalized"]}
    return None


def _readings(words: list[str], bounds: set[int] | None, names, conv, backbone) -> tuple:
    """The row numbers in front and the ways a line splits into name, sequence and numbers:
    ``[{j, name, seq, unknown, mass, others}]`` by the split point ``j`` (the name's words),
    the sequence running to the longest stretch that reads (up to a number, a tab cell's end
    or the line's end). The first reading, and the one after it when the first has no name,
    are enough to choose from. A name may hold numbers (``ASO 1``, ``SEQ ID NO: 5``); a tab
    line splits only between cells (``bounds``: the word index each cell starts at)."""
    pre: list[float] = []
    i = 0
    while i < len(words) - 1 and _number(words[i]) is not None:  # row numbers before the name
        pre.append(_number(words[i]))
        i += 1
    body = words[i:]
    stops = {x for x, w in enumerate(body) if _number(w) is not None} | {len(body)}
    if bounds is not None:
        stops |= {b - i for b in bounds if b - i > 0}
    out = []
    for j in range(min(len(body), MAX_NAME_WORDS + 1)):
        if bounds is not None and j and (j + i) not in bounds:
            continue
        if _number(body[j]) is not None or (j and body[j - 1].startswith("*")) \
                or (j and body[0].startswith("*")):
            continue
        for k in sorted((x for x in stops if x > j), reverse=True):
            got = _parse_sequence(" ".join(body[j:k]), names, conv, backbone)
            if got is None:
                continue
            nums = [v for v in (_number(_UNIT.sub("", w)) for w in body[k:]) if v is not None]
            out.append({"j": j, "name": " ".join(body[:j]), "seq": got[0], "unknown": got[1],
                        "mass": nums[0] if nums else None, "others": pre + nums[1:],
                        "first": body[0] if body else ""})
            break
        if out and (out[-1]["j"] > 0 or j > 0):
            break
    return pre, out


def _line_words(raw: str) -> tuple[list[str], set[int] | None]:
    """The words of a line (mass units dropped) and, for a tab-separated line, the word index
    each non-empty cell starts at."""
    if "\t" not in raw:
        words = [w for w in oligo_tokens.normalize(raw).split(" ") if w and not _UNIT.fullmatch(w)]
        return words, None
    words: list[str] = []
    bounds: set[int] = set()
    for cell in raw.split("\t"):
        c = oligo_tokens.normalize(cell)
        if _number(_UNIT.sub("", c).strip()) is not None:
            c = _UNIT.sub("", c).strip()
        ws = [w for w in c.split(" ") if w and not _UNIT.fullmatch(w)]
        if ws:
            bounds.add(len(words))
            words.extend(ws)
    return words, bounds


def _footnote(raw: str, shown: str):
    """The convention a footnote line states for '*' ("star_po"/"star_ps"), or None."""
    if "*" not in shown:
        return None
    po = _PO_WORD.search(shown) or _PO_WORD.search(raw)
    ps = _PS_WORD.search(shown) or _PS_WORD.search(raw)
    if not (po or ps):
        return None
    if po and ps:
        src = shown if _PO_WORD.search(shown) and _PS_WORD.search(shown) else raw
        star = src.index("*") if "*" in src else 0
        po, ps = _PO_WORD.search(src), _PS_WORD.search(src)
        if po is None or ps is None:
            return "star_po" if po else "star_ps"
        return "star_po" if abs(po.start() - star) <= abs(ps.start() - star) else "star_ps"
    return "star_po" if po else "star_ps"


def _mass_of(result: Mapping, kind: str) -> float | None:
    return result.get("average_mass" if kind == "average" else "mono_mass")


def _row_result(name: str, seq: str, unknown, mass, kind: str, base: dict) -> tuple[dict, dict]:
    """The row's spec and its result as the dialog shows it."""
    spec = dict(base, name=name or None, sequence=seq)
    if unknown is None and mass is not None:
        spec.update(reference_mass=mass, reference_mass_kind=kind)
    calc = dict(spec, sequence=unknown["rest"]) if unknown else spec
    r = _target.compute(calc)
    det = r.get("details") or {}
    links = det.get("linkages") or []
    out = {"ok": bool(r.get("ok")), "errors_zh": list(r.get("errors_zh") or []),
           "warnings_zh": list(r.get("warnings_zh") or []),
           "average_mass": r.get("average_mass"), "mono_mass": r.get("mono_mass"),
           "formula": r.get("formula"), "n_residues": det.get("n_residues"),
           "ps_count": det.get("ps_count"), "po_count": links.count("PO") if links else None,
           "delta_da": (det.get("reference") or {}).get("delta_da"), "unknown_end": None}
    if unknown is not None:
        m = _mass_of(r, kind) if r.get("ok") else None
        out["unknown_end"] = {"text": unknown["text"], "where": unknown["where"],
                              "implied_net": (mass - m) if (mass is not None and m is not None)
                              else None, "kind": kind}
    return spec, out


def _choose(no: int, pre, opts: list[dict], conj: set[str], named: bool, base: dict,
            kind: str) -> tuple[dict, str | None]:
    """The reading of a line and a note when the choice was not plain: a first word that may
    be the row's name or the sequence's start. ``named``: the row already has a name (from
    the line before)."""
    first = opts[0]
    alt = next((o for o in opts if o["j"] == 1), None)
    if first["j"] != 0 or alt is None:
        return first, None
    w = first["first"]
    unk = first["unknown"]
    if unk is not None and unk["where"] == "5'" and alt["unknown"] is None:
        # 'GalNAc dG …': a conjugate at the 5' end, or the row's name
        if named or _CONJUGATE.fullmatch(w) or w.lower() in conj:
            return first, None
        return alt, None
    if unk is None and _PLAIN_WORD.fullmatch(w) and not any(
            _PLAIN_WORD.fullmatch(x) for x in alt["seq"].replace("*", " ").split()):
        # 'CT dG dMeC …': plain letters before tokens of another style read as the name,
        # unless only the other reading gives the table's mass
        pick, why = alt, "按行名读取"
        mass = first["mass"]
        if mass is not None:
            fits = []
            for o in (first, alt):
                r = _target.compute(dict(base, sequence=o["seq"]))
                m = _mass_of(r, kind) if r.get("ok") else None
                fits.append(m is not None and abs(m - mass) <= _target._reference_tol(mass, kind))
            if fits[0] and not fits[1]:
                pick, why = first, "按表中质量读作序列的一部分"
            elif fits[1] and not fits[0]:
                why = "按表中质量读作行名"
        return pick, (f"第 {no} 行开头的 '{w}' 可读作行名，也可读作序列开头的普通字母：{why}，请核对。")
    return first, None


def rows(text, backbone: str | None = None, linkage_convention: str | None = None,
         end_groups: Mapping | None = None, mass_kind: str | None = None) -> dict:
    """The rows of a pasted table (see the module's description).

    A row is a name (optional), a sequence and a mass (optional), on one line or spread over
    several: a long sequence wrapped onto the next line (a nameless line, or one that starts
    with '*'), the name, the sequence and the mass each on a line of their own, or one word
    per line, as copies from a PDF give them. Tab-separated cells (a spreadsheet or a word
    processor's table) are joined into the sequence however the residues are spread over
    them.

    Returns ``ok``, ``errors_zh``, ``warnings_zh``, ``rows`` (``{line, name, sequence, mass,
    mass_kind, other_numbers, notes_zh, spec, result}``; ``result`` holds ``ok``,
    ``errors_zh``, ``warnings_zh``, ``average_mass``, ``mono_mass``, ``formula``,
    ``n_residues``, ``ps_count``, ``po_count``, ``delta_da`` (computed less the table's mass)
    and ``unknown_end`` (``{text, where, implied_net, kind}`` or None)), ``convention_hint``
    (from a footnote, or None), ``convention_check`` (rows whose mass the computation matches
    under each convention), ``mass_kind_hint`` and ``skipped_lines`` (``{line, text,
    reason_zh}``).
    """
    out = {"ok": False, "errors_zh": [], "warnings_zh": [], "rows": [], "convention_hint": None,
           "convention_check": {"star_ps": 0, "star_po": 0}, "mass_kind_hint": None,
           "skipped_lines": []}
    text = "" if text is None else str(text)
    if len(text) > MAX_TABLE_TEXT:
        out["errors_zh"].append(f"文本过长（最多 {MAX_TABLE_TEXT // 1000} KB）。")
        return out
    conv = str(linkage_convention or "star_ps").strip().lower()
    if conv not in ("star_ps", "star_po"):
        out["errors_zh"].append("连接约定（linkage_convention）只能是 star_ps 或 star_po。")
        return out
    bb = str(backbone).strip().lower() if backbone else None
    if bb not in (None, "dna", "rna"):
        out["errors_zh"].append("骨架只能是 DNA 或 RNA。")
        return out
    defs = dict(end_groups) if isinstance(end_groups, Mapping) else {}
    names = [str(k) for k in defs]
    kind_given = {"average": "average", "avg": "average", "平均": "average", "mono": "mono",
                  "monoisotopic": "mono", "单同位素": "mono"}.get(str(mass_kind or "").lower())
    kind = kind_given or "average"
    base: dict = {"kind": "oligo_sequence", "linkage_convention": conv}
    if bb:
        base["backbone"] = bb
    if defs:
        base["end_groups"] = defs

    # pass 1: what each line holds
    lines = []  # {no, kind: row|number|cont|text, shown, words, pre, opts}
    seen = 0
    skipped = out["skipped_lines"]
    for no, raw in enumerate(text.replace("\r\n", "\n").replace("\r", "\n").split("\n"), 1):
        if not raw.strip():
            continue
        seen += 1
        if seen > MAX_TABLE_LINES:
            out["warnings_zh"].append(f"文本行数过多：只看了前 {MAX_TABLE_LINES} 个非空行。")
            break
        shown = oligo_tokens.normalize(raw)[:120]
        words, bounds = _line_words(raw)
        pre, opts = _readings(words, bounds, names, conv, bb) if words else ([], [])
        item = {"no": no, "shown": shown, "words": words, "pre": pre, "opts": opts}
        if opts:
            item["kind"] = "row"
        elif words and all(_number(w) is not None for w in words):
            item["kind"] = "number"
        else:
            hint = _footnote(raw, shown)
            if hint is not None and not (words and words[0].startswith("*")
                                         and not re.search(r"[a-z]{4}", shown)):
                if out["convention_hint"] is None:
                    out["convention_hint"] = {"value": hint, "line": no, "text": shown}
                skipped.append({"line": no, "text": shown, "reason_zh": "表注"})
                continue
            if _HEADER.search(shown):
                if out["mass_kind_hint"] is None:
                    m_avg, m_mono = _AVG.search(shown), _MONO.search(shown)
                    m = m_avg or m_mono
                    if m_avg and m_mono:
                        m = m_avg if m_avg.start() <= m_mono.start() else m_mono
                    if m:
                        out["mass_kind_hint"] = {"value": "average" if m is m_avg else "mono",
                                                 "word": m.group(0)}
                skipped.append({"line": no, "text": shown, "reason_zh": "表头"})
                lines.append({"no": no, "kind": "break"})
                continue
            item["kind"] = "cont" if words and words[0].startswith("*") else "text"
        lines.append(item)
    if kind_given is None and out["mass_kind_hint"]:
        kind = out["mass_kind_hint"]["value"]
    with_mass = any(x["kind"] == "number" or (x["kind"] == "row" and x["opts"][0]["mass"] is not None)
                    for x in lines)
    # conjugates the table names unambiguously ('FLP GalNAc dG …')
    conj = {x["opts"][0]["unknown"]["text"].lower() for x in lines
            if x["kind"] == "row" and x["opts"][0]["j"] > 0 and x["opts"][0]["unknown"]
            and x["opts"][0]["unknown"]["where"] == "5'"}

    # pass 2: rows from lines
    built: list[dict] = []
    cur: dict | None = None

    def new(no: int, pre=()) -> dict:
        return {"lines": [no], "name": "", "conj": None, "seq": None, "unknown": None,
                "mass": None, "others": list(pre), "notes": []}

    def close() -> None:
        nonlocal cur
        if cur is not None:
            if cur["seq"] is not None:
                built.append(cur)
            else:
                for no in cur["lines"]:
                    t = next(x["shown"] for x in lines if x["no"] == no)
                    skipped.append({"line": no, "text": t, "reason_zh": "无法解析"})
        cur = None

    def join(extra: str):
        return _parse_sequence(cur["seq"] + " " + extra, names, conv, bb)

    def numbers_after(words: list[str]) -> tuple[list[str], list[float]]:
        k = next((x for x, w in enumerate(words) if _number(w) is not None), len(words))
        return words[:k], [v for v in (_number(w) for w in words[k:]) if v is not None]

    def take_mass(nums: list[float]) -> None:
        if nums:
            cur["mass"] = nums[0]
            cur["others"] += nums[1:]

    for idx, ln in enumerate(lines):
        if len(built) >= MAX_TABLE_ROWS:
            out["warnings_zh"].append(f"行数过多（最多 {MAX_TABLE_ROWS} 行），只解析了前 "
                                      f"{MAX_TABLE_ROWS} 行。")
            cur = None
            break
        k = ln["kind"]
        open_seq = cur is not None and cur["seq"] is not None and cur["mass"] is None
        if k == "break":
            close()
            continue
        if k == "number":
            nums = [_number(w) for w in ln["words"]]
            if open_seq:
                cur["lines"].append(ln["no"])
                take_mass(nums)
                close()
            elif cur is not None and cur["seq"] is None and not cur["name"]:
                cur["others"] += nums
                cur["lines"].append(ln["no"])
            else:
                close()
                cur = new(ln["no"], nums)
            continue
        if k == "cont":  # '*dA dT …': the rest of the row before
            seq_words, nums = numbers_after(ln["words"])
            got = join(" ".join(seq_words)) if open_seq and seq_words else None
            if got is not None:
                cur["seq"], cur["unknown"] = got
                cur["lines"].append(ln["no"])
                take_mass(nums)
                if cur["mass"] is not None:
                    close()
            else:
                skipped.append({"line": ln["no"], "text": ln["shown"], "reason_zh": "无法解析"})
            continue
        if k == "text":  # a name, a conjugate word on a line of its own, or a title
            words = ln["words"]
            one = len(words) == 1
            if open_seq and one and with_mass:
                nxt = lines[idx + 1] if idx + 1 < len(lines) else None
                if nxt is not None and nxt["kind"] == "number":
                    got = join(words[0])  # a 3' conjugate right before the mass
                    if got is not None:
                        cur["seq"], cur["unknown"] = got
                        cur["lines"].append(ln["no"])
                        continue
            if cur is not None and cur["seq"] is None and not cur["name"]:
                cur["name"] = " ".join(words)
                cur["lines"].append(ln["no"])
            elif cur is not None and cur["seq"] is None and one and cur["conj"] is None:
                cur["conj"] = words[0]
                cur["lines"].append(ln["no"])
            else:
                close()
                cur = new(ln["no"])
                cur["name"] = " ".join(words)
            continue
        # a line that reads as (part of) a row
        opts = ln["opts"]
        nameless = opts[0] if opts[0]["j"] == 0 else None
        if open_seq and nameless is not None and nameless["unknown"] is None and (
                with_mass or len(ln["words"]) == 1):  # one residue per line
            got = join(nameless["seq"])
            if got is not None:  # a wrapped row, or one residue per line
                cur["seq"], cur["unknown"] = got
                cur["lines"].append(ln["no"])
                take_mass([nameless["mass"]] if nameless["mass"] is not None else [])
                cur["others"] += nameless["others"]
                if cur["mass"] is not None:
                    close()
                continue
        if cur is not None and cur["seq"] is None and (cur["name"] or cur["conj"]) \
                and nameless is not None:
            seq = nameless["seq"]
            got = (_parse_sequence(cur["conj"] + " " + seq, names, conv, bb) if cur["conj"]
                   else (seq, nameless["unknown"]))
            if got is not None:  # the sequence of the name (and conjugate) on the lines before
                cur["seq"], cur["unknown"] = got
                cur["lines"].append(ln["no"])
                take_mass([nameless["mass"]] if nameless["mass"] is not None else [])
                cur["others"] += nameless["others"]
                if cur["mass"] is not None:
                    close()
                continue
        pre = cur["others"] if (cur is not None and cur["seq"] is None and not cur["name"]
                                 and not cur["conj"]) else []
        pre_lines = cur["lines"] if pre else []
        close()
        pick, note = _choose(ln["no"], ln["pre"], opts, conj, False, base, kind)
        cur = new(ln["no"], pre)
        cur["lines"] = pre_lines + [ln["no"]]
        cur["name"], cur["seq"], cur["unknown"] = pick["name"], pick["seq"], pick["unknown"]
        cur["others"] += pick["others"]
        if note:
            cur["notes"].append(note)
        take_mass([pick["mass"]] if pick["mass"] is not None else [])
        if cur["mass"] is not None:
            close()
    close()
    skipped.sort(key=lambda x: x["line"])

    for row in built:
        no, name, seq, unknown, mass = (row["lines"][0], row["name"], row["seq"], row["unknown"],
                                        row["mass"])
        spec, res = _row_result(name, seq, unknown, mass, kind, base)
        out["rows"].append({"line": no, "name": name or None, "sequence": seq, "mass": mass,
                            "mass_kind": kind, "other_numbers": row["others"],
                            "notes_zh": row["notes"], "spec": spec, "result": res})
        out["warnings_zh"].extend(row["notes"])
        if res["errors_zh"]:
            out["warnings_zh"].append(f"第 {no} 行：{res['errors_zh'][0]}")
        if unknown is not None:
            x = res["unknown_end"]["implied_net"]
            out["warnings_zh"].append(
                f"第 {no} 行的 '{unknown['text']}' 未定义：只计算了寡核苷酸部分"
                + (f"；按表中质量推得该端基净增约 {x:.2f} Da（{_KIND_ZH[kind]}）。"
                   if x is not None else "。"))
        elif mass is not None:
            for c in ("star_ps", "star_po"):
                r = res if c == conv else _target.compute(dict(spec, linkage_convention=c))
                m = _mass_of(r, kind) if r.get("ok") else None
                if m is not None and abs(m - mass) <= _target._reference_tol(mass, kind):
                    out["convention_check"][c] += 1
    if out["convention_hint"]:
        h = out["convention_hint"]
        out["warnings_zh"].append(
            f"表注（第 {h['line']} 行：'{h['text']}'）说明 '*' 表示 "
            + ("PO（磷酸二酯）" if h["value"] == "star_po" else "PS（硫代）") + "连接。")
    if out["mass_kind_hint"] and kind_given is None:
        h = out["mass_kind_hint"]
        out["warnings_zh"].append(f"表头中有 '{h['word']}'：表中质量按{_KIND_ZH[h['value']]}质量比较。")
    if not out["rows"]:
        out["errors_zh"].append("没有找到序列行：每行应包含名称（可选）、序列和质量（可选）。")
        return out
    out["ok"] = True
    return out
