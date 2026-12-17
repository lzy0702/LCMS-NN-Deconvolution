"""Report templates: what the Word, PDF and HTML reports hold and in what order.

A template is a JSON object (``schema`` :data:`SCHEMA`) that the browser's template editor writes
and :func:`lcmsdeconv.report.document.build_document` reads from ``options["template"]``:

- ``title``: the report's title (the export page's title, when given, wins);
- ``header_text`` and ``footer_text``: the page header and footer (the page number follows the
  footer);
- ``title_fields``: which rows of the title block are shown (:data:`TITLE_FIELDS`), and ``info``:
  rows of its own after them (``{"label", "value"}``);
- ``intro`` and ``closing``: text after the title block and at the end, a blank line between
  paragraphs;
- ``sections``: the order of the nine sections (:data:`SECTIONS`), each ``{"id", "include",
  "heading"}`` (an empty heading keeps the default), and ``numbering``: ``chinese`` (一、),
  ``arabic`` (1.) or ``none``;
- ``species_columns``: the columns of the species table, in order (:data:`SPECIES_COLUMNS`);
- ``signatures``: the roles of a signature table at the end (编制, 审核, 批准), none when empty.

Every text takes placeholders, ``{运行}``, ``{报告日期}`` and the others of :data:`PLACEHOLDERS`;
``{{`` and ``}}`` write a brace. :func:`check_template` reads a template as the report uses it and
says in Chinese what it left out; with no template (or :func:`default_template`) the report is the
one written before templates.
"""

from __future__ import annotations

import re

SCHEMA = "lcmsdeconv.report-template/1"

#: the sections in their default order: (id, default heading)
SECTIONS = (
    ("sample", "样品信息与理论值"),
    ("summary", "结果概要"),
    ("chromatograms", "色谱图与峰表"),
    ("species", "物种结果（最终）"),
    ("review", "审阅结论与备注"),
    ("judgements", "软件判别意见（逐物种）"),
    ("species_pages", "逐物种详情"),
    ("notes", "人工标注"),
    ("method", "处理方法与版本"),
)

#: the rows of the title block: (id, label)
TITLE_FIELDS = (
    ("run", "运行"),
    ("file", "文件"),
    ("fingerprint", "文件指纹 (SHA-256)"),
    ("method", "方法"),
    ("software", "软件"),
    ("basis", "主要计量基准"),
    ("reviewer", "审阅人"),
    ("status", "审阅状态"),
    ("review_updated", "审阅更新时间"),
    ("generated", "报告生成时间"),
)

#: the columns of the species table: (id, header, relative width, alignment). "area" takes the
#: basis in its header, "percent_final" the final percent's label; "target" is shown only where
#: the sample information gave a sequence to compare with
SPECIES_COLUMNS = (
    ("id", "编号", 0.55, "r"),
    ("name", "物种", 1.5, "l"),
    ("mass", "质量 (Da)", 1.15, "r"),
    ("rt", "RT (min)", 0.75, "r"),
    ("area", "面积", 1.15, "r"),
    ("percent_software", "软件 %", 0.8, "r"),
    ("percent_final", "最终 %", 1.05, "r"),
    ("charges", "电荷态", 0.8, "l"),
    ("judgement", "判别", 0.95, "l"),
    ("verdict", "审阅结论", 0.75, "l"),
    ("include", "计入总量", 0.7, "l"),
    ("target", "样品比对", 1.0, "l"),
    ("comment", "备注", 1.6, "l"),
)

#: the placeholders: name -> what it holds
PLACEHOLDERS = {
    "标题": "报告标题（标题本身不能用）",
    "运行": "运行名称",
    "文件": "数据文件名",
    "方法": "处理方法名称",
    "软件版本": "lcmsdeconv 版本",
    "审阅人": "审阅人（分析人员）",
    "报告日期": "生成报告的日期，如 2026-12-17",
    "报告时间": "生成报告的日期和时间",
    "审阅更新时间": "审阅最后更新的时间",
    "物种数": "物种总数",
    "已审数": "已审阅的物种数",
    "未审数": "未审阅的物种数",
    "确认数": "审阅确认的物种数",
    "否决数": "审阅否决的物种数",
    "存疑数": "审阅存疑的物种数",
    "计入数": "计入总量的物种数",
    "计量基准": "主要计量基准",
    "MS纯度": "MS 纯度（主成分 %），没有时为空",
    "UV纯度": "UV 纯度（主峰面积 %），没有时为空",
    "含量": "含量测定结果及单位，没有时为空",
    "分析窗口": "分析时间窗（min），没有时为空",
    "谱图解释率": "已报告物种解释的离子流比例（%），没有时为空",
}

