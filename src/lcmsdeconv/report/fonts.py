"""The CJK font the exported figures, PDF files and HTML previews draw Chinese text with.

:func:`find_cjk_font` looks, in this order, at

1. the file the environment variable ``LCMSDECONV_CJK_FONT`` names (``path`` or ``path#index``
   for a face of a font collection);
2. the font the browser build places at :data:`BUNDLED_PATH`;
3. the system's fonts (:data:`SYSTEM_FONTS`: WenQuanYi, Noto Sans CJK and Source Han on Linux,
   Microsoft YaHei, SimHei and SimSun on Windows, the Heiti and Arial Unicode fonts of macOS).

A PDF file needs TrueType outlines (``glyf``; reportlab cannot embed CFF outlines), so
``find_cjk_font(truetype=True)`` skips the CFF fonts (Noto Sans CJK's and Source Han's OTF and
TTC files) the figures can still use. When no font is found, :class:`CJKFontNotFound` says where
it looked and how to name one.
"""

from __future__ import annotations

import os
import struct
from dataclasses import dataclass, field
from pathlib import Path

#: the environment variable naming the font file (``path`` or ``path#index``)
ENV_VAR = "LCMSDECONV_CJK_FONT"

#: where the browser build places its font (a subset of a CJK TrueType font)
BUNDLED_PATH = "/fonts/lcms-cjk.ttf"


def _windows_fonts() -> list[tuple[str, int]]:
    root = Path(os.environ.get("WINDIR", r"C:\Windows")) / "Fonts"
    return [(str(root / n), 0) for n in ("msyh.ttc", "msyh.ttf", "simhei.ttf", "simsun.ttc",
                                          "Deng.ttf")]


#: system fonts tried after the variable and the bundled font, with the face index of a collection
SYSTEM_FONTS: list[tuple[str, int]] = [
    ("/usr/share/fonts/truetype/wqy/wqy-microhei.ttc", 0),
    ("/usr/share/fonts/truetype/wqy/wqy-zenhei.ttc", 0),
    ("/usr/share/fonts/wqy-microhei/wqy-microhei.ttc", 0),
    ("/usr/share/fonts/wqy-zenhei/wqy-zenhei.ttc", 0),
    ("/usr/share/fonts/truetype/noto/NotoSansSC-Regular.ttf", 0),
    ("/usr/share/fonts/truetype/noto/NotoSansCJKsc-Regular.ttf", 0),
    ("/usr/share/fonts/truetype/droid/DroidSansFallbackFull.ttf", 0),
    *_windows_fonts(),
    ("/System/Library/Fonts/STHeiti Light.ttc", 0),
    ("/System/Library/Fonts/STHeiti Medium.ttc", 0),
    ("/System/Library/Fonts/Supplemental/Arial Unicode.ttf", 0),
    ("/Library/Fonts/Arial Unicode.ttf", 0),
    ("/System/Library/Fonts/PingFang.ttc", 0),
    # CFF outlines: figures only (find_cjk_font(truetype=True) passes over them)
    ("/usr/share/fonts/opentype/noto/NotoSansCJK-Regular.ttc", 2),
    ("/usr/share/fonts/noto-cjk/NotoSansCJK-Regular.ttc", 2),
    ("/usr/share/fonts/google-noto-cjk/NotoSansCJK-Regular.ttc", 2),
    ("/usr/share/fonts/opentype/source-han-sans/SourceHanSansSC-Regular.otf", 0),
]

#: characters a font must hold to be taken as a Chinese font
_PROBE = "中文谱图样品"


class CJKFontNotFound(RuntimeError):
    """No usable CJK font: the message says, in Chinese and English, where it was looked for."""


@dataclass(frozen=True)
class CJKFont:
    """A font file (``index``: the face of a collection), where it was found (``env``,
    ``bundled`` or ``system``) and its outlines (``glyf`` for TrueType, ``cff``)."""

    path: str
    index: int = 0
    source: str = "system"
    outlines: str = "glyf"
    tables: frozenset = field(default=frozenset(), compare=False, repr=False)

    @property
    def truetype(self) -> bool:
        return self.outlines == "glyf"


def sfnt_tables(path: str | os.PathLike, index: int = 0) -> frozenset:
    """The table tags of face ``index`` of an OpenType/TrueType file or collection (read from the
    table directory alone; no font library needed). Raises ValueError for a file that is no
    such font, or a face index the collection does not hold."""
    with open(path, "rb") as f:
        head = f.read(12)
        if len(head) < 12:
            raise ValueError(f"{path}: not a font file")
        offset = 0
        if head[:4] == b"ttcf":
            n = struct.unpack(">I", head[8:12])[0]
            if not 0 <= index < n:
                raise ValueError(f"{path}: the collection holds {n} faces, not face {index}")
            f.seek(12 + 4 * index)
            offset = struct.unpack(">I", f.read(4))[0]
            f.seek(offset)
            head = f.read(12)
        if head[:4] not in (b"\x00\x01\x00\x00", b"OTTO", b"true"):
            raise ValueError(f"{path}: not a TrueType or OpenType font")
        n_tables = struct.unpack(">H", head[4:6])[0]
        f.seek(offset + 12)
        recs = f.read(16 * n_tables)
    return frozenset(recs[i:i + 4].decode("latin-1") for i in range(0, len(recs), 16))


def _describe(path: str, index: int, source: str) -> CJKFont | None:
    try:
        tables = sfnt_tables(path, index)
    except (OSError, ValueError):
        return None
    outlines = "glyf" if "glyf" in tables else "cff" if tables & {"CFF ", "CFF2"} else ""
    if not outlines or "cmap" not in tables:
        return None
    return CJKFont(path=str(path), index=index, source=source, outlines=outlines, tables=tables)


