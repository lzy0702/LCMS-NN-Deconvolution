"""The settings of a method as rows of a settings form, in Chinese, and the form's changes
written back into a method file.

:func:`rows` gives one row per setting of every settings dataclass of
:mod:`lcmsdeconv.core.method` (its type read from the dataclass, its value from the method, its
default from the dataclass), plus the run switches the command line offers besides the method
(``cli.*``: ``--merge-adduct-forms`` / ``--no-merge-adduct-forms``, ``--no-isobaric-split``,
``--rt-window``, ``--assume-polarity``)::

    {"key": "deconvolution.mass_type", "group": "deconvolution", "group_zh": "反卷积",
     "label_zh": "主质量类型", "help_zh": "...", "type": "choice",
     "choices": [{"value": "average", "label_zh": "平均质量"}, ...], "value": "average",
     "default": "average", "nullable": false, "doc": "settings#mass-type", "advanced": false}

``type`` is ``bool``, ``int``, ``float``, ``choice`` or ``str``, and for the few settings that
hold several values ``list`` (with ``item_type`` and, where fixed, ``length``) or ``json``
(timed integration events, calibration levels). Optional keys: ``unit``, ``min``, ``max``,
``choices``, ``item_nullable``, ``item_choices``.

:func:`apply_overrides` writes a form's changes (``{"dotted.path": value}``) into a method file's
content (:meth:`lcmsdeconv.core.method.Method.to_dict`) after checking each against its row, and
checks the result as a method file is checked when it is loaded; a refusal says why in Chinese
and in the English the method loader writes. ``cli.*`` keys are not method settings: they are
left to :func:`cli_options`, which gives them as :func:`lcmsdeconv.process.process_run`'s
arguments. Nothing here changes how a method is read or processed.
"""

from __future__ import annotations

import copy
import dataclasses
import json
import math
import numbers
import re
from typing import Any

from .core import method as M

#: the documentation page the rows' anchors point into
DOC_PAGE = "settings"

#: the groups, in the form's order: (id, Chinese name, anchor in the settings page)
GROUPS: list[tuple[str, str, str]] = [
    ("cli", "运行开关", "run-switches"),
    ("method", "方法", "method"),
    ("acquisition", "采集", "acquisition"),
    ("instrument", "仪器", "instrument"),
    ("deconvolution", "反卷积", "deconvolution"),
    ("charge_check", "电荷态检验", "charge-check"),
    ("adducts", "加合物", "adducts"),
    ("regions", "区域", "regions"),
    ("linking", "关联", "linking"),
    ("isobaric", "同量物种", "isobaric"),
    ("ms2", "二级谱", "ms2"),
    ("small_molecule", "小分子", "small-molecule"),
    ("polymer", "聚合物", "polymer"),
    ("integration.uv", "积分 · UV", "integration"),
    ("integration.tic", "积分 · TIC", "integration"),
    ("integration.deic", "积分 · 反卷积 EIC", "integration"),
    ("quant", "定量", "quant"),
    ("calibration", "校准", "calibration"),
    ("saturation", "饱和", "saturation"),
    ("report", "报告", "report"),
]
GROUP_ZH = {g: zh for g, zh, _ in GROUPS}
GROUP_ANCHOR = {g: a for g, _, a in GROUPS}

#: the method's sections and the dataclass each holds
SECTIONS: list[tuple[str, type]] = [
    ("instrument", M.InstrumentModel),
    ("acquisition", M.AcquisitionSettings),
    ("deconvolution", M.DeconvSettings),
    ("deconvolution.adducts", M.AdductSettings),
    ("regions", M.RegionSettings),
    ("linking", M.LinkSettings),
    ("ms2", M.Ms2Settings),
    ("small_molecule", M.SmallMoleculeSettings),
    ("polymer", M.PolymerSettings),
    ("quant", M.QuantSettings),
    ("quant.calibration", M.CalibrationSettings),
    ("saturation", M.SaturationSettings),
    ("report", M.ReportSettings),
]
#: fields that hold another section, not a value
_NESTED = {("deconvolution", "adducts"), ("quant", "calibration")}
#: a dataclass field the method file does not hold (InstrumentModel.extra: never written)
_NOT_WRITTEN = {(M.InstrumentModel, "extra")}
#: the integration signals the form shows, in its order
SIGNALS = ("uv", "tic", "deic")
SIGNAL_ZH = {"uv": "UV", "tic": "TIC", "deic": "反卷积 EIC"}


def _c(*pairs) -> list[dict]:
    """Choices from (value, Chinese label) pairs."""
    return [{"value": v, "label_zh": zh} for v, zh in pairs]


_ON_OFF_AUTO = _c((None, "自动"), (True, "开"), (False, "关"))
_CLASSES = [("auto", "自动选择")] + [
    (c, zh) for c, zh in (("dna", "DNA"), ("rna", "RNA"), ("ps_dna", "硫代 DNA"),
                          ("ps_rna", "硫代 RNA"), ("peptide", "多肽/蛋白"), ("glycan", "聚糖"),
                          ("peg", "PEG"), ("ppg", "PPG"), ("plga", "PLGA"),
                          ("generic", "通用（未知类别）"), ("small_molecule", "小分子"))]


def _adduct_modes() -> list[dict]:
    from .chem.adducts import MODE_DEFAULTS

    names = {"rplc": "反相 LC", "rplc_tfa": "反相 LC（TFA）", "iprp": "离子对反相",
             "ip-rplc": "离子对反相（同 iprp）", "hilic": "HILIC", "ip-hilic": "离子对 HILIC",
             "nplc": "正相 LC", "sec": "体积排阻（SEC）", "native": "非变性 ESI",
             "polymer": "聚合物", "none": "无加合物"}
    out = []
    for mode, adducts in MODE_DEFAULTS.items():
        tail = "、".join(adducts) if adducts else "不拟合加合物"
        out.append({"value": mode, "label_zh": f"{names.get(mode, mode)}（{tail}）"})
    return out


# ------------------------------------------------------------------ the settings' texts
#: per setting (``integration.*.x`` for every signal): Chinese label, help and what else the row
#: says (group, unit, min, max, choices, item_choices, advanced, doc anchor)
SPEC: dict[str, dict[str, Any]] = {}


def _s(key: str, label: str, help: str, **kw) -> None:
    SPEC[key] = {"label_zh": label, "help_zh": help, **kw}


# --- method
_s("name", "方法名称", "方法的名称，写入结果文件与报告。", group="method", doc="method")
_s("description", "方法说明", "一句话说明方法的用途（色谱、离子化方式、分析物）。", group="method",
   doc="method")

# --- instrument
_s("instrument.kind", "质量分析器类型",
   "决定分辨率随 m/z 变化的方式（ToF 不变，Orbitrap 按 m/z 的 -0.5 次方，FT-ICR 按 -1 次方），"
   "以及“由同位素间距读电荷”自动时是否开启（Orbitrap、FT-ICR 开，ToF 关）。在设置表中改变分析器类型、"
   "而未同时改“分辨率随 m/z 变化的指数”和“分辨率的参考 m/z”时，指数按新类型取值；参考 m/z 若是原类型的"
   "常用值（ToF 1000、Orbitrap 200、FT-ICR 400），也换成新类型的常用值。分辨率不随之改变，请按新仪器填写。",
   choices=_c(("tof", "飞行时间（ToF、Q-TOF）"), ("orbitrap", "Orbitrap"), ("fticr", "FT-ICR")),
   doc="instrument")
_s("instrument.resolution", "分辨率（半峰宽）",
   "仪器在参考 m/z 处的分辨率（FWHM 定义）。它决定同位素峰是否算分开、能否读单同位素质量、"
   "谐波检验和电荷态检验的窗口。设得比实际高时，软件会警告“同位素峰宽是仪器模型的 N 倍”并不报告"
   "单同位素质量。", min=1.0, doc="instrument")
_s("instrument.mz_ref", "分辨率的参考 m/z",
   "「分辨率（半峰宽）」一项所对应的 m/z。方法文件不写此项（或写 1000）时，Orbitrap 按 200，"
   "FT-ICR 按 400。"
   "只改分析器类型时，原类型的常用值会换成新类型的常用值，其他值保留。", unit="m/z", min=0.0,
   doc="instrument")
_s("instrument.mz_exponent", "分辨率随 m/z 变化的指数",
   "R(m/z) = 分辨率 × (m/z / 参考 m/z)^指数。空：按分析器类型（ToF 0，Orbitrap -0.5，FT-ICR -1）。"
   "内置方法都写明了指数，表中显示的是方法的值；只改分析器类型时，指数随之按新类型取值，"
   "如需别的值请同时填写此项。", advanced=True, doc="instrument")
_s("instrument.shape", "峰形",
   "仪器模型的峰形。拟合所用的理论谱型（模板）目前总是高斯峰形：选洛伦兹或混合只把"
   "每个同位素峰模板的截断范围从 ±4σ 放宽到 ±10σ，不改变峰的形状；"
   "「洛伦兹成分比例」目前也不参与处理。一般保持高斯。",
   choices=_c(("gaussian", "高斯"), ("lorentzian", "洛伦兹"), ("mixed", "高斯与洛伦兹混合")),
   advanced=True, doc="instrument")
_s("instrument.eta", "洛伦兹成分比例",
   "峰形为“混合”时洛伦兹成分所占比例（0-1）。保留项：目前的处理不读取此值"
   "（拟合模板总是高斯峰形）。", min=0.0,
   max=1.0, advanced=True, doc="instrument")
_s("instrument.saturation_level", "检测器饱和电平（模型）",
   "仪器模型的检测器饱和电平，用于生成合成数据；处理时检测器饱和由“饱和”组的设置判断。空：不设。",
   advanced=True, doc="instrument")
_s("instrument.saturation_kind", "饱和方式（模型）", "仪器模型的饱和方式，用于生成合成数据。",
   choices=_c(("clip", "削顶（ADC）"), ("tdc", "死时间压缩（TDC）")), advanced=True,
   doc="instrument")
_s("instrument.points_per_fwhm", "每个峰宽的采样点数（模型）",
   "仪器模型每个半峰宽的采样点数，用于生成合成谱图。", min=0.0, advanced=True, doc="instrument")

# --- acquisition
_s("acquisition.polarity", "处理的极性",
   "处理哪些扫描：自动与“两种”处理运行中有的每种极性。",
   choices=_c(("auto", "自动"), ("positive", "正离子"), ("negative", "负离子"),
              ("both", "两种极性")), doc="acquisition")
_s("acquisition.uv_channel", "UV 通道",
   "处理所用的 UV 色谱名称（如文件中所写）：UV 积分、面积纯度和效价用它。空：第一个"
   " UV 通道。另给了 UV 数据文件时总用那份文件，不看此项。区域来源为 UV 时，区域按另给的"
   " UV 数据文件划分，没有时按运行中的第一个 UV 通道，不看此项。", doc="acquisition")
_s("acquisition.lock_mass_mz", "锁定质量 m/z",
   "锁定喷雾参照离子的 m/z（Waters 数据，例如亮氨酸脑啡肽 [M-H]- 554.2615）。设定后，所有 MS 扫描的"
   " m/z 按同一个比值（观测值 / 参照值）校正；空：不校正。", unit="m/z", min=0.0,
   doc="lock-mass")
_s("acquisition.assume_polarity", "未标极性扫描的极性",
   "有些转换器不写扫描极性。空：未说明，含这类扫描的运行不处理；正 / 负：给这些扫描指定极性；"
   "周期：按极性切换周期中的位置指定。与文件中已标的极性矛盾时拒绝。",
   choices=_c((None, "未说明"), ("positive", "正离子"), ("negative", "负离子"),
              ("cycle", "按极性切换周期")), doc="assume-polarity")
_s("acquisition.uv_ms_delay_ul", "UV 到离子源的体积",
   "UV 检测池到离子源之间的管路体积（MS 在 UV 下游时为正）。与流速一起给出 UV 与 MS 的时间差："
   "时间差 (min) = -体积 (µL) / (1000 × 流速 (mL/min))。空：由每次运行估计，并给出警告。",
   unit="µL", doc="uv-delay")
_s("acquisition.flow_rate_ml_min", "流速",
   "LC 流速；文件中没有流速曲线时使用（文件中有则优先用文件的）。", unit="mL/min", min=0.0,
   doc="uv-delay")