NUMBERING = ("chinese", "arabic", "none")
CHINESE_NUMERALS = "一二三四五六七八九十"
#: limits: a text's characters, the rows of the title block's own, the signature roles
MAX_TEXT, MAX_INFO, MAX_SIGNATURES = 4000, 20, 6


def default_template() -> dict:
    """The template of the report written without one."""
    return {
        "schema": SCHEMA,
        "name": "默认模板",
        "title": "",
        "header_text": "",
        "footer_text": "{运行} · lcmsdeconv 报告",
        "title_fields": [k for k, _ in TITLE_FIELDS],
        "info": [],
        "intro": "",
        "sections": [{"id": k, "include": True, "heading": ""} for k, _ in SECTIONS],
        "numbering": "chinese",
        "species_columns": [k for k, *_ in SPECIES_COLUMNS],
        "closing": "",
        "signatures": [],
    }


def spec() -> dict:
    """What a template can hold, for the browser's editor (compared with its own copy in the
    tests)."""
    return {
        "schema": SCHEMA,
        "sections": [list(s) for s in SECTIONS],
        "title_fields": [list(f) for f in TITLE_FIELDS],
        "species_columns": [[k, h] for k, h, *_ in SPECIES_COLUMNS],
        "placeholders": dict(PLACEHOLDERS),
        "numbering": list(NUMBERING),
        "default": default_template(),
    }


def _text(v, key: str, warn: list) -> str:
    if v is None:
        return ""
    if not isinstance(v, str):
        warn.append(f"模板的 {key} 不是文字，已忽略。")
        return ""
    if len(v) > MAX_TEXT:
        warn.append(f"模板的 {key} 超过 {MAX_TEXT} 字，只用开头 {MAX_TEXT} 字。")
        return v[:MAX_TEXT]
    return v


def _ids(v, known: tuple, key: str, warn: list) -> list[str] | None:
    if not isinstance(v, list):
        warn.append(f"模板的 {key} 不是列表，按默认。")
        return None
    out = []
    for x in v:
        if x in known and x not in out:
            out.append(x)
        elif x not in known:
            warn.append(f"模板的 {key} 中有未知的项 {x!r}，已忽略。")
    return out