def _env_font() -> CJKFont | None:
    value = os.environ.get(ENV_VAR, "").strip()
    if not value:
        return None
    path, index = value, 0
    if "#" in value:
        head, _, tail = value.rpartition("#")
        if tail.strip().isdigit():
            path, index = head, int(tail)
    font = _describe(path, index, "env")
    if font is None:
        raise CJKFontNotFound(
            f"环境变量 {ENV_VAR} 指定的字体无法使用：{path}（第 {index} 个字体）。"
            f"请指定一个 TrueType/OpenType 字体文件（.ttf/.ttc/.otf），"
            f"字体集可写成 路径#序号。\n"
            f"The font named by {ENV_VAR} cannot be used: {path} (face {index}). Name a "
            f"TrueType/OpenType font file (.ttf/.ttc/.otf); a face of a collection as path#index.")
    return font


def candidates() -> list[tuple[str, int, str]]:
    """Every place looked at, in order: (path, face index, source)."""
    out: list[tuple[str, int, str]] = [(BUNDLED_PATH, 0, "bundled")]
    out += [(p, i, "system") for p, i in SYSTEM_FONTS]
    return out


def find_cjk_font(truetype: bool = False) -> CJKFont:
    """The first usable CJK font (see the module's docstring for the order). ``truetype``: only
    fonts with TrueType outlines, as a PDF file needs. The font named by the environment
    variable is taken as named (an error if it cannot be used, or with ``truetype`` if it has CFF
    outlines)."""
    env = _env_font()
    if env is not None:
        if truetype and not env.truetype:
            raise CJKFontNotFound(
                f"环境变量 {ENV_VAR} 指定的字体是 CFF 轮廓（.otf），PDF 需要 TrueType 轮廓（glyf）"
                f"的字体：{env.path}。\n"
                f"The font named by {ENV_VAR} has CFF outlines; a PDF needs a font with "
                f"TrueType (glyf) outlines: {env.path}.")
        return env
    for path, index, source in candidates():
        if not os.path.exists(path):
            continue
        font = _describe(path, index, source)
        if font is None or (truetype and not font.truetype):
            continue
        return font
    looked = "\n".join(f"  {p}" + (f"#{i}" if i else "") for p, i, _ in candidates())
    kind = "TrueType（glyf 轮廓）" if truetype else ""
    raise CJKFontNotFound(
        f"找不到可用的中文{kind}字体。请把字体文件路径写入环境变量 {ENV_VAR}"
        f"（例如 Windows 的 C:\\Windows\\Fonts\\msyh.ttc，或文泉驿正黑 wqy-zenhei.ttc）。\n"
        f"No CJK {'TrueType ' if truetype else ''}font found. Set {ENV_VAR} to a font file "
        f"(e.g. msyh.ttc on Windows, wqy-zenhei.ttc on Linux). Looked at:\n{looked}")


# ------------------------------------------------------------------ matplotlib
_MPL_FAMILY: dict[tuple[str, int], str] = {}


def matplotlib_family(font: CJKFont | None = None) -> str | None:
    """Register ``font`` (default: :func:`find_cjk_font`) with matplotlib and return its family
    name; None where no CJK font is found (the figures then show Chinese as boxes, and the
    caller is told by :func:`find_cjk_font`'s error if it asks)."""
    if font is None:
        try:
            font = find_cjk_font()
        except CJKFontNotFound:
            return None
    key = (font.path, font.index)
    if key in _MPL_FAMILY:
        return _MPL_FAMILY[key]
    from matplotlib import font_manager

    try:
        font_manager.fontManager.addfont(font.path)
        name = font_manager.FontProperties(fname=font.path).get_name()
    except Exception:  # a font matplotlib cannot read
        return None
    _MPL_FAMILY[key] = name
    return name


# ------------------------------------------------------------------ reportlab
_RL_NAMES: dict[tuple[str, int], str] = {}


def reportlab_font(font: CJKFont | None = None, name: str = "LCMSCJK") -> str:
    """Register ``font`` (default: ``find_cjk_font(truetype=True)``) with reportlab under
    ``name`` and return the name. reportlab embeds a subset of the glyphs a PDF file uses."""
    font = font or find_cjk_font(truetype=True)
    key = (font.path, font.index)
    if key in _RL_NAMES:
        return _RL_NAMES[key]
    from reportlab.pdfbase import pdfmetrics
    from reportlab.pdfbase.ttfonts import TTFont

    if not font.truetype:
        raise CJKFontNotFound(f"PDF 需要 TrueType（glyf）字体 / a PDF needs a TrueType font: "
                              f"{font.path}")
    reg = name if not _RL_NAMES else f"{name}{len(_RL_NAMES)}"
    pdfmetrics.registerFont(TTFont(reg, font.path, subfontIndex=font.index))
    _RL_NAMES[key] = reg
    return reg


def reportlab_cmap(name: str) -> set[int]:
    """The code points the reportlab font registered as ``name`` holds glyphs for."""
    from reportlab.pdfbase import pdfmetrics

    face = pdfmetrics.getFont(name).face
    return set(getattr(face, "charToGlyph", {}) or {})


def font_report(font: CJKFont) -> str:
    """One line naming the font, for the documents' method and version section."""
    where = {"env": f"环境变量 {ENV_VAR}", "bundled": "随程序提供", "system": "系统字体"}
    return (f"{Path(font.path).name}" + (f"#{font.index}" if font.index else "")
            + f"（{where.get(font.source, font.source)}，"
            + ("TrueType" if font.truetype else "CFF") + "）")