_s("acquisition.uv_blank", "UV 空白文件",
   "同一 LC 方法、不进样的空白运行（mzML、mzMLb，或两列 CSV/TXT 的 UV 曲线）。在样品基线段上与样品"
   "曲线一致（允许时间平移和偏移）时，先扣除空白再积分 UV；否则照常积分并在结果中说明原因。网页版中"
   "只能使用已载入浏览器的文件。", advanced=True, doc="uv-blank")

# --- deconvolution
_s("deconvolution.mass_range", "质量范围", "搜索物种的中性质量范围 [最小, 最大]。", unit="Da",
   item_min=0.0, doc="deconvolution")
_s("deconvolution.charge_range", "电荷范围", "考虑的电荷数范围 [最小, 最大]。", item_min=1,
   doc="deconvolution")
_s("deconvolution.mz_range", "m/z 范围", "只读取此 m/z 范围内的谱图数据 [下限, 上限]；空表示不限。",
   unit="m/z", doc="deconvolution")
_s("deconvolution.compound_class", "化合物类别",
   "决定同位素分布模型、可能的修饰与杂质类型（注释用）。自动：从候选类别中选最吻合的一个，并在物种"
   "上注明“自动选择”。", choices=_c(*_CLASSES), doc="deconvolution")
_s("deconvolution.class_candidates", "候选类别", "化合物类别为“自动”时可选的类别。",
   item_choices=_c(*_CLASSES[1:]), advanced=True, doc="deconvolution")
_s("deconvolution.mass_type", "主质量类型",
   "每个物种都报告平均质量，以及（同位素分开且单同位素峰读得可靠时）单同位素质量。此项决定哪个作为"
   "主质量（注释、质量差、加合物形式、排序）。auto 按平均质量处理并给出警告。",
   choices=_c(("average", "平均质量"), ("mono", "单同位素质量（读不出时用平均质量并注明原因）"),
              ("auto", "auto（按平均质量）")), doc="mass-type")
_s("deconvolution.mono_min_spacing_fwhm", "读单同位素质量所需的同位素间距",
   "同位素间距（1.00336/z）至少为该电荷 m/z 处峰宽（FWHM）的多少倍才读单同位素质量。2.0 时每个齿的"
   "窗口含其峰的 98 %。ToF 上这相当于质量上限 1.00336 R / k：分辨率 15000 时 2.0 读到 7.5 kDa。",
   unit="× 峰宽", min=0.0, advanced=True, doc="mass-type")
_s("deconvolution.charge_carrier", "电荷载体",
   "每个电荷由什么离子携带。默认 H（正离子模式为质子，负离子模式为失去质子）。聚合物、聚山梨酯等在"
   "铵盐流动相中以 [M+zNH4]z+ 出现时选 NH4，每个电荷态才读出同一个中性质量；Na、K、Li 同理。"
   "负离子模式可选 Cl、甲酸根、乙酸根。只作用于该载体所属极性的扫描。正离子选了 H 以外的载体时，"
   "Na、K 等阳离子不再作为加合物拟合：由其它阳离子携带的离子作为单独的物种列出，聚合物系列分析"
   "会把它们标为同一系列的其它离子形式。",
   choices=_c(("H", "H+（质子）"), ("NH4", "NH4+"), ("Na", "Na+"), ("K", "K+"), ("Li", "Li+"),
              ("Cl", "Cl−（负离子）"), ("formate", "HCOO−（负离子）"),
              ("acetate", "CH3COO−（负离子）")), doc="charge-carrier")
_s("deconvolution.min_relative_abundance", "最小相对丰度",
   "相对最强物种的丰度下限，低于此的组分不报告。", min=0.0, advanced=True, doc="deconvolution")
_s("deconvolution.snr_threshold", "信噪比阈值",
   "谱图中高于噪声这么多倍的点才参与质量投票；候选质量的精修（包括加合物候选的"
   "检验）也只用高于噪声这么多倍的峰。默认 3.0。弱杂质被漏掉时调低；"
   "噪声读出假物种时调高。",
   min=0.0,
   advanced=True, doc="deconvolution")
def _model_choices() -> list[dict[str, Any]]:
    """``deconvolution.model``'s choices as they stand: the comb (latest), its latest
    :data:`~lcmsdeconv.deconv.comb_versions.WEB_LISTED` versions and the versions loaded from
    files, then the named networks and the networks loaded in the page."""
    from .deconv import comb_versions as cv
    from .nn.infer import NAMED_NETWORKS
    from .web import networks as wn

    out = [{"value": None, "label_zh": "峰梳估计器（默认）"},
           {"value": "comb", "label_zh": f"峰梳估计器（最新，{cv.LATEST}）"}]
    out += [{"value": n, "label_zh": cv.label_zh(n)} for n in cv.names(cv.WEB_LISTED)]
    nets = list(NAMED_NETWORKS) + [n for n in wn.AVAILABLE if n not in NAMED_NETWORKS]
    out += [{"value": n, "label_zh": wn.label_zh(n)} for n in nets]
    return out


_s("deconvolution.model", "电荷读取（电荷网络模型）",
   "由谱图读电荷态所用的方法。空或 comb：最新版的峰梳估计器（内置方法都用它）；comb@v1、comb@v2 等："
   "指定版本的峰梳估计器（结果的 results.json 记下所用的版本及其设定，换用旧版本可复现旧结果；网页"
   "列出最新的 4 个版本，更早的或别处保存的版本用「载入峰梳文件…」载入其 JSON 文件）；"
   "ladder_v6_window、ladder_v6_comb：GPU 训练包的 v6 电荷网络（窗口视图、comb 视图），网页版已内置，"
   "本机程序要把文件放进 lcmsdeconv 的 models 目录（本机的方法文件中也可写 ONNX 文件的路径）；"
   "其它网络在网页中用「载入网络…」载入（.onnx 及其 .json 侧车文件）。在单抗、native 蛋白等拥挤或"
   "高质量的谱图上网络的报告更干净，ADC 上峰梳 v2 与网络相当；单位分辨率与聚合物谱图上网络多报"
   "假物种，仍以峰梳为宜。网络"
   "在网页中每个区域多用几秒到十几秒，需要 Chrome 或 Edge 137 及以上版本。",
   choices_fn=_model_choices, doc="charge-reader")
_s("deconvolution.providers", "onnxruntime 执行后端",
   "本机程序运行电荷网络所用的 onnxruntime 后端（如 CPU、CUDA）。网页版用浏览器里的 onnxruntime-web"
   "（WebAssembly，单线程），此项不起作用。",
   advanced=True, doc="deconvolution")
_s("deconvolution.per_frame_nn", "逐扫描运行网络（保留项）", "保留项：当前处理不读取。",
   advanced=True, doc="deconvolution")
_s("deconvolution.isotope_charges", "由同位素间距读电荷",
   "峰梳估计器由分开的同位素峰间距读电荷。自动：Orbitrap、FT-ICR 开，ToF 关（ToF 上低电荷态的同位素"
   "只是勉强分开）。", choices=_ON_OFF_AUTO, advanced=True, doc="deconvolution")
_s("deconvolution.isotope_neighbour_share", "同位素间距读数要求相邻峰份额",
   "由同位素间距读电荷时，还要求相邻峰在线性尺度上有同位素峰应有的份额；否则全轮廓谱中强峰的拖尾或"
   "振铃（其高度的百分之几）会被读成仪器能分开的最大电荷的同位素峰。", advanced=True,
   doc="deconvolution")
_s("deconvolution.subtract_baseline", "扣除谱图基底",
   "读谱前先扣除每张谱图的基底（m/z 的 2 % 范围内的滚动中位数），噪声按扣除后的离散度计。用于每个"
   "点都有信号的全轮廓谱；经阈值处理的谱图没有基底，不受影响。", advanced=True, doc="deconvolution")
_s("deconvolution.single_charge", "接受只有一个电荷态的物种",
   "也接受只在一个电荷态（z ≥ 2）出现、但同位素间距确定其电荷的物种。默认关：在真实 Orbitrap 寡核苷酸"
   "数据上它多找到少数已知物种，但也多出许多无法确认的报告。", advanced=True, doc="deconvolution")
_s("deconvolution.singly_charged_species", "单电荷物种也计",
   "只以单电荷离子出现的物种也计（小分子、聚糖、聚合物）。关时 z = 1 不能单独构成物种。",
   advanced=True, doc="deconvolution")
_s("deconvolution.coelution_r", "电荷态共洗脱相关系数下限",
   "一个物种的各电荷态在区域内的逐扫描强度曲线的 Pearson 相关系数至少为此值（0 = 不检验）。",
   min=0.0, max=1.0, advanced=True, doc="deconvolution")
_s("deconvolution.restrain_network_votes", "约束电荷网络的投票",
   "约束电荷网络（不影响峰梳估计器）的第二选择投票及与同位素读数相反的投票。只在「电荷读取」选了"
   "网络时起作用。", advanced=True, doc="deconvolution")
_s("deconvolution.shared_evidence_own_columns", "共享证据：按自身列判断",
   "大部分强度落在更强物种包络上的拟合物种通常作为电荷误读删除；开启后，若它自己的、不被更强包络"
   "占据的基础包络跨两个电荷态，则保留，其共享的加合物包络不计入它。", advanced=True,
   doc="deconvolution")
_s("deconvolution.shared_evidence_elution", "共享证据：按洗脱判断",
   "同一规则要删除的物种先在区域扫描上检验：去掉更强物种的洗脱曲线后其离子仍有一半以上且有自己的"
   "洗脱曲线，则其包络算作它自己的。默认开。", advanced=True, doc="deconvolution")
_s("deconvolution.isotope_offset_walk", "同位素偏移防护（加合物游走）",
   "同位素分开时，加合物游走不把候选移到中心相距五分之四个间距以上的较轻物种上。默认开。",
   advanced=True, doc="deconvolution")
_s("deconvolution.isotope_offset_shared", "同位素偏移防护（共享证据）",
   "开启后，更强物种同电荷的加合物列若与较弱物种分开的包络中心相距半个到一个半间距，则不占据较弱"
   "物种的基础列。用于与共洗脱邻居的加合物形式相差一个同位素的弱物种；默认关。", advanced=True,
   doc="deconvolution")
_s("deconvolution.coelution_subset", "允许共洗脱的电荷态子集",
   "候选的电荷态须与其最强电荷态共洗脱；开启后，剩下的太少时，彼此共洗脱的一组电荷态也可以。",
   advanced=True, doc="deconvolution")
_s("deconvolution.refine_iterations", "精修迭代次数",
   "拟合与查找的轮数：第一轮拟合检出的物种，之后每轮在拟合剩下的残差中再找被强物种拖尾掩盖的弱"
   "物种。默认 2；0 按 1 计。漏掉了强峰旁的弱杂质时可加大，代价是处理更慢、假物种可能增多。", min=0,
   advanced=True, doc="deconvolution")
_s("deconvolution.nn_probability_min", "网络概率下限",
   "电荷读数（每个点的首选和次选电荷）的概率低于此值时不参与质量投票。默认 0.05。峰梳估计器的"
   "首选概率总不低于 0.5（同位素间距读出的为 0.9），所以用它时此值低于 0.5 只去掉弱的次选"
   "读数。噪声多、出现由次选电荷读出的假物种时调高；弱物种的电荷态被漏掉时调低。", min=0.0,
   max=1.0, advanced=True, doc="deconvolution")
_s("deconvolution.min_charge_support", "最少电荷态数",
   "一个物种至少要在几个电荷态上有信号才保留（只带一个电荷的物种另有规则）。默认 2。只带少数电荷的"
   "小分子或短链样品可设为 1，但单个峰被误读为物种的可能随之增加。", min=1,
   advanced=True, doc="deconvolution")
_s("deconvolution.suppress_multimers", "去除多聚体读数", "去掉按谐波（另一电荷）读出的多聚体组分。",
   advanced=True, doc="deconvolution")
_s("deconvolution.harmonic_comb_test", "谐波峰梳检验",
   "去除多聚体读数时，也用较轻物种的同位素峰梳判断较重组分：仪器分得开较轻物种同位素、分不开较重组分"
   "时，较重组分的列若呈现这样的峰梳，就是较轻物种的离子按另一电荷读出。关：0.1.2 的判断。",
   advanced=True, doc="deconvolution")
_s("deconvolution.grid_step", "ln(m/z) 网格步长", "反卷积所用 ln(m/z) 网格的步长。", min=0.0,
   advanced=True, doc="deconvolution")