def check_template(obj) -> tuple[dict, list[str]]:
    """``obj`` as the report reads it, and what was left out or changed (Chinese). ``None`` or
    an empty object gives :func:`default_template`. Keys it does not know are left out; a
    section the list does not name is added at its default place, shown; a value of the wrong
    kind takes the default."""
    tpl, warn = default_template(), []
    if obj is None or obj == {}:
        return tpl, warn
    if not isinstance(obj, dict):
        raise ValueError("报告模板必须是一个 JSON 对象 / a report template is a JSON object")
    schema = obj.get("schema")
    if schema is not None and schema != SCHEMA:
        raise ValueError(f"不是本程序的报告模板（schema 为 {schema!r}，应为 {SCHEMA}） / "
                         f"not a report template of this program (schema {schema!r})")
    known = set(tpl)
    for k in obj:
        if k not in known:
            warn.append(f"模板中有未知的项 {k!r}，已忽略。")
    for k in ("name", "title", "header_text", "footer_text", "intro", "closing"):
        if k in obj:
            tpl[k] = _text(obj[k], k, warn)
    if "title_fields" in obj:
        ids = _ids(obj["title_fields"], tuple(k for k, _ in TITLE_FIELDS), "title_fields", warn)
        if ids is not None:
            tpl["title_fields"] = ids
    if "info" in obj:
        rows = obj["info"]
        if not isinstance(rows, list):
            warn.append("模板的 info 不是列表，已忽略。")
            rows = []
        out = []
        for r in rows:
            if not isinstance(r, dict):
                warn.append("模板的 info 中有一项不是 {label, value}，已忽略。")
                continue
            label = _text(r.get("label"), "info.label", warn).strip()
            value = _text(r.get("value"), "info.value", warn)
            if label or value.strip():
                out.append({"label": label, "value": value})
        if len(out) > MAX_INFO:
            warn.append(f"模板的 info 超过 {MAX_INFO} 行，只用前 {MAX_INFO} 行。")
        tpl["info"] = out[:MAX_INFO]
    if "sections" in obj:
        secs = obj["sections"]
        if not isinstance(secs, list):
            warn.append("模板的 sections 不是列表，按默认。")
        else:
            ids = [k for k, _ in SECTIONS]
            out, seen = [], set()
            for s in secs:
                sid = s.get("id") if isinstance(s, dict) else s
                if sid not in ids:
                    warn.append(f"模板的 sections 中有未知的章节 {sid!r}，已忽略。")
                    continue
                if sid in seen:
                    continue
                seen.add(sid)
                inc = s.get("include", True) if isinstance(s, dict) else True
                head = _text(s.get("heading"), "sections.heading", warn) if isinstance(s, dict) \
                    else ""
                out.append({"id": sid, "include": inc is not False, "heading": head.strip()})
            for i, sid in enumerate(ids):  # a section the list leaves out: at its default place
                if sid not in seen:
                    at = next((j for j, s in enumerate(out) if ids.index(s["id"]) > i), len(out))
                    out.insert(at, {"id": sid, "include": True, "heading": ""})
            tpl["sections"] = out
    if "numbering" in obj:
        if obj["numbering"] in NUMBERING:
            tpl["numbering"] = obj["numbering"]
        else:
            warn.append(f"模板的 numbering {obj['numbering']!r} 未知，按 chinese。")
    if "species_columns" in obj:
        ids = _ids(obj["species_columns"], tuple(k for k, *_ in SPECIES_COLUMNS),
                   "species_columns", warn)
        if ids is not None:
            if ids:
                tpl["species_columns"] = ids
            else:
                warn.append("模板的物种表没有任何列，按默认列。")
    if "signatures" in obj:
        sig = obj["signatures"]
        if not isinstance(sig, list):
            warn.append("模板的 signatures 不是列表，已忽略。")
            sig = []
        roles = [_text(x, "signatures", warn).strip() for x in sig]
        roles = [r for r in roles if r]
        if len(roles) > MAX_SIGNATURES:
            warn.append(f"签名栏超过 {MAX_SIGNATURES} 项，只用前 {MAX_SIGNATURES} 项。")
        tpl["signatures"] = roles[:MAX_SIGNATURES]
    return tpl, warn


_PH = re.compile(r"\{([^{}]*)\}")


def fill(text: str, values: dict, unknown: set | None = None) -> str:
    """``text`` with its placeholders replaced by ``values`` (a placeholder it does not know is
    left as written and named in ``unknown``); ``{{`` and ``}}`` give a brace."""
    if not text:
        return ""
    a, b = "\x00", "\x01"
    t = text.replace("{{", a).replace("}}", b)

    def sub(m):
        name = m.group(1).strip()
        if name in values:
            v = values[name]
            return "" if v is None else str(v)
        if unknown is not None:
            unknown.add(name)
        return m.group(0)

    return _PH.sub(sub, t).replace(a, "{").replace(b, "}")


def paragraphs(text: str) -> list[str]:
    """The paragraphs of a text: a blank line between two; the lines of one joined by a line
    break."""
    out, cur = [], []
    for line in (text or "").replace("\r\n", "\n").split("\n"):
        if line.strip():
            cur.append(line.rstrip())
        elif cur:
            out.append("\n".join(cur))
            cur = []
    if cur:
        out.append("\n".join(cur))
    return out


def section_number(index: int, numbering: str) -> str:
    """The number written before the ``index``-th (0-based) section's heading."""
    if numbering == "none":
        return ""
    if numbering == "arabic":
        return f"{index + 1}. "
    n = index + 1
    if n <= 10:
        word = CHINESE_NUMERALS[n - 1]
    elif n < 20:
        word = "十" + CHINESE_NUMERALS[n - 11]
    else:
        word = str(n)
    return word + "、"