_s("deconvolution.max_components", "每区域最多组分数",
   "每个区域每轮检出的候选按得分排序，最多保留这么多个进入拟合。默认 200，通常不必改；处理极复杂的"
   "样品太慢时可调低，但较弱的物种可能被截掉。", min=1,
   advanced=True, doc="deconvolution")
_s("deconvolution.quantify_frames", "逐扫描拟合定量",
   "在区域的每张扫描上拟合各物种并按此定量；同量物种拆分与加合物列修剪需要它。", advanced=True,
   doc="deconvolution")
_s("deconvolution.quantify_max_components", "逐扫描拟合的组分上限",
   "每个区域的逐扫描拟合只含最强的这么多个组分，其余在区域加和谱中拟合且不报告。", min=1,
   advanced=True, doc="deconvolution")
_s("deconvolution.coverage", "谱图解释率",
   "给出每个区域的加和谱中已拟合包络解释了多少信号（在高于 10 倍噪声的点上），并列出拟合剩下的最强"
   "信号簇：m/z、占区域信号的比例、由分开的同位素间距读出的电荷和由此得到的质量。只读取拟合已经算出"
   "的残差：不重新拟合、不增删物种、不改变含量。结果中为 spectrum_coverage。漏检杂质时先看这张清单。"
   "默认开。", doc="coverage")
_s("deconvolution.coverage_max_signals", "未解释信号条数",
   "每个区域最多列出多少条未解释信号（按强度从大到小）。", min=1, advanced=True, doc="coverage")
_s("deconvolution.coverage_min_share_pct", "未解释信号最小占比",
   "只列出占区域信号不低于该比例的信号簇。", unit="%", min=0.0, max=100.0, advanced=True,
   doc="coverage")
_s("deconvolution.decoy_fdr", "诱饵估计假发现率（实验性）",
   "把运行再处理一遍，这一遍不许任何组分取已报告物种的质量（及其加合物形式和谐波）；它报告出的物种"
   "是同一批离子的其他读法（诱饵）。按反卷积得分把诱饵与物种比较，给出整次运行的假发现率估计和每个物种"
   "的 q 值（结果中为 decoy_fdr）。处理时间约加倍；在合成数据上估计值与真实比例平均相差 0.1–0.3，"
   "且看不到加合物形式和同一物种重复读数这类假物种，所以只做参考，不写入报告、不改变任何物种或含量。"
   "默认关。", advanced=True, doc="decoy-fdr")

# --- the charge-state test
_s("deconvolution.charge_isotope_check", "电荷态检验",
   "在同位素峰层面检验每个物种的电荷态：最强电荷态（参照态）的同位素峰须在其他电荷态的相应位置出现"
   "（容差内）、峰高相似、色谱曲线一致。未通过的电荷态单独列出，参照态包络有多个峰顶时标记。只决定"
   "列表与标记，不改变含量、质量或物种。同位素未分开时改为比对包络；质心数据不做。",
   group="charge_check", doc="charge-check")
_s("deconvolution.charge_isotope_ppm", "电荷态检验的质量容差", "同位素峰位置比对的容差。",
   unit="ppm", min=0.0, group="charge_check", doc="charge-check")
_s("deconvolution.second_charge_state_flag", "标记无第二电荷态的物种",
   "标记没有确认第二个电荷态的物种，并在报告中单独列出：多电荷分析物通常不会只有一个电荷态。不删除"
   "物种，不改变含量。", group="charge_check", doc="charge-check")
_s("deconvolution.second_charge_state_min_mass", "无第二电荷态标记的质量下限",
   "低于此质量的物种（以及小分子类别）不作「标记无第二电荷态的物种」的标记。", unit="Da", min=0.0,
   group="charge_check", doc="charge-check")
_s("deconvolution.targeted_charge_search", "定向搜索电荷态",
   "从一个由同位素间距确定的电荷态出发，逐扫描在相邻电荷态应出现同位素峰的位置搜索（与对照位置比较）。"
   "只用于同位素分开的阈值化扫描。", group="charge_check", advanced=True, doc="charge-check")

# --- adducts
_s("deconvolution.adducts.mode", "流动相（加合物）模式",
   "按色谱模式决定候选加合物（括号内为该模式的加合物）。", choices=_adduct_modes(),
   group="adducts", doc="adducts")
_s("deconvolution.adducts.include", "额外加入的加合物",
   "在模式的列表之外加入的加合物（名称或化学式）。", group="adducts", doc="adducts")
_s("deconvolution.adducts.exclude", "排除的加合物", "从模式的列表中去掉的加合物。",
   group="adducts", doc="adducts")
_s("deconvolution.adducts.max_per_type", "每种加合物最多个数", "一个离子上同一种加合物最多几个。",
   min=0, group="adducts", advanced=True, doc="adducts")
_s("deconvolution.adducts.max_total", "加合物总数上限", "一个离子上加合物的总数上限。", min=0,
   group="adducts", advanced=True, doc="adducts")
_s("deconvolution.adducts.max_types_mixed", "混合的加合物种类上限",
   "一个离子上最多混合几种加合物。", min=0, group="adducts", advanced=True, doc="adducts")
_s("deconvolution.adducts.min_fraction_report", "报告加合物的最小份额（保留项）",
   "保留项：当前处理不读取。", min=0.0, group="adducts", advanced=True, doc="adducts")
_s("deconvolution.adducts.require_evidence", "只用谱图中有证据的加合物",
   "只保留谱图显示的加合物种类：最强物种在 M + 加合物质量处的包络须像物种一样通过一致性检验（两个"
   "电荷态，同位素分开时还要有同位素峰梳）。", group="adducts", doc="adducts")
_s("deconvolution.adducts.evidence_from_run", "加合物证据取自整个运行",
   "开启后，运行中某个区域有证据的加合物种类可在每个区域拟合，由拟合决定每个物种含多少。需要先对各"
   "区域做一遍检验，较慢。默认关。", group="adducts", advanced=True, doc="adducts")
_s("deconvolution.adducts.evidence_scope", "加合物证据的范围",
   "「加合物证据取自整个运行」开启时，哪些区域的证据算数：全部区域，或只看最强物种所在的区域。",
   choices=_c(("all", "全部区域"), ("main", "最强物种所在区域")), group="adducts",
   advanced=True, doc="adducts")
_s("deconvolution.adducts.coincident_by_evidence", "重合加合物列按证据归属",
   "较弱物种的加合物列与较强物种的某个加合物态相距半个道尔顿以内时归较强物种；开启后只考虑本区域拟合"
   "的加合物种类的态，且离子与自身物种一起洗脱的列仍留在原处。默认关。", group="adducts",
   advanced=True, doc="adducts")
_s("deconvolution.adducts.unattributed_check", "列出未归属的加合物信号",
   "为每个报告的物种列出其电荷态上、与之共洗脱、未被任何物种或加合物形式解释的加合物信号。只是列表，"
   "不改变含量、质量或物种。默认关。", group="adducts", advanced=True, doc="adducts")
_s("deconvolution.adducts.additives", "流动相添加剂",
   "分离所用的离子对试剂、酸、氟代醇和盐。选定后，模式中未选用的试剂加合物（胺、酸、HFIP）不再参与拟合，"
   "改用所选添加剂的加合物（Na、K 等阳离子保留；铵盐加入 NH4），并加载其杂质谱作仅识别用的加合物态"
   "（叔胺的 N-氧化物、脱烷基的仲胺，三丙胺另有 +177.16 单位的各形式）。列表以外的试剂写成「名称=化学式」。"
   "不选：按模式的加合物（与以前相同）。", group="adducts", doc="additives")
_s("deconvolution.adducts.identify_only", "仅识别用的加合物态",
   "这些加合物态不作为加合物列拟合，只在运行层面识别：在较强共洗脱物种质量加上其中某态处另行报告的物种"
   "即为其加合物形式（在数量上限内）。按输出中的写法填写，如 +177.16、+TPAO+177.16。",
   group="adducts", advanced=True, doc="adducts")
_s("deconvolution.adduct_ratio_bound", "加合物列比例上限",
   "拟合物种的一个加合物列最多含：区域最强物种中该加合物态与基础形式之比的这么多倍 × 本物种的基础形式"
   "（且不少于「加合物列比例下限」乘以基础形式）；超出部分按该质量处的独立物种计。0：不设上限"
   "（默认）；实测值为 10。",
   min=0.0, group="adducts", advanced=True, doc="adducts")
_s("deconvolution.adduct_ratio_floor", "加合物列比例下限",
   "设了「加合物列比例上限」时，一个加合物态无论最强物种如何至少可含其基础形式的这么多倍：1 表示可达到"
   "其基础形式（默认 1）。",
   min=0.0, group="adducts", advanced=True, doc="adducts")

# --- regions
_s("regions.source", "区域来源",
   "按哪条色谱曲线划分要反卷积的保留时间区域。“固定宽度的窗口”不看曲线，把整个运行（或分析时间窗）"
   "切成等宽的窗口逐个反卷积：用于产物分布在整个梯度上的酶切图谱（RNA 酶切图谱方法用它）。",
   choices=_c(("tic", "TIC（总离子流）"), ("uv", "UV"), ("bpc", "BPC（基峰）"),
              ("fixed", "固定宽度的窗口")), doc="regions")
_s("regions.window_min", "固定窗口宽度", "来源为“固定”或找不到峰时的窗口宽度。", unit="min",
   min=0.0, advanced=True, doc="regions")
_s("regions.margin_min", "区域边距", "每个区域两侧各加宽的时间。", unit="min", min=0.0,
   advanced=True, doc="regions")
_s("regions.min_frames", "区域最少扫描数", "一个区域至少包含的扫描数。", min=1, advanced=True,
   doc="regions")
_s("regions.min_snr", "区域峰的信噪比下限",
   "色谱峰高出曲线噪声这么多倍才成为区域（寡核苷酸方法用 3：单独洗脱的 2 % 杂质约为噪声的 4 倍）。",
   min=0.0, doc="regions")
_s("regions.min_rel_height", "区域峰的相对高度下限",
   "色谱峰还须达到最高峰高度的这个比例（0.001 = 0.1 %），防止主峰拖尾上的波纹成为区域。", min=0.0,
   max=1.0, advanced=True, doc="regions")
_s("regions.mass_traces", "也由质量迹线划分区域",
   "总离子流把所有离子加在一起：高背景下，一个在自身质量通道上升百倍的物种可能不在 TIC 上形成峰。开启"
   "后，质量迹线色谱（每个 1 m/z 通道高出其自身背景部分之和）中峰顶不在任何区域内的峰也成为区域。这样"
   "发现的物种会标记“仅由质量迹线发现”。", doc="regions")
_s("regions.max_mass_trace_regions", "质量迹线区域数上限",
   "「也由质量迹线划分区域」开启时，这样增加的区域最多几个（最高的峰优先）。",
   min=1, advanced=True, doc="regions")
_s("regions.rt_window", "分析时间窗",
   "[起点, 终点]（分钟，任一端可空表示从运行开始 / 到运行结束）；空：分析整个运行。只在窗内划分区域、"
   "反卷积、积分 TIC 和 UV、计算纯度与含量：用于去掉进样前沿和柱冲洗（例如 [2, 30]）。“运行开关”中的"
   "分析时间窗优先于此项。", unit="min", doc="rt-window")
_s("regions.window_trace", "窗内区域的寻峰曲线",
   "设了分析时间窗时，在哪条曲线上找区域的色谱峰。整个运行（run，默认）：积分整个运行的曲线，峰顶落在窗内的"
   "峰成为区域，所以窗内的峰与不设窗时一样被找到。截到窗内（window，以前的做法）：只积分窗内那一段曲线；"
   "TIC 斜率始终不回落时整段只有一条直线基线，从窗口起点连到终点，窗口起点处离子流较高会压低窗内所有峰，"
   "接近高度下限的峰会失去区域。两种方式的相对下限都按窗内的峰计算，噪声都按整个运行计算，区域都止于窗口"
   "两端；质量迹线区域和 TIC、UV 峰表仍在窗内读取。不设分析时间窗时不起作用。",
   choices=_c(("run", "整个运行的曲线（默认）"), ("window", "截到窗内的曲线（以前的做法）")),
   advanced=True, doc="rt-window")
_s("regions.tic_exclude", "从 TIC 中排除的离子",
   "这些 m/z 窗口内的离子强度不计入总离子流（TIC）：流动相添加剂（离子对胺、HFIP 及其簇离子、TFA、"
   "甲酸、乙酸）和污染物（硅氧烷、增塑剂）的背景离子每张扫描都有，会抬高 TIC 的基线和噪声、掩盖小峰。"
   "每条为 m/z、容差（ppm 或 Da）、极性、电荷、同位素峰数和名称，或一个 m/z 范围。按 TIC（及 BPC）划分"
   "区域、TIC 峰表和 UV 纯度的离子曲线都读取排除后的 TIC；反卷积读取的谱图不变。空：所有离子都计入"
   "（与以前相同）。离子列表须由使用者决定，内置方法不带任何条目。", doc="regions")

# --- linking
_s("linking.mass_tolerance_ppm", "关联的质量容差（ppm）", "跨扫描、跨区域把读数关联为同一物种的容差。",
   unit="ppm", min=0.0, advanced=True, doc="linking")
_s("linking.mass_tolerance_da", "关联的质量容差（Da）",
   "跨扫描、跨区域把读数关联为同一物种的容差（道尔顿）；实际容差取「关联的质量容差（ppm）」"
   "换算的值与此值中较大者，所以它决定低质量处的容差。", unit="Da", min=0.0,
   advanced=True, doc="linking")
_s("linking.min_frames", "物种最少扫描数", "一个物种至少出现在几张扫描中。", min=1, advanced=True,
   doc="linking")
_s("linking.max_gap_frames", "允许的扫描间断", "关联时最多允许连续缺几张扫描。", min=0,
   advanced=True, doc="linking")
_s("linking.noise_peak_ratio", "化学噪声判据",
   "物种提取离子色谱的最大值 / 中位数低于此值时视为化学噪声。", min=0.0, advanced=True,
   doc="linking")
_s("linking.set_aside_later_elutions", "主成分的后段洗脱不单独报告",
   "主物种在其谱带之后再次出现的同一分子（不超过其二十分之一、在谱带后 0.2 min 以上开始、同位素表明是"
   "同一分子：拖尾或柱冲洗时再洗脱）写入主物种的标记，不作为物种报告。默认关：晚洗脱的异构体也会被这样"
   "处理。寡核苷酸方法开启。", doc="linking")
_s("linking.identify_read_off", "识别错一个同位素的加合物形式",
   "另行报告的物种与其母体的质量差只差一个同位素就符合某加合物态时，也识别为加合物形式（在容差内、最多"
   "半个同位素步长，且无共洗脱物种按读数相符；若该类别的修饰也能解释，则标为“不确定”）。内置方法都关。",
   advanced=True, doc="linking")
_s("linking.mark_evidenced_only", "只用有证据的加合物标记形式",
   "标记单列的加合物形式时，只用运行有证据的加合物（阳离子、某区域拟合过的加合物、仅识别用的态），而不是"
   "模式列表中的全部加合物。内置方法都关。", advanced=True, doc="linking")
_s("linking.insource_candidates", "标记源内碎片候选",
   "把与同极性、强得多的物种共洗脱的较低质量标为源内碎片候选：母体信号至少为其「源内碎片候选：强度比」倍、"
   "质量高 1.5 Da 以上、峰顶相差不超过「源内碎片候选：峰顶时间差」，且两条反卷积曲线的相关系数不低于"
   "「源内碎片候选：曲线相关」（两者在谱带内都有足够扫描时）。质量差符合该类别常见的中性丢失（水、氨、"
   "碱基、磷酸、糖）时注明。只做标记：不删除、不合并，也不改变计入总量。默认开。", doc="insource")
_s("linking.insource_min_ratio", "源内碎片候选：强度比",
   "母体的反卷积信号（全部形式之和）至少是候选的多少倍。", min=1.0, advanced=True, doc="insource")
_s("linking.insource_rt_tol", "源内碎片候选：峰顶时间差",
   "候选与母体的峰顶最多相差多少分钟。", unit="min", min=0.0, advanced=True, doc="insource")
_s("linking.insource_min_r", "源内碎片候选：曲线相关",
   "候选与母体的反卷积曲线在候选谱带内的 Pearson 相关系数下限；扫描太少无法比较时不检验。",
   min=-1.0, max=1.0, advanced=True, doc="insource")
_s("linking.split_isobaric_forms", "按洗脱曲线拆分同量物种",
   "区分真实物种与其共洗脱物种的、质量相同的加合物形式：一个已识别的加合物形式，若其占母体的份额在一侧"
   "峰翼上升，超出扫描噪声和纯形式应有的差异（母体份额预测值的 1.5 倍），且离子出现在三个或更多电荷态"
   "上，就拆分为独立物种；较小或未确认的超出仍留在形式中，作为候选写入母体标记。需要逐扫描拟合定量。"
   "“运行开关”可对单次运行关闭。默认关；rda_iprp_neg_oligo 开启。", group="isobaric",
   doc="isobaric")
_s("linking.isobaric_min_percent", "拆分的运行份额下限",
   "低于所列物种（基础形式）这一份额的拆分仍作为候选。", unit="%", min=0.0, group="isobaric",
   advanced=True, doc="isobaric")
_s("linking.isobaric_min_form_percent", "拆分的形式份额下限",
   "低于其形式列所含数量这一份额的拆分也仍作为候选（该数量包括拆分本身和共洗脱物种放入该列的部分）；"
   "0：只用「拆分的运行份额下限」作下限。", unit="%", min=0.0, max=100.0, group="isobaric",
   advanced=True, doc="isobaric")
_s("linking.isobaric_decoder_evidence", "以解码器结果确认拆分",
   "拆分开启时：超出部分的离子高于形式的电荷态不足三个时，由解码器自己的发现确认（它在三个或更多电荷态上"
   "找到、后被计入该形式的物种）。", group="isobaric", advanced=True, doc="isobaric")
_s("linking.trim_untracked_forms", "修剪不随物种洗脱的加合物列读数",
   "从每个拟合的加合物列中去掉不随其物种洗脱的读数（例如附近更强物种的同位素拖尾），按拆分的标准判断；"
   "去掉的部分不归属任何物种，母体标记中注明占该形式的比例。需要逐扫描拟合定量。默认关。",
   group="isobaric", advanced=True, doc="isobaric")

# --- integration (each signal)
_s("integration.*.slope_sensitivity", "斜率阈值",
   "大于 0：手动设定的阈值，单位为曲线单位每分钟（1.0 在 AU 曲线和计数曲线上意义完全不同）；0：从曲线"
   "噪声读取（其导数的五倍稳健偏差，“斜率噪声”决定在哪里读）。UV 默认 0。", min=0.0,
   doc="slope-sensitivity")
_s("integration.*.peak_width", "峰宽", "预期的半高峰宽。", unit="min", min=0.0,
   doc="integration")
_s("integration.*.area_reject", "面积下限", "面积低于此值的峰不报告（0 = 不限）。", min=0.0,
   advanced=True, doc="integration")
_s("integration.*.height_reject", "峰高下限", "峰高低于此值的峰不报告（0 = 不限）。", min=0.0,
   advanced=True, doc="integration")
_s("integration.*.area_pct_reject", "面积百分比下限", "面积占总面积低于此百分比的峰不报告（0 = 不限）。",
   unit="%", min=0.0, max=100.0, doc="integration")
_s("integration.*.shoulders", "肩峰处理",
   "关：不切肩峰；垂线（drop）：在峰翼斜率减缓至少一个斜率阈值、再变陡同样多处用垂线切下肩峰（代码 S，"
   "标记“肩峰”）；切线（tangent）：按垂线处理。",
   choices=_c(("off", "关"), ("drop", "垂线切分"), ("tangent", "切线（按垂线处理）")),
   doc="integration")
_s("integration.*.tangent_skim_mode", "切线撇峰方式（保留项）", "保留项：当前处理不读取。",
   choices=_c(("standard", "标准"), ("exponential", "指数"), ("old_exponential", "旧指数"),
              ("new_exponential", "新指数")), advanced=True, doc="integration")
_s("integration.*.tail_skim_height_ratio", "后切线撇峰的峰高比",
   "母峰与子峰的峰高比高于此值时，母峰拖尾上的子峰用切线撇峰（0 = 关）。", min=0.0, advanced=True,
   doc="integration")
_s("integration.*.front_skim_height_ratio", "前切线撇峰的峰高比",
   "母峰与子峰的峰高比高于此值时，母峰前沿上的子峰用切线撇峰（0 = 关）。",
   min=0.0, advanced=True, doc="integration")
_s("integration.*.skim_valley_ratio", "撇峰的峰谷比",
   "谷高须超过子峰高度的这个百分比才撇峰。", unit="%", min=0.0, advanced=True, doc="integration")
_s("integration.*.baseline_all_valleys", "每个谷都落基线",
   "开：谷到谷基线；关：峰簇内在谷处垂线切分，共用一条直线基线（Agilent 默认）。", advanced=True,
   doc="integration")
_s("integration.*.detect_negative_peaks", "检测负峰", "也积分向下的峰（用于积分事件）。",
   advanced=True, doc="integration")
_s("integration.*.fixed_peak_width", "固定峰宽", "积分事件用：峰宽不随时间调整。", advanced=True,
   doc="integration")
_s("integration.*.max_area", "面积上限", "面积高于此值的峰不报告（0 = 不限）。", min=0.0,
   advanced=True, doc="integration")
_s("integration.*.max_height", "峰高上限", "峰高高于此值的峰不报告（0 = 不限）。", min=0.0,
   advanced=True, doc="integration")
_s("integration.*.area_unit", "面积单位",
   "面积的时间单位：以 s 结尾按秒计（信号 × 秒），否则按分钟。", advanced=True, doc="integration")
_s("integration.*.timed_events", "定时积分事件",
   "Agilent 风格的定时事件，JSON 列表，每项 {\"time\": 分钟, \"event\": 事件名, \"value\": 值}，"
   "例如 {\"time\": 1.2, \"event\": \"solvent_peak\", \"value\": null}。", advanced=True,
   doc="timed-events")
_s("integration.*.peak_end", "峰终点判据",
   "斜率（slope）：峰顶后斜率首次回到阈值内处，噪声曲线上相邻峰各有自己的基线；稳定（settled）：斜率在一个"
   "峰宽内都保持在阈值内处，期间再次上升视为越过谷，在同一峰簇内用垂线切分。",
   choices=_c(("slope", "斜率回到阈值内（0.1.2）"), ("settled", "斜率稳定一个峰宽")),
   advanced=True, doc="integration")
_s("integration.*.height_snr_reject", "峰高信噪比下限",
   "峰高低于曲线点噪声（一阶差分的稳健离散度）这么多倍的峰不报告；0 = 关。", min=0.0,
   advanced=True, doc="integration")
_s("integration.*.slope_noise", "斜率噪声的读法",
   "斜率阈值为 0（自动）时从哪里读导数噪声：整条曲线（0.1.2），或分块（每分钟一块取中位数，死体积、柱冲洗"
   "或密集峰簇不会抬高它）。UV 默认分块。",
   choices=_c(("trace", "整条曲线"), ("blocks", "分块（每分钟）")), advanced=True,
   doc="slope-sensitivity")
_s("integration.*.derivative", "求导方式",
   "成束（bunched）：曲线按四分之一峰宽平均后逐点求导（0.1.2）；Savitzky-Golay：半个峰宽的二阶 SG 导数，"
   "用于等间隔采样的曲线。峰顶、谷和峰起点都在成束曲线上读。",
   choices=_c(("bunched", "成束（0.1.2）"), ("savgol", "Savitzky-Golay")), advanced=True,
   doc="integration")
_s("integration.*.baseline_penetration", "基线穿透",
   "保持（keep，默认）：谷连接的一组峰共用一条直线基线，从第一个峰的起点画到最后一个峰的终点，峰之间在谷处"
   "垂线切分。重画（redraw）：只在这条直线整体高出某个峰段一倍点噪声以上时起作用（保持时该峰段得负峰高而被"
   "丢弃）：基线改画到被直线穿过的谷点（代码 P），其余谷仍垂线切分；这一组里自身谷到谷高度不足三倍点噪声的"
   "峰段不报告（肩峰段照常报告）。其余峰组与保持完全相同。斜率阈值手动设得远小于曲线噪声（例如 1e8 计数的"
   " TIC 用 1.0）时斜率始终不回落，整个窗口连成一组，小峰消失、峰面积随窗口起止而变：这时可改为重画。",
   choices=_c(("keep", "保持直线基线（默认）"), ("redraw", "在被穿过的谷处重画")), advanced=True,
   doc="baseline-penetration")

# --- ms2
_s("ms2.read", "读取二级谱并关联组分",
   "读取文件中的二级及更高级谱图，并把每张谱图关联到当时在洗脱、且离子落在其隔离窗内的组分"
   "（结果中的 ms2）。谱图与一级谱同一遍读取，不做碎片反卷积，所以没有二级谱的运行不增加任何开销；"
   "关闭则完全不读。碎片的去卷积与按序列注释尚未实现。", doc="ms2")
_s("ms2.isolation_half_width_mz", "隔离窗半宽（未给出时）",
   "谱图给出了前体 m/z 但没有给出隔离窗时，按前体 m/z 两侧各这么宽当作隔离窗；文件给出隔离窗时按文件的用。",
   unit="m/z", min=0.0, advanced=True, doc="ms2")
_s("ms2.rt_tolerance_min", "关联的保留时间容差",
   "二级谱的采集时间可以落在组分洗脱范围之外多少分钟仍算关联。", unit="min", min=0.0, advanced=True,
   doc="ms2")
_s("ms2.min_elution_fraction", "关联所需的洗脱份额",
   "在该二级谱的保留时间上，组分的反卷积曲线至少要达到其峰顶的这一比例，才认为它当时在洗脱。",
   min=0.0, max=1.0, advanced=True, doc="ms2")
_s("ms2.max_scans_listed", "每个组分列出的谱图数",
   "结果中每个组分最多列出多少张二级谱（按总离子强度从高到低），未关联谱图的清单也用同一上限；"
   "计数不受此项影响。", min=0, advanced=True, doc="ms2")

# --- small molecules
_s("small_molecule.formula_search", "小分子分子式候选",
   "对小分子类的组分，按单同位素质量和同位素分布给出分子式候选，并指出同位素分布提示的元素（M+2 的 Cl、Br，"
   "M−1 的 B，S、Si、Se 和所列金属），标记共洗脱的二聚体（[2M+H]+ 等）和被单列为分子的加合离子"
   "（结果中的 small_molecule）。只作提示，不改变任何含量。", doc="small-molecule")
_s("small_molecule.elements", "分子式可含的元素",
   "每个分子式都可以含的元素，用空格或逗号分隔。默认 C H N O P S F Cl Br I。", doc="small-molecule")
_s("small_molecule.extra_elements", "样品可能含的其它元素",
   "样品可能还含的元素：B、Si（硼酸酯、硅基保护或活化中间体）、Se，以及催化剂或试剂带入的金属"
   "（Pd、Ru、Rh、Ni、Cu、Fe、Zn、Sn、Pt、Ir 等）。同位素提示只尝试这里列出的金属，"
   "因为一个 Ni 或 Cu 与一个 Cl 的同位素分布在多数谱图上相近。", doc="small-molecule")
_s("small_molecule.element_limits", "元素数目的先验知识",
   "已知的元素数目：「Cl:2, Pd:1」规定最多几个原子，「B:1-1」规定数目范围（恰好一个硼）。"
   "未写的元素按默认上限：N 20、O 30、P 3、S 4、F 9、Cl 4、Br 3、I 3、B 2、Si 4、Se 1、金属 1。",
   doc="small-molecule")
_s("small_molecule.tol_ppm", "分子式的质量容差",
   "分子式的单同位素质量与测得质量之差的上限。", unit="ppm", min=0.0, doc="small-molecule")
_s("small_molecule.max_mass", "给出分子式的质量上限",
   "单同位素质量高于此值的组分不给分子式（质量越大，容差内的分子式越多）。", unit="Da", min=0.0,
   advanced=True, doc="small-molecule")
_s("small_molecule.max_species", "给出分子式的组分数",
   "按量从大到小，最多为多少个组分（同位素簇）给出分子式。", min=0, advanced=True,
   doc="small-molecule")
_s("small_molecule.max_candidates", "每个组分列出的分子式数",
   "每个组分最多列出多少个分子式候选；候选总数另行给出。", min=1, advanced=True,
   doc="small-molecule")
_s("small_molecule.dimer_check", "标记二聚体和加合离子",
   "质量为另一共洗脱组分两倍（加上 Na、K 或 NH4 代替 H）的组分标记为其非共价二聚体；质量比另一共洗脱组分"
   "多一个 NH4+、Na+、K+ 等的组分标记为其加合离子。只标记，不删除或合并。", doc="small-molecule")
_s("small_molecule.dimer_rt_tolerance_min", "二聚体与单体的保留时间容差",
   "二聚体（或加合离子）与其单体的峰顶最多相差多少分钟。", unit="min", min=0.0, advanced=True,
   doc="small-molecule")

# --- polymers
def _polymer_choices() -> list[dict]:
    from .chem.polymer_library import POLYMERS

    return _c((None, "未指定")) + _c(*[(p.id, p.name_zh) for p in POLYMERS.values()])


_s("polymer.polymer", "聚合物",
   "样品所含的聚合物（辅料或高分子原料）：按它的重复单元找寡聚物系列，按它的端基读出每个系列，给出聚合度分布、"
   "数均与重均分子量和分散度（结果中的 polymer）。只读取组分，不改变任何组分或含量。",
   choices=_polymer_choices(), doc="polymer")
_s("polymer.units", "重复单元",
   "代替所选聚合物的单元：单元代号（EO、PO、VP、LA、GA、CL、Glc、DMS、HP、HE、Me、SBE、rA、VAc）"
   "或分子式，用空格或逗号分隔；一个为均聚物，两个为共聚物或取代链（如 EO PO）。", doc="polymer")
_s("polymer.end_groups", "其它端基",
   "除聚合物自带的端基外，还要比对的端基：分子式（CH4O）或质量（Da），用空格或逗号分隔；"
   "可写减号表示缺少的部分（H2O-HPO3）。", doc="polymer")
_s("polymer.scan", "未指定时扫描常见单元",
   "未指定聚合物或单元时，仍在 20 kDa 以下的组分中寻找常见单元（EO、PO、VP、LA、GA、CL、Glc、DMS）的"
   "寡聚物系列：辅料、或 PEG、PPG、硅油等污染。找到时在结果中列出并给出提示。", doc="polymer")
_s("polymer.min_members", "系列的最少聚合度个数",
   "指定聚合物时，一个系列至少要有多少个不同的聚合度。", min=2, advanced=True, doc="polymer")
_s("polymer.scan_min_members", "扫描到的系列的最少聚合度个数",
   "扫描常见单元时，一个系列至少要有多少个不同的聚合度（比指定时更严，以免偶然的等间距组分）。", min=2,
   advanced=True, doc="polymer")
_s("polymer.max_gap", "系列中可缺的聚合度",
   "系列中相邻两个聚合度之间最多可以缺几个（信号弱、未检出的寡聚物）；缺得更多则分成两个系列。", min=0,
   advanced=True, doc="polymer")
_s("polymer.mass_tolerance_da", "系列的质量容差（Da）",
   "组分的平均质量与其系列的偏差上限，以 Da 计；实际容差取此值与「系列的质量容差（ppm）」按质量折算的值中较大者。", unit="Da", min=0.0,
   advanced=True, doc="polymer")
_s("polymer.mass_tolerance_ppm", "系列的质量容差（ppm）",
   "组分的平均质量与其系列的偏差上限，以质量的百万分比计，质量大时起作用；实际容差取此值折算的 Da 与「系列的质量容差（Da）」中较大者。", unit="ppm", min=0.0, advanced=True, doc="polymer")
_s("polymer.mono_tolerance_ppm", "端基比对的单同位素容差",
   "组分有单同位素质量时，端基还要在此容差内与之相符（至少 0.01 Da）。", unit="ppm", min=0.0,
   advanced=True, doc="polymer")
_s("polymer.merge_ion_forms", "合并其它离子携带的形式",
   "以铵离子等为电荷载体时，一个电荷由质子、Na+ 或 K+ 携带的离子读出的质量偏离一个固定值，"
   "单独成为一个系列；开启时把它标为所属系列的离子形式，并把它按聚合度计入该系列的分布（with_forms）。",
   doc="polymer")

# --- quant
_s("quant.purity_signal", "纯度所用信号",
   "按哪条色谱曲线的峰表计算面积纯度，以及设了校准时的效价（potency）；物种的含量"
   "百分比不受影响。UV（默认；运行没有 UV 时改用第一条 TIC）；TIC；反卷积 EIC："
   "目前没有与之对应的峰表，按第一条 TIC 计算。没有 UV 检测器、或 UV 上有不出"
   " MS 信号的干扰时选 TIC。",
   choices=_c(("uv", "UV"), ("tic", "TIC"), ("deic", "反卷积 EIC")), doc="quant")
_s("quant.impurity_floor_pct", "杂质表下限", "低于此份额的物种不列入杂质表。", unit="%", min=0.0,
   doc="quant")
_s("quant.main_species", "主物种（保留项）", "保留项：当前处理以最强物种为主成分，不读取此项。",
   advanced=True, doc="quant")
_s("quant.sample_amount", "样品量（标示量）", "用于计算含量占标示量的百分比；空：不计算。",
   min=0.0, doc="quant")
_s("quant.merge_adduct_forms", "合并加合物形式",
   "关：识别出的加合物形式列在其母体旁，各物种的主百分比为基础形式的份额；开：计入母体，主百分比为全部"
   "形式的份额（防护规则排除的形式除外）。两种百分比总是一并给出。“运行开关”可对单次运行改变。",
   doc="merge-adduct-forms")
_s("quant.uv_purity_scope", "UV 纯度计入范围",
   "UV 面积纯度计入哪些峰：全部（0.1.2：除溶剂峰外的所有峰）；样品峰（除已证明不属于样品的峰：溶剂事件、"
   "在样品洗脱范围外且无其物种、无物种的宽鼓包、峰范围内无离子）；有物种信号的峰（每单位 UV 面积的物种"
   "信号达到最强者的“物种信号下限”）。选后两者时三种读数都写出，所选为主读数。",
   choices=_c(("all", "全部峰（0.1.2）"), ("sample", "样品峰"), ("ms", "有物种信号的峰")),
   doc="uv-purity-scope")
_s("quant.uv_ms_min_response", "物种信号下限",
   "UV 峰每单位 UV 面积的反卷积物种信号，占含最多者的比例。", min=0.0, max=1.0, advanced=True,
   doc="uv-purity-scope")
_s("quant.uv_hump_width", "宽鼓包宽度",
   "一串相连的 UV 峰半高宽超过这么多个参照峰宽、且无样品物种或完全在其洗脱范围外时，视为宽鼓包（柱冲洗）"
   "而不是峰；0 = 关。", min=0.0, advanced=True, doc="uv-purity-scope")
_s("quant.uv_zone_margin", "样品洗脱范围的余量",
   "样品洗脱范围：从份额 ≥ 0.1 % 的物种的第一个到最后一个峰顶，两侧再加宽这么多个峰宽"
   "（integration.uv.peak_width）。", unit="× 峰宽", min=0.0, advanced=True,
   doc="uv-purity-scope")

# --- calibration
_s("quant.calibration.mode", "校准方式",
   "无：不计算含量；外标：按标准曲线（各级的量与面积）；响应因子：量 = 面积 / 响应因子。",
   choices=_c(("none", "无"), ("external", "外标曲线"), ("response_factor", "响应因子")),
   group="calibration", doc="calibration")
_s("quant.calibration.levels", "校准级别",
   "外标曲线的各级，JSON 列表 [[量, 面积], ...]。", group="calibration", doc="calibration")
_s("quant.calibration.weighting", "回归加权",
   "外标曲线（面积对量的最小二乘）的加权：不加权，或按 1/x、1/x² 加权，x 为量。校准级别跨几个数量级、"
   "低浓度点的相对误差要求较严时用 1/x 或 1/x²。",
   choices=_c(("none", "不加权"), ("1/x", "1/x"), ("1/x2", "1/x²")), group="calibration",
   doc="calibration")
_s("quant.calibration.force_zero", "过原点", "外标曲线强制过原点。", group="calibration",
   doc="calibration")
_s("quant.calibration.response_factor", "响应因子", "校准方式为“响应因子”时：面积 / 量。",
   min=0.0, group="calibration", doc="calibration")
_s("quant.calibration.amount_unit", "量的单位", "含量的单位，例如 mg/mL。", group="calibration",
   doc="calibration")

# --- saturation
_s("saturation.esi_ratio_drop", "ESI 饱和判据",
   "相对 UV，MS 响应在峰顶比两翼低这个比例（0.25 = 25 %）以上时标记 ESI 饱和。", min=0.0, max=1.0,
   doc="saturation")
_s("saturation.flat_top_fraction", "TIC 平顶判据", "TIC 在峰的这个比例以上范围内呈平顶时标记饱和。",
   min=0.0, max=1.0, doc="saturation")
_s("saturation.detector_level", "检测器饱和电平",
   "MS 谱图中高于此强度的信号视为检测器削顶；空：由数据判断。", min=0.0, advanced=True,
   doc="saturation")
_s("saturation.uv_delay_min", "UV 与 MS 的时间差",
   "UV 相对 MS 的延迟（分钟；UV 滞后于 MS 为正，MS 在 UV 下游时通常为负）。空：由体积和流速计算，二者"
   "未知时由运行估计。", unit="min", doc="uv-delay")

# --- report
_s("report.title", "报告标题",
   "保留项：目前本机程序的 HTML 报告不读取此值，标题总是“LC-MS deconvolution report:"
   " 运行名”。网页版 Word/PDF 报告的标题在「报告与导出」页填写。",
   doc="report")
_s("report.plots", "报告中绘图", "本机程序的 HTML 报告是否附图。网页版的图在界面中查看和保存。",
   advanced=True, doc="report")
_s("report.max_species_plots", "报告中的物种图数上限", "本机程序的报告最多为几个物种绘图。", min=0,
   advanced=True, doc="report")

#: the run switches (not method settings): processing's arguments, as the command line gives them
CLI_ROWS: list[dict[str, Any]] = [
    {"key": "cli.merge_adduct_forms", "label_zh": "合并加合物形式（本次运行）",
     "help_zh": "按方法：用 quant.merge_adduct_forms；合并 / 不合并：本次运行改用所选（命令行 "
                "--merge-adduct-forms / --no-merge-adduct-forms）。处理后也可在结果中切换，无需重新处理。",
     "type": "choice", "choices": _c((None, "按方法"), (True, "合并"), (False, "不合并")),
     "value": None, "default": None, "nullable": True, "doc": "merge-adduct-forms"},
    {"key": "cli.split_isobaric_forms", "label_zh": "同量物种拆分（本次运行）",
     "help_zh": "按方法：用 linking.split_isobaric_forms；关闭：本次运行不拆分（命令行 "
                "--no-isobaric-split）；开启：本次运行拆分。",
     "type": "choice", "choices": _c((None, "按方法"), (True, "开启"), (False, "关闭")),
     "value": None, "default": None, "nullable": True, "doc": "isobaric"},
    {"key": "cli.rt_window", "label_zh": "分析时间窗（本次运行）",
     "help_zh": "[起点, 终点]（分钟，任一端可空）；空：用方法的 regions.rt_window（命令行 --rt-window "
                "START END）。",
     "type": "list", "item_type": "float", "length": 2, "item_nullable": True, "unit": "min",
     "value": None, "default": None, "nullable": True, "doc": "rt-window"},
    {"key": "cli.assume_polarity", "label_zh": "未标极性扫描的极性（本次运行）",
     "help_zh": "按方法：用 acquisition.assume_polarity；否则本次运行按所选读取未标极性的扫描（命令行 "
                "--assume-polarity）。",
     "type": "choice", "choices": _c((None, "按方法"), ("positive", "正离子"), ("negative", "负离子"),
                                     ("cycle", "按极性切换周期")),
     "value": None, "default": None, "nullable": True, "doc": "assume-polarity"},
]
CLI_KEYS = tuple(r["key"] for r in CLI_ROWS)


# ------------------------------------------------------------------ rows
def _plain(value):
    if isinstance(value, dict):
        return {str(k): _plain(v) for k, v in value.items()}
    if isinstance(value, (list, tuple)):
        return [_plain(v) for v in value]
    if dataclasses.is_dataclass(value) and not isinstance(value, type):
        return _plain(value.to_dict() if hasattr(value, "to_dict") else dataclasses.asdict(value))
    if isinstance(value, bool) or value is None or isinstance(value, (int, str)):
        return value
    if isinstance(value, float):
        return value if math.isfinite(value) else None
    if type(value).__name__ == "bool_":
        return bool(value)
    if isinstance(value, numbers.Integral):
        return int(value)
    if isinstance(value, numbers.Real):
        return float(value)
    return str(value)


def _type_of(annotation: str) -> dict[str, Any]:
    """A row's type keys from a field's annotation (a string: the module uses postponed
    annotations)."""
    parts = _top_level(str(annotation).replace(" ", ""))
    nullable = "None" in parts
    core = "|".join(x for x in parts if x != "None")
    if core in ("bool",):
        return {"type": "bool", "nullable": nullable}
    if core in ("int",):
        return {"type": "int", "nullable": nullable}
    if core in ("float", "int|float", "float|int"):
        return {"type": "float", "nullable": nullable}
    if core == "str":
        return {"type": "str", "nullable": nullable}
    m = re.fullmatch(r"list\[(float|int|str)(\|None)?\]", core)
    if m:
        return {"type": "list", "item_type": m[1], "item_nullable": bool(m[2]),
                "nullable": nullable}
    return {"type": "json", "nullable": nullable}


def _top_level(annotation: str) -> list[str]:
    """The ``|``-separated parts of an annotation outside its brackets."""
    parts, depth, cur = [], 0, ""
    for ch in annotation:
        if ch == "|" and depth == 0:
            parts.append(cur)
            cur = ""
            continue
        depth += {"[": 1, "]": -1}.get(ch, 0)
        cur += ch
    return parts + [cur]


def _default_of(cls: type, f: dataclasses.Field):
    if f.default is not dataclasses.MISSING:
        return f.default
    if f.default_factory is not dataclasses.MISSING:  # type: ignore[misc]
        return f.default_factory()  # type: ignore[misc]
    return None


def _fields(cls: type) -> list[dataclasses.Field]:
    return [f for f in dataclasses.fields(cls)
            if f.metadata.get("setting", True) and (cls, f.name) not in _NOT_WRITTEN]


def _get(d: dict, path: str):
    node = d
    for part in path.split("."):
        if not isinstance(node, dict) or part not in node:
            raise KeyError(path)
        node = node[part]
    return node


def _as_method(method):
    """A :class:`~lcmsdeconv.core.method.Method` from a Method, its file content (dict), a method
    file's YAML text or a bundled method's name."""
    if isinstance(method, M.Method):
        return method
    if method is None:
        return M.Method()
    if isinstance(method, dict):
        return M.Method.from_dict(method)
    text = str(method)
    if "\n" not in text and ":" not in text and M.bundled_method_path(text):
        return M.Method.load(text)
    import yaml

    return M.Method.from_dict(yaml.safe_load(text) or {})


def _row(key: str, spec_key: str, cls: type, f: dataclasses.Field, value, default,
         group: str | None = None, label_prefix: str = "") -> dict[str, Any]:
    spec = SPEC.get(spec_key, {})
    group = spec.get("group") or group or key.split(".")[0]
    row: dict[str, Any] = {
        "key": key, "group": group, "group_zh": GROUP_ZH.get(group, group),
        "label_zh": label_prefix + spec.get("label_zh", f.name),
        "label_en": key, "help_zh": spec.get("help_zh", ""),
        **_type_of(f.type)}
    choices = spec["choices_fn"]() if "choices_fn" in spec else spec.get("choices")
    if choices is not None and row["type"] in ("str", "bool"):
        row["type"] = "choice"
    if choices is not None:
        choices = [dict(c) for c in choices]
        if not any(_same(value, c["value"]) for c in choices):  # a value the list lacks: kept
            choices.append({"value": value, "label_zh": f"{value}（方法中的值）"})
        row["choices"] = choices
        if any(c["value"] is None for c in choices):
            row["nullable"] = True
    for k in ("unit", "min", "max", "item_choices", "item_min"):
        if k in spec:
            row[k] = spec[k]
    if row["type"] == "list" and key.endswith(("mass_range", "charge_range", "mz_range",
                                               "rt_window")):
        row["length"] = 2
    row["value"] = _plain(value)
    row["default"] = _plain(default)
    row["doc"] = f"{DOC_PAGE}#{spec.get('doc') or GROUP_ANCHOR.get(group, group)}"
    row["advanced"] = bool(spec.get("advanced", False))
    return row


def rows(method=None) -> list[dict[str, Any]]:
    """The settings rows of ``method`` (a Method, its file content, a method file's YAML text or a
    bundled method's name; None: the default method), the run switches first, then the method's
    settings group by group. JSON-able."""
    m = _as_method(method)
    d = m.to_dict()
    out: list[dict[str, Any]] = []
    for r in CLI_ROWS:
        row = copy.deepcopy(r)
        row.update(group="cli", group_zh=GROUP_ZH["cli"], label_en=r["key"],
                   doc=f"{DOC_PAGE}#{r['doc']}", advanced=False)
        out.append(row)
    for f in _fields(M.Method):
        if f.name in ("name", "description"):
            out.append(_row(f.name, f.name, M.Method, f, d.get(f.name), _default_of(M.Method, f),
                            group="method"))
    for section, cls in SECTIONS:
        for f in _fields(cls):
            if (section, f.name) in _NESTED:
                continue
            key = f"{section}.{f.name}"
            try:
                value = _get(d, key)
            except KeyError:
                if not (f.metadata.get("omit_empty") or f.metadata.get("omit_default")):
                    continue
                value = _default_of(cls, f)  # left out of the method file while empty/default
            row = _row(key, key, cls, f, value, _default_of(cls, f), group=section.split(".")[0])
            out.append(_tic_exclude_row(row) if key == TIC_EXCLUDE_KEY
                       else _additives_row(row) if key == ADDITIVES_KEY else row)
    integ = d.get("integration") or {}
    order = [s for s in SIGNALS if s in integ] + [s for s in integ if s not in SIGNALS]
    for signal in order:
        for f in _fields(M.IntegrationSettings):
            key = f"integration.{signal}.{f.name}"
            default = _default_of(M.IntegrationSettings, f)
            if signal == "uv" and f.name in M.UV_DEFAULTS:
                default = M.UV_DEFAULTS[f.name]
            if f.name in (integ.get(signal) or {}):
                value = integ[signal][f.name]
            elif f.metadata.get("omit_default"):
                value = default  # left out of the method file while at its default
            else:
                continue
            out.append(_row(key, f"integration.*.{f.name}", M.IntegrationSettings, f,
                            value, default, group=f"integration.{signal}"))
    rank = {g: i for i, (g, _, _) in enumerate(GROUPS)}
    out.sort(key=lambda r: rank.get(r["group"], len(rank)))  # stable: field order within groups
    return out


#: the setting of the ions left out of the TIC (:mod:`lcmsdeconv.chrom.tic`)
TIC_EXCLUDE_KEY = "regions.tic_exclude"
ADDITIVES_KEY = "deconvolution.adducts.additives"


def _additives_row(row: dict[str, Any]) -> dict[str, Any]:
    """The row of ``deconvolution.adducts.additives`` with what its editor needs: ``editor``
    "additives", ``additive_choices`` (:func:`lcmsdeconv.chem.additives.choices`: value, label,
    role, formula) and ``roles`` (role: its name), in the order the page groups them. Entries
    not in the list (a reagent "NAME=FORMULA" of the method's own) are kept as written."""
    from .chem import additives as A

    row.update({"editor": "additives", "item_type": "str",
                "additive_choices": A.choices(), "roles": dict(A.ROLES)})
    return row
#: settings the method file leaves out while they are empty (:meth:`Method.to_dict`)
OMIT_EMPTY_KEYS = ({f"regions.{f.name}" for f in dataclasses.fields(M.RegionSettings)
                    if f.metadata.get("omit_empty")}
                   | {f"deconvolution.adducts.{f.name}" for f in dataclasses.fields(M.AdductSettings)
                      if f.metadata.get("omit_empty")})
#: integration settings the method file leaves out while they hold their default
#: (:meth:`Method.to_dict`), by field name with that default
OMIT_DEFAULT_INTEGRATION = {f.name: f.default for f in dataclasses.fields(M.IntegrationSettings)
                            if f.metadata.get("omit_default")}
#: region settings the method file leaves out while they hold their default, by key with that
#: default (regions.window_trace)
OMIT_DEFAULT_KEYS = {f"regions.{f.name}": f.default for f in dataclasses.fields(M.RegionSettings)
                     if f.metadata.get("omit_default")}


def _tic_exclude_row(row: dict[str, Any]) -> dict[str, Any]:
    """The row of ``regions.tic_exclude`` (type ``json``: a list of mappings) with what a table
    editor needs: ``editor`` "tic_exclude", the columns of a point entry (``item_fields``) and of
    a range entry (``range_fields``), each {key, label_zh, type, default?, min?, max?,
    choices?}, ``max_items``, and ``presets``: common background ions of LC-MS mobile phases
    with their m/z computed from their formulas (:func:`lcmsdeconv.chrom.tic.additive_ions`),
    offered as suggestions only (adding one adds all of its ``entries``). ``nullable``: an empty
    value (null, an empty text) is the empty list, so clearing the field removes every entry."""
    from .chrom import tic as T

    pol = _c(("both", "两种极性"), ("positive", "正离子"), ("negative", "负离子"))
    row.update({
        "nullable": True,
        "editor": "tic_exclude",
        "item_fields": [
            {"key": "mz", "label_zh": "m/z", "type": "float", "min": 0.0},
            {"key": "tol", "label_zh": "容差", "type": "float", "min": 0.0,
             "default": T.POINT_DEFAULTS["tol"]},
            {"key": "tol_unit", "label_zh": "单位", "type": "choice",
             "choices": _c(("ppm", "ppm"), ("Da", "Da")), "default": T.POINT_DEFAULTS["tol_unit"]},
            {"key": "polarity", "label_zh": "极性", "type": "choice", "choices": pol,
             "default": "both"},
            {"key": "charge", "label_zh": "电荷", "type": "int", "min": 1, "max": T.MAX_CHARGE,
             "default": T.POINT_DEFAULTS["charge"]},
            {"key": "isotopes", "label_zh": "同位素峰数", "type": "int", "min": 0,
             "max": T.MAX_ISOTOPES, "default": T.POINT_DEFAULTS["isotopes"]},
            {"key": "label", "label_zh": "名称", "type": "str"}],
        "range_fields": [
            {"key": "mz_min", "label_zh": "m/z 下限", "type": "float", "min": 0.0},
            {"key": "mz_max", "label_zh": "m/z 上限", "type": "float", "min": 0.0},
            {"key": "polarity", "label_zh": "极性", "type": "choice", "choices": pol,
             "default": "both"},
            {"key": "label", "label_zh": "名称", "type": "str"}],
        "max_items": T.MAX_ENTRIES,
        "tol_max": dict(T.MAX_TOL),
        "presets": T.additive_ions()})
    return row


def _check_tic_exclude(key: str, value, errors: list) -> None:
    """The entries of ``regions.tic_exclude`` (:func:`lcmsdeconv.chrom.tic.entry_errors`)."""
    from .chrom.tic import entry_errors

    for _i, en, zh in entry_errors(value):
        errors.append(_err(key, zh, en))


def row_keys(method=None) -> list[str]:
    """The keys of :func:`rows`."""
    return [r["key"] for r in rows(method)]


# ------------------------------------------------------------------ overrides
class SettingsError(ValueError):
    """Settings a form sent that cannot be used: ``errors`` lists each as {key, message_zh,
    message_en}; the message is the Chinese texts, each with its English one."""

    def __init__(self, errors: list[dict[str, str]]):
        self.errors = errors
        super().__init__("；".join(f"{e['message_zh']}（{e['message_en']}）" for e in errors))

    @property
    def message_zh(self) -> str:
        return "；".join(e["message_zh"] for e in self.errors)

    @property
    def message_en(self) -> str:
        return "; ".join(e["message_en"] for e in self.errors)


def _err(key: str, zh: str, en: str) -> dict[str, str]:
    return {"key": key, "message_zh": f"{key}：{zh}", "message_en": f"{key}: {en}"}


def _number(value, want: str):
    """``value`` as a number of kind ``want`` ("int" or "float"); a numeric text is read. Raises
    ValueError otherwise."""
    if isinstance(value, bool):
        raise ValueError("bool")
    if isinstance(value, str):
        text = value.strip()
        value = float(text) if text else None
        if value is None:
            raise ValueError("empty")
    if not isinstance(value, numbers.Real) or not math.isfinite(float(value)):
        raise ValueError("not a number")
    if want == "int":
        if float(value) != int(float(value)):
            raise ValueError("not whole")
        return int(float(value))
    return float(value)


def _check_number(key: str, row: dict, value, want: str, errors: list, label: str = "") -> Any:
    try:
        v = _number(value, want)
    except (TypeError, ValueError):
        kind = "整数" if want == "int" else "数值"
        errors.append(_err(key, f"{label}须为{kind}，收到 {value!r}",
                           f"{label}must be a {'whole number' if want == 'int' else 'number'}, "
                           f"not {value!r}"))
        return None
    lo = row.get("item_min") if label else row.get("min")
    hi = None if label else row.get("max")
    if lo is not None and v < lo:
        errors.append(_err(key, f"{label}不能小于 {lo:g}（收到 {v:g}）",
                           f"{label}must be at least {lo:g}, not {v:g}"))
    if hi is not None and v > hi:
        errors.append(_err(key, f"{label}不能大于 {hi:g}（收到 {v:g}）",
                           f"{label}must be at most {hi:g}, not {v:g}"))
    return v


def _same(a, b) -> bool:
    """Whether two choice values are the same (true is not 1, and null is only null)."""
    if isinstance(a, bool) or isinstance(b, bool) or a is None or b is None:
        return a is b
    return a == b


def check_value(row: dict, value, errors: list | None = None):
    """``value`` checked against its settings ``row`` and given the row's type (a numeric text read
    as a number, ``"true"``/``"false"`` as a switch, a JSON text as a list); the errors found are
    appended to ``errors`` (a :class:`SettingsError` is raised where none is given)."""
    own = errors is None
    errors = [] if own else errors
    key, kind = row["key"], row["type"]
    n0 = len(errors)
    out = value
    if value is None or (isinstance(value, str) and not value.strip() and kind != "str"):
        if not row.get("nullable"):
            errors.append(_err(key, "不能为空", "must not be empty"))
        out = None
    elif kind == "bool":
        if isinstance(value, str) and value.strip().lower() in ("true", "false"):
            value = value.strip().lower() == "true"
        if not isinstance(value, bool):
            errors.append(_err(key, f"须为开或关（true / false），收到 {value!r}",
                               f"must be true or false, not {value!r}"))
        out = value
    elif kind == "choice":
        allowed = [c["value"] for c in row.get("choices") or []]
        if isinstance(value, str) and value.strip().lower() in ("true", "false") and any(
                isinstance(a, bool) for a in allowed):
            value = value.strip().lower() == "true"
        if not any(_same(value, a) for a in allowed):
            names = "、".join("空" if a is None else {True: "开", False: "关"}.get(a, str(a))
                             if isinstance(a, bool) or a is None else str(a) for a in allowed)
            errors.append(_err(key, f"只能是 {names} 之一，收到 {value!r}",
                               f"must be one of {', '.join(map(str, allowed))}, not {value!r}"))
        out = value
    elif kind in ("int", "float"):
        out = _check_number(key, row, value, kind, errors)
    elif kind == "str":
        if not isinstance(value, str):
            errors.append(_err(key, f"须为文字，收到 {value!r}", f"must be text, not {value!r}"))
        elif not value.strip():  # an empty text: not set where the row may be empty
            if row.get("nullable"):
                value = None
            elif row.get("default") != "":
                errors.append(_err(key, "不能为空", "must not be empty"))
        out = value
    elif kind == "list":
        if isinstance(value, str):
            try:
                value = json.loads(value)
            except ValueError:
                value = [v.strip() for v in value.split(",") if v.strip()]
        if not isinstance(value, (list, tuple)):
            errors.append(_err(key, f"须为列表，收到 {value!r}", f"must be a list, not {value!r}"))
            out = value
        else:
            if row.get("length") is not None and len(value) != row["length"]:
                errors.append(_err(key, f"须有 {row['length']} 项，收到 {len(value)} 项",
                                   f"must hold {row['length']} values, not {len(value)}"))
            items = []
            for i, v in enumerate(value):
                label = f"第 {i + 1} 项"
                if v is None or (isinstance(v, str) and not v.strip()):
                    if not row.get("item_nullable"):
                        errors.append(_err(key, f"{label}不能为空", f"value {i + 1} must not be "
                                                                   "empty"))
                    items.append(None)
                elif row.get("item_type") in ("int", "float"):
                    items.append(_check_number(key, row, v, row["item_type"], errors,
                                               label=label))
                else:
                    if not isinstance(v, str):
                        errors.append(_err(key, f"{label}须为文字，收到 {v!r}",
                                           f"value {i + 1} must be text, not {v!r}"))
                    allowed = [c["value"] for c in row.get("item_choices") or []]
                    if allowed and v not in allowed:
                        errors.append(_err(key, f"{label}只能是 {'、'.join(allowed)} 之一，收到 "
                                                f"{v!r}", f"value {i + 1} must be one of "
                                                          f"{', '.join(allowed)}, not {v!r}"))
                    items.append(v)
            out = items
    else:  # json
        if isinstance(value, str):
            try:
                value = json.loads(value)
            except ValueError as exc:
                errors.append(_err(key, f"不是有效的 JSON：{exc}", f"is no valid JSON: {exc}"))
        if not isinstance(value, (list, dict)):
            errors.append(_err(key, f"须为 JSON 列表，收到 {value!r}",
                               f"must be a JSON list, not {value!r}"))
        out = value
    if own and len(errors) > n0:
        raise SettingsError(errors)
    return out


_LOADER_ERRORS = [
    (r"regions\.rt_window: the start \((\S+) min\) must come before the end \((\S+) min\)",
     lambda m: f"regions.rt_window：分析时间窗的起点（{m[1]} min）须早于终点（{m[2]} min）"),
    (r"regions\.rt_window: (.+) is no time in minutes",
     lambda m: f"regions.rt_window：{m[1]} 不是以分钟计的时间"),
    (r"([a-z_.]+): '(.+)': no adduct '(.+)' is known",
     lambda m: f"{m[1]}：加合物态 {m[2]} 中的 {m[3]} 不是已知的加合物"),
    (r"([a-z_.]+): '(.+)' names no adduct state.*",
     lambda m: f"{m[1]}：{m[2]} 不是加合物态的写法（按输出中的写法，例如 +177.16 或 +2Na+K）"),
    (r"(?P<key>[a-z_]+(?:\.[a-z_]+)+) must be (?P<what>.*?)(?:, not (?P<v>.*))?",
     lambda m: f"{m['key']} 的值不被接受（要求：{m['what']}）"),
]


def _loader_error_zh(text: str) -> str:
    """A method loader's refusal (English) in Chinese, by its form."""
    for pattern, fn in _LOADER_ERRORS:
        m = re.fullmatch(pattern, text, re.S)
        if m:
            return fn(m)
    return f"设置不被接受：{text}"


#: settings whose two values are a range: (key, whether the two may be equal)
RANGE_KEYS = {"deconvolution.mass_range": False, "deconvolution.charge_range": True,
              "deconvolution.mz_range": False}
#: the analyser types' resolution exponent and usual reference m/z
#: (:class:`lcmsdeconv.chem.instrument.InstrumentModel`)
KIND_EXPONENT = {"tof": 0.0, "orbitrap": -0.5, "fticr": -1.0}
KIND_MZ_REF = {"tof": 1000.0, "orbitrap": 200.0, "fticr": 400.0}


def _check_range(key: str, value, equal_ok: bool, errors: list) -> None:
    """A [low, high] setting's two values in order (an empty end is open)."""
    if not isinstance(value, (list, tuple)) or len(value) != 2:
        return
    lo, hi = value
    if lo is None or hi is None:
        return
    if lo > hi or (lo == hi and not equal_ok):
        rel = "不能大于" if equal_ok else "须小于"
        errors.append(_err(key, f"下限（{lo:g}）{rel}上限（{hi:g}）",
                           f"the low end ({lo:g}) must be {'at most' if equal_ok else 'below'} "
                           f"the high end ({hi:g})"))


def _check_adducts(key: str, names, errors: list) -> None:
    """Adduct names of ``include`` / ``exclude``: each one the adduct table holds, or a formula
    that adds mass (as :class:`lcmsdeconv.chem.adducts.AdductLibrary` reads them)."""
    from .chem.adducts import ADDUCTS
    from .chem.formula import Formula

    for i, name in enumerate(names or []):
        if not isinstance(name, str) or name in ADDUCTS:
            continue
        try:
            mass = float(Formula(name).mono_mass)
        except Exception:
            known = "、".join(sorted(ADDUCTS))
            errors.append(_err(key, f"第 {i + 1} 项 {name!r} 既不是已知的加合物，也不是化学式"
                                    f"（已知的加合物：{known}）",
                               f"value {i + 1} {name!r} is neither a known adduct nor a formula"))
            continue
        if not mass > 0.5:
            errors.append(_err(key, f"第 {i + 1} 项 {name!r} 的质量为 {mass:.4f} Da：加合物须增加质量"
                                    "（交换写成负计数，例如 MgH-2）",
                               f"value {i + 1} {name!r} adds {mass:.4f} Da: an adduct adds mass"))


def _check_events(key: str, events, errors: list) -> None:
    """Timed integration events: each {"time": minutes, "event": name, "value": ...} (or [time,
    event, value]); the event one of :data:`lcmsdeconv.chrom.events.ALL_EVENTS` (letter case and
    spaces as the integrator reads them), a value event with a number."""
    from .chrom.events import ALL_EVENTS, VALUE_EVENTS

    if not isinstance(events, list):
        return
    for i, ev in enumerate(events):
        label = f"第 {i + 1} 个事件"
        if isinstance(ev, (list, tuple)) and 2 <= len(ev) <= 3:
            ev = {"time": ev[0], "event": ev[1], "value": ev[2] if len(ev) > 2 else None}
        if not isinstance(ev, dict):
            errors.append(_err(key, f"{label}须为 {{\"time\": 分钟, \"event\": 事件名, \"value\": 值}}，"
                                    f"收到 {ev!r}", f"event {i + 1} must be {{time, event, value}}, "
                                                    f"not {ev!r}"))
            continue
        extra = sorted(set(ev) - {"time", "event", "value"})
        if extra:
            errors.append(_err(key, f"{label}有未知的键 {'、'.join(map(str, extra))}（只能有 time、"
                                    "event、value）", f"event {i + 1} has unknown keys {extra}"))
        t = ev.get("time")
        try:
            t_ok = (not isinstance(t, bool) and t is not None and math.isfinite(float(t)))
        except (TypeError, ValueError):
            t_ok = False
        if not t_ok:
            errors.append(_err(key, f"{label}的 time 须为以分钟计的时间，收到 {t!r}",
                               f"event {i + 1}: time must be a time in minutes, not {t!r}"))
        name = ev.get("event")
        norm = name.strip().lower().replace(" ", "_") if isinstance(name, str) else None
        if norm not in ALL_EVENTS:
            errors.append(_err(key, f"{label}的 event {name!r} 不是已知的积分事件（可用："
                                    f"{'、'.join(ALL_EVENTS)}）",
                               f"event {i + 1}: {name!r} is no known integration event"))
        elif norm in VALUE_EVENTS:
            v = ev.get("value")
            try:
                v_ok = not isinstance(v, bool) and v is not None and math.isfinite(float(v))
            except (TypeError, ValueError):
                v_ok = False
            if not v_ok:
                errors.append(_err(key, f"{label}（{norm}）的 value 须为数值，收到 {v!r}",
                                   f"event {i + 1} ({norm}): value must be a number, not {v!r}"))


def _check_levels(key: str, levels, errors: list) -> None:
    """Calibration levels: [[amount, area], ...], numbers."""
    if not isinstance(levels, list):
        return
    for i, lv in enumerate(levels):
        ok = isinstance(lv, (list, tuple)) and len(lv) == 2
        if ok:
            try:
                ok = all(not isinstance(x, bool) and math.isfinite(float(x)) for x in lv)
            except (TypeError, ValueError):
                ok = False
        if not ok:
            errors.append(_err(key, f"第 {i + 1} 级须为 [量, 面积] 两个数，收到 {lv!r}",
                               f"level {i + 1} must be [amount, area], not {lv!r}"))


def check_content(key: str, value, errors: list) -> None:
    """What :func:`check_value` cannot see from a row alone: a range's two ends in order, adduct
    names the adduct table knows, the form of timed events and calibration levels. Errors are
    appended to ``errors``."""
    leaf = key.rsplit(".", 1)[-1]
    if key in RANGE_KEYS:
        _check_range(key, value, RANGE_KEYS[key], errors)
    elif key in ("deconvolution.adducts.include", "deconvolution.adducts.exclude"):
        _check_adducts(key, value, errors)
    elif key.startswith("integration.") and leaf == "timed_events":
        _check_events(key, value, errors)
    elif key == "quant.calibration.levels":
        _check_levels(key, value, errors)
    elif key == TIC_EXCLUDE_KEY:
        _check_tic_exclude(key, value, errors)
    elif key == ADDITIVES_KEY:
        from .chem.additives import AdditiveError, additives_setting

        try:
            additives_setting(value)
        except AdditiveError as exc:
            errors.append(_err(key, exc.message_zh, str(exc)))
    elif key in ("polymer.units", "polymer.end_groups"):
        _check_polymer_words(key, value, errors)


def _check_polymer_words(key: str, value, errors: list) -> None:
    """``polymer.units`` (at most two, each a unit id or a formula) and ``polymer.end_groups``
    (each a formula or a mass)."""
    from .chem import polymer_library as PL

    words = M.split_words(value)
    if key == "polymer.units" and len(words) > 2:
        errors.append(_err(key, f"最多两个单元，收到 {len(words)} 个",
                           f"one unit or two, not {len(words)}"))
    for w in words:
        try:
            if key == "polymer.units":
                ok = PL.unit_formula(w).mono_mass > 1.0
            else:
                PL.end_group(w)
                ok = True
        except (ValueError, KeyError):
            ok = False
        if not ok:
            what = "单元代号或分子式" if key == "polymer.units" else "分子式或质量"
            errors.append(_err(key, f"{w!r} 不是{what}", f"{w!r} is not a unit or formula"
                               if key == "polymer.units" else f"{w!r} is not a formula or mass"))


def _follow_kind(base: dict, overrides: dict) -> None:
    """Where the analyser type changes and the overrides leave its dependants alone, let them
    follow it as a method file that does not write them would: the resolution exponent is
    cleared (read from the type), and a reference m/z that is the old type's usual one becomes
    the new type's (:class:`~lcmsdeconv.chem.instrument.InstrumentModel`)."""
    inst = base.get("instrument")
    if not isinstance(inst, dict):
        return
    old, new = inst.pop("_kind_before", None), inst.get("kind")
    if "instrument.kind" not in overrides or old == new:
        return
    if "instrument.mz_exponent" not in overrides:
        inst["mz_exponent"] = None
    if "instrument.mz_ref" not in overrides and inst.get("mz_ref") in (
            KIND_MZ_REF.get(old), None):
        inst["mz_ref"] = KIND_MZ_REF.get(new, 1000.0)


def apply_overrides(method_dict, overrides: dict | None, strict: bool = True) -> dict:
    """``method_dict`` (a method file's content, :meth:`Method.to_dict`; a Method, YAML text or a
    bundled name is read first) with ``overrides`` ({"dotted.path": value}) written in, each
    checked against its settings row (:func:`check_value`), and the whole read back as a method
    file is (:meth:`Method.from_dict`). ``cli.*`` keys are skipped (:func:`cli_options` reads
    them). A key that names no setting is refused where ``strict``, else ignored. Returns the
    new content (``method_dict`` is not changed). Raises :class:`SettingsError`."""
    if isinstance(method_dict, dict):
        base = copy.deepcopy(method_dict)
        method = None
    else:
        method = _as_method(method_dict)
        base = method.to_dict()
    if not overrides:
        return base
    by_key = {r["key"]: r for r in rows(method if method is not None else base)}
    errors: list[dict[str, str]] = []
    if isinstance(base.get("instrument"), dict):
        base["instrument"]["_kind_before"] = base["instrument"].get("kind")
    for key, value in overrides.items():
        key = str(key)
        if key.startswith("cli."):
            if key not in CLI_KEYS and strict:
                errors.append(_err(key, "没有这个运行开关", "no such run switch"))
            elif key in CLI_KEYS:
                check_value(by_key[key], value, errors)
            continue
        row = by_key.get(key)
        if row is None:
            if strict:
                errors.append(_err(key, "方法中没有这个设置项", "no such setting in the method"))
            continue
        n0 = len(errors)
        v = check_value(row, value, errors)
        if len(errors) == n0:
            check_content(key, v, errors)
        node = base
        parts = key.split(".")
        for part in parts[:-1]:
            node = node.setdefault(part, {})
        if key in OMIT_EMPTY_KEYS and not v:
            node.pop(parts[-1], None)  # left out while empty, as Method.to_dict writes it
        elif (len(parts) == 3 and parts[0] == "integration"
              and parts[2] in OMIT_DEFAULT_INTEGRATION
              and v == OMIT_DEFAULT_INTEGRATION[parts[2]]):
            node.pop(parts[-1], None)  # left out while at its default, as Method.to_dict
        elif key in OMIT_DEFAULT_KEYS and v == OMIT_DEFAULT_KEYS[key]:
            node.pop(parts[-1], None)  # likewise
        else:
            node[parts[-1]] = v
    _follow_kind(base, {str(k): v for k, v in overrides.items()})
    if errors:
        raise SettingsError(errors)
    try:
        M.Method.from_dict(copy.deepcopy(base))
    except Exception as exc:  # a refusal of the method loader
        text = str(exc)
        key = (re.match(r"([a-z_]+(?:\.[a-z_]+)+)", text) or [None])[0] or "method"
        raise SettingsError([{"key": key, "message_zh": _loader_error_zh(text),
                              "message_en": text}]) from exc
    return base


def method_with_overrides(method, overrides: dict | None):
    """A :class:`Method` with the settings ``overrides`` (:func:`apply_overrides`); what the method
    file said of itself (the version that wrote it, its notes on reading it) stays."""
    m = _as_method(method)
    new = M.Method.from_dict(apply_overrides(m, overrides))
    new.written_by = m.written_by
    new.load_warnings = list(getattr(m, "load_warnings", None) or ())
    return new


def cli_options(overrides: dict | None) -> dict[str, Any]:
    """The run switches among ``overrides`` (``cli.*``), checked as :func:`apply_overrides` checks
    them: ``merge_adduct_forms``, ``split_isobaric_forms`` (bool or None) and ``assume_polarity``
    (None: the method's), which are :func:`lcmsdeconv.process.process_run`'s keyword arguments of
    those names, and ``rt_window`` ([start, end] minutes, None for an open end; None: the
    method's), which is not: as the command line's ``--rt-window`` does, write it into the
    method (``method.regions.rt_window = rt_window``) before processing. :func:`run_arguments`
    gives the first three alone."""
    by_key = {r["key"]: r for r in CLI_ROWS}
    errors: list[dict[str, str]] = []
    out: dict[str, Any] = {"merge_adduct_forms": None, "split_isobaric_forms": None,
                           "rt_window": None, "assume_polarity": None}
    for key, value in (overrides or {}).items():
        if key in by_key:
            out[key[len("cli."):]] = check_value(by_key[key], value, errors)
    if out["rt_window"] is not None and not errors:
        try:
            out["rt_window"] = M.rt_window_setting(out["rt_window"])
        except ValueError as exc:
            errors.append(_err("cli.rt_window", "起点须早于终点", str(exc)))
    if errors:
        raise SettingsError(errors)
    return out


def run_arguments(options: dict[str, Any]) -> dict[str, Any]:
    """The keyword arguments of :func:`lcmsdeconv.process.process_run` among :func:`cli_options`'
    result (``rt_window`` is not one: it goes into ``method.regions.rt_window``)."""
    return {k: options.get(k) for k in ("merge_adduct_forms", "split_isobaric_forms",
                                        "assume_polarity")}


def doc_anchors() -> list[str]:
    """Every anchor the rows point to in the settings page."""
    anchors = {GROUP_ANCHOR[g] for g in GROUP_ANCHOR}
    anchors |= {s["doc"] for s in SPEC.values() if s.get("doc")}
    anchors |= {r["doc"] for r in CLI_ROWS}
    return sorted(anchors)
