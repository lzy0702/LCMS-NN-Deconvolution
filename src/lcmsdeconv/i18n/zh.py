"""Chinese texts: judgements (:mod:`lcmsdeconv.judgements`), table columns, run warnings and the
bundled methods' titles.

* :func:`render` gives a judgement's Chinese sentence from its code and parameters;
* :data:`COLUMN_ZH` / :func:`column_zh` name the columns of the species and peak tables;
* :func:`warning_zh` translates the run warnings the processing writes (by pattern; a warning no
  pattern knows is returned in English, unchanged);
* :func:`title_zh` names a bundled method.

Terms follow the project's Chinese notes: 物种 (species), 电荷态 (charge state), 加合物形式
(adduct form), 基础形式 (base form), 同位素峰 (isotope peak), 包络 (envelope), 峰梳 (isotope comb),
参照态 (reference state). Software names, setting keys and English originals are kept as written.
"""

from __future__ import annotations

import math
import re
from typing import Any

#: judgement levels
LEVEL_ZH = {"problem": "问题", "warn": "需核查", "info": "说明"}
#: review verdicts
VERDICT_ZH = {"confirmed": "确认", "rejected": "否决", "uncertain": "存疑", None: "未审阅",
              "": "未审阅"}
#: a charge state's status in the isotope-peak test (and "fitted": listed by the fit only)
STATUS_ZH = {"reference": "参照态", "confirmed": "已确认", "not confirmed": "未确认",
             "untested": "未检验", "fitted": "仅拟合", "tested": "已检验"}
#: how the charge states were compared
CHECK_METHOD_ZH = {"isotope peaks": "同位素峰比对", "envelopes": "包络比对", "": "电荷态检验"}

#: the charge-state test's reasons (lcmsdeconv.features.charge_check)
CHARGE_REASON_ZH = {
    "one charge state": "只有一个电荷态",
    "no scans of its polarity": "没有该极性的扫描",
    "centroided scans": "扫描为质心数据（无峰形，无法比对）",
    "no reference state with three isotope peaks on one comb":
        "没有哪个电荷态在同一峰梳上有三个同位素峰，无法作为参照态",
    "outside the scan range": "超出扫描的 m/z 范围",
    "isotope peaks not resolved": "同位素峰未分开",
    "no signal at the m/z its isotope peaks predict": "按同位素峰预测的 m/z 处没有信号",
    "signal at fewer than 60 % of the strong isotope peaks": "强同位素峰中不到 60 % 处有信号",
    "peak heights unlike the reference state's": "峰高分布与参照态不同",
    "its trace does not peak with the species": "其色谱曲线不与该物种同时出峰",
    "its trace does not follow the reference state's": "其色谱曲线与参照态的不一致",
    "no signal in its window": "其窗口内没有信号",
    "signal too weak to compare envelopes": "信号太弱，无法比对包络",
    "the strongest state is too weak to compare envelopes": "最强的电荷态也太弱，无法比对包络",
    "envelope unlike the reference state's": "包络形状与参照态不同",
    "envelope not where the reference state's is": "包络位置与参照态不一致",
    "envelope narrower or wider than the reference state's": "包络比参照态窄或宽",
}

#: why no monoisotopic mass was read (lcmsdeconv.deconv.mono.reason_text), by code
MONO_REASON_ZH = {
    "unresolved": "其各电荷态的同位素峰未分开",
    "no_signal": "其分开的电荷态上没有属于它自己的信号",
    "share": "单同位素峰低于最高同位素峰的 1 %",
    "weak": "单同位素峰相对噪声太弱",
    "one_state": "只有一个分开的电荷态，且单同位素峰不是最高或第二高的同位素峰",
    "ambiguous": "同位素分布向上或向下错一个同位素也几乎同样吻合",
    "overlap": "更强物种的同位素峰与其单同位素峰重合",
    "disagree": "各电荷态把单同位素峰定在不同的同位素上",
    "absent": "被当作单同位素峰的同位素信号过少或过多",
    "ratio": "前两个同位素峰之比不符合该类别的分布（可能是相差 1 Da 的两个物种）",
    "below": "被当作单同位素峰的同位素下方还有信号",
    "pieces_disagree": "其各部分把单同位素峰定在不同的同位素上",
    "offset": "同位素分布与该类别预期的单同位素位置相差两个或更多同位素，或低一个而该类别分子"
              "不可能有这么重的同位素（可能是相差 1 Da 的两个物种）",
    "below2": "被当作单同位素峰的同位素下方两到三个位置有信号（该类别不描述的卤素或金属同位素图样）",
    "incoherent": "其信号不在该电荷的同位素峰梳上：电荷可能读错，或方法设定的分辨率偏高",
    "resolution": "其同位素峰宽是仪器模型所述的 1.4 倍以上（峰下有其他物种，或方法设定的分辨率偏高）",
    "inconsistent": "单同位素质量与平均质量不一致",
    "form_coincides": "共洗脱的更强物种的某个加合物形式落在其单同位素峰上",
    "isotope_family": "其同位素分布被一个相差 1-2 Da 的共洗脱物种分走（如含氯、溴、硫或金属）：无法判断哪个峰是单同位素峰",
    "isotopologue": "加和谱在被当作单同位素峰的位置下方一到两个同位素处还有峰（可能是另一分子的重同位素体，如 Cl-37 或 Br-81 形式）",
    "not_read": "未对其做单同位素读数",
    "split": "按洗脱曲线从加合物形式中分出：未对其做单同位素读数",
}

#: compound classes
CLASS_ZH = {"auto": "自动", "dna": "DNA", "rna": "RNA", "ps_dna": "硫代 DNA", "ps_rna": "硫代 RNA",
            "peptide": "多肽/蛋白", "glycan": "聚糖", "peg": "PEG", "ppg": "PPG", "plga": "PLGA",
            "generic": "通用", "small_molecule": "小分子"}

#: modifications and impurity types by name (lcmsdeconv.chem.modifications); others are kept
MOD_ZH = {
    "oxidation": "氧化", "dioxidation": "双氧化", "deamidation": "脱酰胺",
    "pyro-Glu (Gln)": "焦谷氨酸化（Gln）", "pyro-Glu (Glu)": "焦谷氨酸化（Glu）",
    "water loss": "失水", "ammonia loss": "失氨", "C-terminal Lys loss": "C 端 Lys 缺失",
    "N-terminal Met loss": "N 端 Met 缺失", "acetylation": "乙酰化", "formylation": "甲酰化",
    "carbamylation": "氨甲酰化", "glycation (+Hex)": "糖基化（+Hex）", "+HexNAc": "+HexNAc",
    "+Fuc": "+Fuc（岩藻糖）", "+NeuAc": "+NeuAc（唾液酸）", "-Hex": "-Hex（少一个己糖）",
    "-Fuc (afucosylation)": "-Fuc（去岩藻糖）", "phosphorylation": "磷酸化", "sulfation": "硫酸化",
    "disulfide reduction": "二硫键还原", "disulfide formation": "二硫键形成",
    "succinimide": "琥珀酰亚胺", "PS -> PO (desulfurization)": "PS -> PO（脱硫）",
    "depurination (dA loss, abasic)": "脱嘌呤（失去 dA，无碱基位点）",
    "depurination (dG loss, abasic)": "脱嘌呤（失去 dG，无碱基位点）",
    "+cyanoethyl": "+氰乙基", "+isobutyryl": "+异丁酰基（保护基残留）",
    "+benzoyl": "+苯甲酰基（保护基残留）", "+DMT": "+DMT（保护基残留）", "5'-phosphate": "5'-磷酸",
    "deamination (C -> U, A -> I)": "脱氨（C -> U，A -> I）", "+PEG unit": "多一个 PEG 单元",
    "-PEG unit": "少一个 PEG 单元", "dimer": "二聚体",
}

#: UV peaks not counted in a UV purity reading (lcmsdeconv.quant.purity.REASONS)
UV_REASON_ZH = {
    "solvent peak (method event)": "溶剂峰（方法中的积分事件）",
    "outside the sample's elution (void, wash or system peak)":
        "在样品洗脱范围之外（死体积、冲洗或系统峰）",
    "broad hump (column wash or gradient), not a peak": "宽鼓包（柱冲洗或梯度），不是峰",
    "no ions over its span: a UV-only feature (detector step, baseline disturbance)":
        "其时间范围内没有离子：只在 UV 上出现（检测器台阶、基线扰动）",
    "its species signal is below the floor (quant.uv_ms_min_response)":
        "其物种信号低于下限（quant.uv_ms_min_response）",
}
#: the UV purity's readings
READING_ZH = {"all": "全部峰", "sample": "样品峰", "ms": "有物种信号的峰"}
#: where the UV-to-MS delay came from
DELAY_FROM_ZH = {"method": "方法设定（saturation.uv_delay_min）",
                 "volume": "由体积与流速计算（acquisition.uv_ms_delay_ul）",
                 "estimate": "由本次运行估计", "none": "未知，按 0 计"}
#: what set a run's choice
SET_BY_ZH = {"method": "方法", "option": "运行选项", "default": "默认", "review": "审阅", None: "方法"}
#: the MS purity's bases
BASIS_ZH = {"base form": "基础形式", "all forms": "全部形式", "merged": "全部形式"}

#: a short label per judgement code (chips, filters, the documentation's index)
CODE_LABEL_ZH = {
    "MAIN_COMPONENT": "主成分",
    "DELTA_NAMED": "已知质量差",
    "DELTA_UNKNOWN": "未知质量差",
    "DIMER_OF_MAIN": "主成分二聚体",
    "ADDUCT_FORM_OF": "加合物形式",
    "CHARGES_CONFIRMED": "电荷态已检验",
    "CHARGE_UNCONFIRMED": "有未确认电荷态",
    "CHARGE_UNTESTED": "有未检验电荷态",
    "CHARGE_CHECK_NOT_MADE": "未做电荷态检验",
    "ATYPICAL_ENVELOPE": "非典型包络",
    "NO_SECOND_CHARGE_STATE": "无第二电荷态",
    "ONE_STATE_ISOTOPE_CHARGE": "单电荷态（同位素定电荷）",
    "MASS_SPREAD": "电荷态质量偏差",
    "FORMS_FOLDED": "并入的加合物形式",
    "FORMS_READ_OFF": "错一个同位素的加合物形式",
    "FORMS_LISTED": "单列的加合物形式",
    "FORMS_KEPT_OUT": "未计入合并量的形式",
    "FORMS_NOT_MERGED": "加合物形式未合并",
    "FORM_READ_OFF": "形式错一个同位素",
    "FORM_AMBIGUOUS": "形式或杂质（不确定）",
    "FORM_TOO_STRONG": "过强，不作加合物形式",
    "SHARED_ADDUCTS_OUT": "共享加合物列已剔除",
    "ADDUCT_BOUND": "加合物列超限",
    "ADDUCT_BOUND_RECEIVED": "来自超限加合物列",
    "ADDUCT_NEAR_MODIFICATION": "加合物与修饰质量相近",
    "UNATTRIBUTED_ADDUCT": "未归属的加合物信号",
    "INSOURCE_CANDIDATE": "可能是源内碎片",
    "INSOURCE_FRAGMENTS": "有源内碎片候选",
    "ISOBARIC_SPLIT": "从同量加合物形式中分出",
    "FORM_SPLIT": "加合物形式已分出物种",
    "FORM_EXPLAINED": "形式含其他物种离子",
    "FORM_OF_UNLISTED": "形式列含未报告物种",
    "ISOBARIC_CANDIDATE": "可能的同量物种",
    "FORM_TRIMMED": "形式读数部分剔除",
    "MASS_TRACE_ONLY": "仅由质量迹线发现",
    "LATER_ELUTION": "后段再次洗脱",
    "OTHER_POLARITY": "另一极性也可见",
    "MONO_NOT_READ": "未读出单同位素质量",
    "MONO_PIECES": "单同位素读数不一致",
    "CLASS_AUTO": "自动选择化合物类别",
    "POSSIBLE_HARMONIC": "可能是谐波读数",
    "SATURATION": "饱和",
    "UV_PEAK_NOT_COUNTED": "UV 峰未计入纯度",
    "REGION_EDGE": "位于区域边缘",
    "WINDOW_EDGE": "位于分析时间窗边缘",
    "LOW_ABUNDANCE": "含量很低",
    "BELOW_FLOOR": "低于杂质表下限",
    "RUN_NO_SPECIES": "未发现物种",
    "RUN_CHARGE_CHECK": "电荷态检验汇总",
    "RUN_NO_SECOND": "无第二电荷态汇总",
    "RUN_FORMS_LISTED": "加合物形式单列",
    "RUN_FORMS_MERGED": "加合物形式已合并",
    "RUN_IDENTIFY_ONLY": "仅识别用的加合物态",
    "RUN_MASS_TRACE_ONLY": "仅由质量迹线发现的物种",
    "RUN_SATURATION": "饱和汇总",
    "RUN_UNATTRIBUTED": "未归属加合物信号汇总",
    "RUN_INSOURCE": "源内碎片候选汇总",
    "RUN_COVERAGE": "谱图解释率",
    "RUN_UNREPORTED_SIGNALS": "未解释信号：无对应物种的质量",
    "RUN_MS2": "二级谱与组分的关联",
    "RUN_SMALL_MOLECULE": "小分子的分子式候选与标记",
    "RUN_POLYMER": "聚合物系列与分子量分布",
    "RUN_POLYMER_SCAN": "发现常见聚合物的寡聚物系列",
    "RUN_POLYMER_END_UNKNOWN": "端基未知的聚合物系列",
    "POLYMER_MEMBER": "聚合物寡聚物",
    "SM_FORMULA": "分子式候选",
    "SM_NO_FORMULA": "没有分子式候选",
    "SM_ELEMENT_NOT_SEARCHED": "同位素分布提示的元素未被搜索",
    "SM_CLUSTER_MEMBER": "属于另一组分的同位素簇",
    "SM_DIMER": "非共价二聚体",
    "SM_ADDUCT_ION": "加合离子被当作分子",
    "ISOTOPE_PLUS1": "同位素分布中有重约 1 Da 的共洗脱成分",
    "RUN_DECOY_FDR": "诱饵估计的假发现率（实验性）",
    "RUN_LOCK_MASS": "锁定质量校正",
    "RUN_UV_DELAY": "UV 与 MS 的时间差",
    "RUN_UV_SCOPE": "UV 纯度计入范围",
    "RUN_PURITY": "纯度",
    "RUN_POTENCY": "含量",
    "RUN_ISOBARIC_SPLIT": "同量物种拆分",
    "RUN_FORM_TRIM": "加合物列修剪",
    "RUN_WINDOW": "分析时间窗",
    "RUN_UV_BLANK": "UV 空白扣除",
    "RUN_POLARITY": "未标极性的扫描",
    "PEAK_SOLVENT": "溶剂峰",
    "PEAK_SPLIT": "分割峰",
    "PEAK_SKIM_REAR": "切线撇峰（后）",
    "PEAK_SKIM_FRONT": "切线撇峰（前）",
    "PEAK_SUM_SLICE": "峰加和切片",
    "PEAK_MANUAL": "手动积分",
    "PEAK_SHOULDER": "肩峰",
    "UV_PEAK_CLASS_CHECK": "有离子但无该类别物种",
    "SATURATION_FLAT_TOP": "TIC 平顶",
    "SATURATION_ESI_DROP": "ESI 饱和",
    "flag": "软件标记（未翻译）",
}

#: the prefix of a flag text no rule knows
FLAG_PREFIX_ZH = "软件标记（未翻译）："


# ------------------------------------------------------------------ small helpers
def _f(x, nd: int = 2, sign: bool = False) -> str:
    """A number as text (``-`` where missing)."""
    if x is None or isinstance(x, bool):
        return "-" if x is None else str(x)
    try:
        v = float(x)
    except (TypeError, ValueError):
        return str(x)
    if not math.isfinite(v):
        return "-"
    return f"{v:+.{nd}f}" if sign else f"{v:.{nd}f}"


def _g(x) -> str:
    """A number as short text (``%g``)."""
    try:
        return f"{float(x):g}"
    except (TypeError, ValueError):
        return "-" if x is None else str(x)


def _zs(zs) -> str:
    return "、".join(str(z) for z in (zs or []))


def _mass(x) -> str:
    return f"{_f(x)} Da"


#: the neutral losses :mod:`lcmsdeconv.features.insource` names, in Chinese
_BASE_ZH = {"A": "腺嘌呤", "G": "鸟嘌呤", "C": "胞嘧啶", "U": "尿嘧啶", "T": "胸腺嘧啶"}
LOSS_ZH = {"H2O": "水", "NH3": "氨", "H2O+NH3": "水和氨", "CO2": "CO2", "HPO3": "HPO3（偏磷酸）",
           "H3PO4": "磷酸", "Hex": "己糖", "HexNAc": "HexNAc", "dHex": "脱氧己糖",
           "NeuAc": "唾液酸（NeuAc）"}
LOSS_ZH.update({b: f"碱基 {b}（{n}）" for b, n in _BASE_ZH.items()})
LOSS_ZH.update({f"{b}+H2O": f"碱基 {b}（{n}）和水" for b, n in _BASE_ZH.items()})


def loss_zh(name) -> str:
    return LOSS_ZH.get(str(name), str(name))


def _join(items, sep: str = "；") -> str:
    return sep.join(str(i) for i in items if i not in (None, ""))


def charge_reason_zh(text: str) -> str:
    """A charge-state test reason in Chinese (the English kept where none is known)."""
    text = str(text or "")
    if text in CHARGE_REASON_ZH:
        return CHARGE_REASON_ZH[text]
    if text.startswith("not tested: "):
        return "未检验：" + charge_reason_zh(text[len("not tested: "):])
    return text


def mono_reason_zh(text_or_code: str) -> str:
    """Why no monoisotopic mass was read, in Chinese, from its code or its English text."""
    t = str(text_or_code or "")
    if t in MONO_REASON_ZH:
        return MONO_REASON_ZH[t]
    try:
        from ..judgements import mono_reason_code

        code = mono_reason_code(t)
    except Exception:  # the judgements module reads the processing's texts
        code = ""
    return MONO_REASON_ZH.get(code, t)


def mod_zh(name: str) -> str:
    """A modification or impurity type's name in Chinese where known (n-1, n+1 kept as written)."""
    name = str(name or "")
    if name in MOD_ZH:
        return MOD_ZH[name]
    m = re.fullmatch(r"n([-+])1 \((.+)\)", name)
    if m:
        what = m[2].replace(", PS", "，硫代")
        return f"n{m[1]}1（{'缺' if m[1] == '-' else '多'}一个 {what}）"
    return name


def class_zh(name: str) -> str:
    return CLASS_ZH.get(str(name or ""), str(name or ""))


def uv_reason_zh(text: str) -> str:
    return UV_REASON_ZH.get(str(text or ""), str(text or ""))


#: why an isobaric excess stays a candidate (lcmsdeconv.features.isobaric), by pattern
_CANDIDATE_REASONS = [
    (r"its ions stand above the form on (\d+) charge states?",
     lambda m: f"其离子只在 {m[1]} 个电荷态上高于该形式"),
    (r"its ions stand above the form on (\d+) of the (\d+) charge states the form itself stands "
     r"out on", lambda m: f"在该形式本身突出的 {m[2]} 个电荷态中，其离子只在 {m[1]} 个上高于该形式"),
    (r"below (\S+) % of the form", lambda m: f"低于该形式的 {m[1]} %"),
    (r"below (\S+) % of the run", lambda m: f"低于运行的 {m[1]} %"),
]


def candidate_reason_zh(text: str) -> str:
    """Why an isobaric excess stays a candidate, in Chinese (the English where unknown)."""
    for pattern, fn in _CANDIDATE_REASONS:
        m = re.fullmatch(pattern, str(text or ""))
        if m:
            return fn(m)
    return str(text or "")


#: why a UV blank was or was not subtracted (lcmsdeconv.chrom.blank), by pattern
_BLANK_REASONS = [
    (r"the run has no UV trace", lambda m: "本次运行没有 UV 曲线"),
    (r"the blank holds no UV trace", lambda m: "空白中没有 UV 曲线"),
    (r"the blank could not be read \((.*)\)", lambda m: f"无法读取空白（{m[1]}）"),
    (r"the blank's or the sample's UV trace is too short to compare",
     lambda m: "空白或样品的 UV 曲线太短，无法比较"),
    (r"the blank's UV trace \((\S+) min\) was not recorded over the sample's analysed span "
     r"\((\S+) min\)", lambda m: f"空白的 UV 曲线（{m[1]} min）未覆盖样品的分析范围（{m[2]} min）"),
    (r"too few baseline segments to compare the blank with \((\d+), (\S+) min\)",
     lambda m: f"可用于比较空白的基线段太少（{m[1]} 段，共 {m[2]} min）"),
    (r"the blank's UV trace \((\S+) min\) covers too few of the sample's baseline segments at "
     r"every shift within (\S+) min",
     lambda m: f"在 {m[2]} min 以内的任何时间平移下，空白的 UV 曲线（{m[1]} min）覆盖的样品基线段都太少"),
    (r"the trace's noise could not be read on its baseline segments",
     lambda m: "无法在基线段上读出曲线噪声"),
    (r"too few baseline segments to compare the blank with once the peaks' tails are left out "
     r"\((\d+), (\S+) min\)",
     lambda m: f"去掉峰拖尾后，可用于比较空白的基线段太少（{m[1]} 段，共 {m[2]} min）"),
    (r"the blank departs from the sample's baseline by (\S+) x the trace's noise at (\S+) min "
     r"\(more than (\S+) x\)",
     lambda m: f"空白在 {m[2]} min 处偏离样品基线 {m[1]} 倍噪声（超过 {m[3]} 倍）"),
    (r"the blank coincides with the sample's baseline on (\d+) baseline segments within (\S+) x "
     r"the trace's noise(.*)",
     lambda m: f"空白在 {m[1]} 个基线段上与样品基线在 {m[2]} 倍噪声内一致{_uncovered(m[3])}"),
]


def _uncovered(text: str) -> str:
    m = re.fullmatch(r"; it does not reach (\S+) min of the analysed span, where its level at its "
                     r"end is subtracted", text or "")
    if m:
        return f"；分析范围中有 {m[1]} min 空白未覆盖，该处扣除空白端点的水平"
    return text or ""


def blank_reason_zh(text: str) -> str:
    """Why a UV blank was or was not subtracted, in Chinese (the English where unknown)."""
    for pattern, fn in _BLANK_REASONS:
        m = re.fullmatch(pattern, str(text or ""), re.S)
        if m:
            return fn(m)
    return str(text or "")


def level_zh(level: str) -> str:
    return LEVEL_ZH.get(str(level or ""), str(level or ""))


def _times(x) -> str:
    """A ratio as text: one decimal up to 10 000, else in powers of ten (5.99×10^7)."""
    try:
        v = float(x)
    except (TypeError, ValueError):
        return "-"
    if not math.isfinite(v):
        return "极大"
    if abs(v) < 1e4:
        return f"{v:.1f}"
    mant, exp = f"{v:.2e}".split("e")
    return f"{mant}×10^{int(exp)}"


#: why a form is kept out of its species' merged amount, by the kind of the recorded reason
#: (:func:`lcmsdeconv.judgements.kept_out_reason`); the second line where no reason is recorded
KEPT_OUT_KIND_ZH = {
    "ladder": "超出该物种自身加合物阶梯的预测（按其单加合物形式的比例、各加合物独立结合推算，"
              "该形式的量应低得多，信号可能另有来源）",
    "envelope": "位于更强的共洗脱物种的基础形式包络上（可能含该物种的同位素信号）",
    "ambiguous": "不确定（质量差也符合该化合物类别的一种修饰，可能是杂质而非加合物形式）",
    "contested": "有争议（超出该物种单加合物形式所预测的阶梯，或位于更强共洗脱物种的包络上）",
}


def _kept_item(i: dict) -> str:
    """One adduct form a species' merged amount leaves out, with its recorded reason."""
    a = str(i.get("adduct", ""))
    kind = i.get("kind") or ""
    if kind == "ladder" and i.get("missing"):
        return f"{a}（缺少 {i['missing']} 单加合物形式列，无从预测）"
    if kind == "ladder" and i.get("ratio") is not None:
        steps = "、".join(i.get("steps") or []) or "单加合物形式"
        return f"{a}（实测为按 {steps} 预测量的 {_times(i['ratio'])} 倍）"
    if kind == "envelope":
        return (f"{a}（物种 #{i.get('other_id', '-')}，{_mass(i.get('other_mass'))}，相距 "
                f"{_f(i.get('sigmas'), 1)} 个包络标准差）")
    if kind == "ambiguous" and i.get("modification"):
        off = "，按错一个同位素读出" if i.get("read_off") else ""
        return f"{a}（也可能是 {mod_zh(i['modification'])} 杂质{off}）"
    return a


def _forms(items, text: str = "") -> str:
    """Adduct form items ({adduct, mass, extra} or {adduct, why[, kind and its numbers]}) in
    Chinese."""
    out = []
    kept: dict[str, list[str]] = {}
    for i in items or []:
        if "mass" in i:
            extra = f"，{i['extra']}" if i.get("extra") else ""
            out.append(f"{i.get('adduct', '')}（{_mass(i.get('mass'))}{extra}）")
        else:
            why = i.get("why", "")
            kind = i.get("kind") or ("ambiguous" if why == "ambiguous" else why)
            kept.setdefault(kind, []).append(_kept_item(i))
    for kind, adducts in kept.items():
        label = KEPT_OUT_KIND_ZH.get(kind, kind)
        out.append(f"{label}：{'、'.join(adducts)}")
    if not out and text:
        return text.strip()
    return ("、".join(out) if not kept else "；".join(out)) if out else "-"


# ------------------------------------------------------------------ judgements
def render(code, params: dict | None = None) -> str:
    """A judgement's Chinese sentence: ``code`` (or a judgement dict) with its ``params``.
    Missing parameters are shown as ``-``; an unknown code shows its English text."""
    if isinstance(code, dict):
        params = code.get("params") if params is None else params
        text_en = code.get("text_en") or ""
        code = code.get("code") or "flag"
        if code not in _RENDER and text_en:
            params = dict(params or {}, text=(params or {}).get("text", text_en))
    p = dict(params or {})
    fn = _RENDER.get(str(code))
    if fn is None:
        return FLAG_PREFIX_ZH + str(p.get("text", code))
    if set(p) == {"text"} and code != "flag":
        # a flag whose detail no pattern read: its label and the English text
        return f"{CODE_LABEL_ZH.get(code, code)}（原文：{p['text']}）"
    try:
        return fn(p)
    except Exception:  # a parameter of an unexpected kind: the label and the parameters
        return f"{CODE_LABEL_ZH.get(code, code)}（{p}）"


def _delta(p) -> str:
    mono = "（单同位素质量）" if p.get("mono") else ""
    return f"与主成分相差 {_f(p.get('delta'), 3, sign=True)} Da{mono}"


def _charge_unconfirmed(p) -> str:
    rows = []
    for s in p.get("states") or []:
        why = charge_reason_zh(s.get("reason"))
        if s.get("status") == "untested":
            why = "未检验" + (f"：{why}" if why else "")
        why = why or "未通过检验"
        rows.append(f"z = {s.get('z')}：{why}（占拟合量 {_f(s.get('share_pct'), 1)} %）")
    head = (f"有 {len(p.get('charges') or [])} 个电荷态未确认为该物种自身（z = "
            f"{_zs(p.get('charges'))}），共占其拟合量的 {_f(p.get('share_pct'), 1)} %")
    return (head + ("：" + "；".join(rows) if rows else "") + "。这些电荷态在表中单独列出；"
            "检验只决定列表与标记，不改变含量、质量或物种。")


def _atypical(p) -> str:
    d = p.get("detail") or ""
    tail = "请在质谱图中查看参照态的包络，并核对电荷态是否读对、是否有其他物种重叠。"
    if d == "tops":
        return f"非典型包络：参照态的包络有 {p.get('tops', 2)} 个峰顶。{tail}"
    if d == "off_comb":
        return f"非典型包络：参照态包络中有不在其同位素峰梳上的峰。{tail}"
    if d == "theory_heights":
        return f"非典型包络：参照态的同位素峰高与该类别的理论分布不符。{tail}"
    if d == "theory_envelope":
        return f"非典型包络：参照态的包络形状与理论包络不符。{tail}"
    return f"非典型包络：参照态的包络与典型情形不同。{tail}"


def _no_second(p) -> str:
    n = p.get("confirmed")
    head = ("未确认第二个电荷态" + (f"（被确认为其自身的电荷态只有 {n} 个）" if n is not None else ""))
    floor = p.get("min_mass")
    tail = (f"质量低于 {_g(floor)} Da 的物种和小分子类别不作此标记。"
            if isinstance(floor, (int, float)) and floor > 0 else "小分子类别不作此标记。")
    return (f"{head}：多电荷的分析物通常不会只以一个电荷态出现，该物种是否计入结果宜由审阅决定；"
            f"软件不删除物种、不改变含量。{tail}")


def _isobaric_split(p) -> str:
    out = (f"与 {_mass(p.get('parent_mass'))} 物种的 {p.get('adduct', '')} 加合物形式质量相同"
           f"（同量），按洗脱曲线从该形式中分出为独立物种：z = {_f(p.get('z'), 1)}，"
           f"峰顶 {_f(p.get('apex'))} min（母体 {_f(p.get('parent_apex'))} min），占该形式的 "
           f"{_f(p.get('share_pct'), 0)} %，是母体份额所预测的 {_f(p.get('ratio'), 1)} 倍；"
           f"模板质量 {_mass(p.get('template_mass'))}。")
    if p.get("decoder"):
        out += f"解码器依据：{p['decoder']}。"
    return out + "请在提取离子色谱图中核对其与母体的洗脱是否不同。"


def _candidate(p) -> str:
    reasons = "；".join(candidate_reason_zh(r) for r in p.get("reasons") or [])
    return (f"可能有一个与其 {p.get('adduct', '')} 加合物形式同量的物种：{_mass(p.get('mass'))}，"
            f"{_f(p.get('rt'))} min（候选：占运行 {_f(p.get('percent_run'))} %，占该形式 "
            f"{_f(p.get('percent_form'), 0)} %，z = {_f(p.get('z'), 1)}）"
            + (f"，未拆分的原因：{reasons}" if reasons else "")
            + "。仍计入该加合物形式；请在提取离子色谱图中核对。")


def _saturation(p) -> str:
    notes = "；".join(_saturation_note(n) for n in p.get("notes") or [])
    return (f"位于饱和的 TIC 峰 #{p.get('peak_id')}（{_f(p.get('start'))}-{_f(p.get('end'))} min）"
            f"内：{notes or '-'}。该峰的 MS 面积偏低，宜以 UV 定量，或稀释后重新进样。")


def _saturation_note(text: str) -> str:
    m = re.fullmatch(r"flat-topped TIC over (\d+(?:\.\d+)?) % of the peak", str(text))
    if m:
        return f"TIC 在峰的 {m[1]} % 范围内呈平顶"
    m = re.fullmatch(r"MS response (\d+(?:\.\d+)?) % lower at the apex than on the flanks "
                     r"relative to UV \(ESI saturation\)", str(text))
    if m:
        return f"相对 UV，MS 响应在峰顶比两翼低 {m[1]} %（ESI 饱和）"
    return str(text)


def _run_charge_check(p) -> str:
    parts = [f"电荷态检验：检验了 {p.get('tested', '-')} 个物种"
             + (f"（其中 {p['tested_by_envelopes']} 个用包络比对）"
                if p.get("tested_by_envelopes") else ""),
             f"已确认电荷态 {p.get('states_confirmed', '-')} 个",
             f"未确认 {p.get('states_not_confirmed', '-')} 个",
             f"未检验 {p.get('states_untested', '-')} 个"]
    if p.get("untested"):
        parts.append(f"{p['untested']} 个物种未做检验")
    if p.get("atypical_envelopes"):
        parts.append(f"非典型包络 {p['atypical_envelopes']} 个")
    if p.get("states_by_targeted_search"):
        parts.append(f"定向搜索找到 {p['states_by_targeted_search']} 个电荷态")
    if p.get("tolerance_ppm") is not None:
        parts.append(f"容差 {_g(p['tolerance_ppm'])} ppm")
    return "，".join(parts) + "。"


def _uv_scope(p) -> str:
    readings = p.get("readings") or {}
    vals = "，".join(f"{READING_ZH.get(k, k)} {_f(v)} %" for k, v in readings.items())
    primary = READING_ZH.get(p.get("primary"), p.get("primary"))
    return (f"UV 面积纯度按“{primary}”计（主读数）" + (f"；三种读数：{vals}" if vals else "")
            + "。")


def _purity(p) -> str:
    out = f"纯度（{p.get('signal') or '-'}）：主峰 {_f(p.get('main_percent'))} %"
    if p.get("ms_main_percent") is not None:
        basis = BASIS_ZH.get(p.get("ms_basis"), p.get("ms_basis") or "")
        out += f"；MS 主物种 {_f(p.get('ms_main_percent'))} %（{basis}）"
    return out + "。"


def _potency(p) -> str:
    out = f"含量：{_g(p.get('amount'))} {p.get('unit') or ''}".rstrip()
    if p.get("percent_of_nominal") is not None:
        out += f"（标示量的 {_f(p.get('percent_of_nominal'), 1)} %）"
    return out + "。"


def _later(p) -> str:
    items = "、".join(f"{_mass(i.get('mass'))}（{_f(i.get('rt'))} min，{_f(i.get('percent'), 1)} %）"
                      for i in p.get("items") or [])
    return ("同一分子在运行后段再次出现（其谱带后的拖尾或柱冲洗时再洗脱），未单独报告："
            + (items or str(p.get("text", "-"))) + "。")


def _edge(p) -> str:
    edge = "起点" if p.get("edge") == "start" else "终点"
    return (f"峰顶位于其色谱区域（{_f(p.get('start'))}-{_f(p.get('end'))} min）的{edge}："
            "该物种可能跨两个区域，或区域截断了它的峰，请在色谱图中核对其积分范围。")


def _window_edge(p) -> str:
    edge = "起点" if p.get("edge") == "start" else "终点"
    return (f"峰顶靠近分析时间窗的{edge}（{_f(p.get('bound'))} min）：时间窗可能截断了它的峰，"
            "其含量可能偏低。")


def _run_window(p) -> str:
    start = "运行开始" if p.get("start") is None else f"{_g(p.get('start'))} min"
    end = "运行结束" if p.get("end") is None else f"{_g(p.get('end'))} min"
    return f"分析时间窗：从 {start} 到 {end}；窗外的扫描与色谱不参与分析和纯度计算。"


def _coverage(p) -> str:
    text = (f"已报告的物种解释了 {_f(p.get('explained_pct'), 1)} % 的离子流"
            f"（{p.get('n_regions', '-')} 个区域，按信号加权）")
    if p.get("dropped_pct"):
        text += f"，其中约 {_f(p.get('dropped_pct'), 1)} % 由拟合后剔除的读数解释（谐波、多聚体等）"
    text += (f"。解释最少的区域在 {_f(p.get('worst_rt'))} min，未解释 "
             f"{_f(p.get('worst_unexplained_pct'), 1)} %")
    if p.get("n_signals"):
        text += f"；共列出 {p.get('n_signals')} 条未解释信号"
    text += "。"
    if isinstance(p.get("explained_pct"), (int, float)) and isinstance(
            p.get("threshold"), (int, float)) and p["explained_pct"] < p["threshold"]:
        text += f"解释率低于 {_f(p.get('threshold'), 0)} %：查看未解释信号清单，可能有漏检的物种。"
    return text


def _unreported_signals(p) -> str:
    rows = []
    for i in p.get("items") or []:
        near = (f"，与 #{i.get('nearest_id')} 相差 {_f(i.get('delta'), 2, sign=True)} Da"
                if i.get("nearest_id") is not None else "")
        zs = i.get("charges") or ([i.get("z")] if i.get("z") is not None else [])
        rows.append(f"{_f(i.get('rt'))} min 处约 {_mass(i.get('mass'))}（m/z "
                    f"{_f(i.get('mz'), 3)}，z = {_zs(zs) or '-'}{near}），占该区域信号 "
                    f"{_f(i.get('pct'), 1)} %")
    return (f"有 {p.get('n', '-')} 条未解释信号的质量与所在区域已报告的物种都不同，可能是漏检的物种"
            + ("：" + "；".join(rows) if rows else "") + "。只做提示，不改变任何含量。")


def _ms2(p) -> str:
    text = (f"文件中有 {p.get('n_scans', '-')} 张二级及以上谱图，其中 {p.get('n_linked', '-')} 张"
            f"按隔离窗关联到 {p.get('n_species', '-')} 个组分")
    if p.get("activations"):
        text += f"（碎裂方式：{p['activations']}）"
    text += "。"
    if p.get("n_unlinked"):
        text += f"{p['n_unlinked']} 张的隔离窗内没有正在洗脱的已报告组分。"
    if p.get("n_without_precursor"):
        text += f"{p['n_without_precursor']} 张没有给出前体信息，未关联。"
    return text + "关联只说明组分离子当时落在隔离窗内；碎片尚未注释。"


def _isotope_plus1(p) -> str:
    def pct(x):
        try:
            return _f(100.0 * float(x), 0)
        except (TypeError, ValueError):
            return "-"
    text = (f"同位素分布显示约 {pct(p.get('share'))} %（±{pct(p.get('se'))} %）的信号来自重约 1 Da "
            "的共洗脱成分（脱酰胺 +0.984、C 端酸与酰胺并存、胞苷脱氨 C→U 等）。两者的同位素峰只差 "
            "0.02 Da，一级质谱无法把它分成单独的组分，其面积计入本组分；按提取离子流定量也会因同位素峰"
            "重叠而高估它。")
    if p.get("decision") != "mono":
        text += "较轻成分的单同位素峰低于分布的预期，因此不给出单同位素质量。"
    return text


def _sm_formula(p) -> str:
    text = f"分子式候选 {p.get('formula', '-')}（{_f(p.get('ppm'), 1)} ppm"
    if p.get("isotope_match") is not None:
        text += f"，同位素分布吻合度 {_f(p.get('isotope_match'), 3)}"
    text += f"；容差内共 {p.get('n_candidates', '-')} 个"
    if p.get("others"):
        text += "，其次 " + "、".join(p["others"])
    text += "）"
    if p.get("hints"):
        text += f"；同位素分布提示含 {p['hints']}"
    if p.get("mass_source") == "isotope peaks":
        text += "；单同位素质量取自同位素簇最轻的峰"
    return text + "。只是候选，结构需二级谱或对照品确认。"


def _sm_no_formula(p) -> str:
    return {"none_within": f"所搜元素在 {_f(p.get('tol_ppm'), 1)} ppm 内没有分子式（可能含未列入的元素，"
                           "或质量读偏）。",
            "low_resolution": "仪器分辨率太低，不给分子式（只给同位素提示）。",
            "too_many": "元素上限太宽，组合数过多，未搜索；请在元素数目先验中收窄。"}.get(
                p.get("reason_code"), "没有分子式候选。")


def _small_molecule(p) -> str:
    text = (f"为 {p.get('n_with_candidates', '-')} / {p.get('n_species', '-')} 个小分子同位素簇"
            "给出了分子式候选")
    if p.get("n_members"):
        text += f"；{p['n_members']} 个组分按同一同位素簇并入更强的组分"
    if p.get("n_dimers"):
        text += f"；标记 {p['n_dimers']} 个非共价二聚体"
    if p.get("n_adduct_ions"):
        text += f"；标记 {p['n_adduct_ions']} 个被当作分子的加合离子"
    text += "。"
    if p.get("suggested"):
        text += "同位素分布提示样品可能含未搜索的元素：" + "；".join(
            f"{x.get('element')}（组分 {'、'.join(str(i) for i in x.get('ids') or [])}）"
            for x in p["suggested"]) + "。"
    return text + "小分子的质谱响应随结构变化很大，含量以 UV 为准。"


def _polymer_series_text(i: dict) -> str:
    text = f"系列 {i.get('id', '-')}（{i.get('unit', '-')}，{i.get('end') or '端基未知'}）"
    if i.get("n_min") is not None:
        text += f" n {i['n_min']}–{i.get('n_max', '-')}"
    if i.get("composition"):
        text += "，平均组成 " + " : ".join(_f(c, 1) for c in i["composition"])
    text += f"，Mn {_f(i.get('mn'), 1)}"
    if i.get("mw") is not None:
        text += f"、Mw {_f(i.get('mw'), 1)}、分散度 {_f(i.get('dispersity'), 3)}"
    text += f"，占信号 {_f(i.get('share'), 1)} %"
    if i.get("form_of") is not None:
        text += f"（系列 {i['form_of']} 的其它离子形式）"
    return text


def _polymer(p) -> str:
    return (f"{p.get('polymer_zh') or '聚合物'}：找到 {p.get('n_series', '-')} 个系列。"
            + "；".join(_polymer_series_text(i) for i in p.get("items") or []) + "。"
            "分子量按质谱信号加权，电喷雾对不同链长的响应不同，适合批间比较，不等于 SEC 或光散射的结果。"
            + ("共聚物同一聚合度有许多组成，谱峰相互重叠，只解析出丰度较高的组成，分布两端常缺失："
               "Mn、Mw 只按解析出的组成计算，偏向分布中部（合成数据上 Mn 偏差 3–9%）。"
               if any(i.get("composition") for i in p.get("items") or []) else ""))


def _polymer_scan(p) -> str:
    return (f"未指定聚合物，但在物种中找到 {p.get('n_series', '-')} 个常见聚合物单元的寡聚物系列"
            "（辅料，或 PEG、PPG、硅油等污染）："
            + "；".join(f"{i.get('polymer_zh') or i.get('unit', '-')}（{i.get('end') or '-'}）"
                       f" n {i.get('n_min', '-')}–{i.get('n_max', '-')}，Mn {_f(i.get('mn'), 1)}，"
                       f"占信号 {_f(i.get('share'), 1)} %" for i in p.get("items") or [])
            + "。如为样品所含的辅料，请在聚合物设置中指定；如为污染，请检查溶剂、容器和进样系统。")


def _polymer_end_unknown(p) -> str:
    return ("以下聚合物系列的端基与所列端基都不相符，给出 n = 0 处质量对单元质量的余数："
            + "；".join(f"系列 {i.get('id', '-')}（{i.get('unit', '-')}，{i.get('n_lengths', '-')} 个聚合度）"
                       f"余数 {_f(i.get('end_mod'), 3)} Da" for i in p.get("items") or [])
            + "。可在「其它端基」中写入候选端基的分子式后重新处理。")


def _polymer_member(p) -> str:
    text = f"是聚合物系列 {p.get('series', '-')}（{p.get('unit', '-')}，{p.get('end') or '端基未知'}）的寡聚物"
    if p.get("composition"):
        text += "：" + " + ".join(f"{c} {u}" for c, u in zip(p["composition"], p.get("units") or []))
    elif p.get("n") is not None:
        text += f"，n = {p['n']}"
    if p.get("form_zh"):
        text += f"；{p['form_zh']}"
    return text + "。"


def _decoy_fdr(p) -> str:
    est = p.get("fdr_estimate")
    pct = _f(100 * est, 0) if isinstance(est, (int, float)) else "-"
    return (f"按信号诱饵估计，{p.get('n_species', '-')} 个物种中约 {pct} % 可能是其他物种离子的误读"
            f"（诱饵 {p.get('n_decoys', '-')} 个）；q 值不超过 0.05 的物种 "
            f"{p.get('n_q_below_0_05', '-')} 个。这一估计是实验性的：在合成数据上与真实比例平均相差 "
            "0.1–0.3，且看不到加合物形式和同一物种重复读数这类假物种。只做参考，不改变任何物种或含量。")


def _forms_listed_run(p) -> str:
    parts = []
    if p.get("fitted"):
        parts.append(f"{p['fitted']} 个与其物种一起拟合")
    if p.get("folded"):
        parts.append(f"{p['folded']} 个另行报告后计入其物种")
    if p.get("marked"):
        parts.append(f"{p['marked']} 个单列")
    return (f"识别出 {p.get('n', '-')} 个加合物形式，列在其母体物种旁，未合并入母体"
            + (f"（{'，'.join(parts)}）" if parts else "")
            + "。各物种的主百分比为其基础形式的份额；全部形式的百分比也一并给出。")


_RENDER: dict[str, Any] = {
    "MAIN_COMPONENT": lambda p: "主成分：其他物种的质量差都以它为基准。",
    "DELTA_NAMED": lambda p: (f"{_delta(p)}，与以下类型相符："
                              + "或".join(mod_zh(n) for n in p.get("names") or []) + "。"),
    "DELTA_UNKNOWN": lambda p: f"{_delta(p)}，不对应方法所列的任何修饰或杂质类型。",
    "DIMER_OF_MAIN": lambda p: f"{_delta(p)}：质量约为主成分的两倍，可能是主成分的二聚体。",
    "ADDUCT_FORM_OF": lambda p: (
        f"是物种 {p.get('parent_name') or ('#' + str(p.get('parent_id')))}"
        f"（{_mass(p.get('parent_mass'))}）的加合物形式：{p.get('adduct') or '-'}。"),
    "CHARGES_CONFIRMED": lambda p: (
        f"电荷态检验（{CHECK_METHOD_ZH.get(p.get('method', ''), p.get('method', ''))}）："
        f"参照态 z = {p.get('reference_charge', '-')}；"
        + (f"已确认 z = {_zs(p.get('confirmed'))}" if p.get("confirmed")
           else "除参照态外没有电荷态得到确认")
        + (f"（其中 z = {_zs(p.get('targeted'))} 由定向搜索找到）" if p.get("targeted") else "")
        + "。"),
    "CHARGE_UNCONFIRMED": _charge_unconfirmed,
    "CHARGE_UNTESTED": lambda p: ("以下电荷态未检验：" + "；".join(
        f"z = {s.get('z')}（{charge_reason_zh(s.get('reason'))}）" for s in p.get("states") or [])
        + "。"),
    "CHARGE_CHECK_NOT_MADE": lambda p: (f"未做电荷态检验：{charge_reason_zh(p.get('reason'))}。"
                                        "所列电荷态按解码器的结果计。"),
    "ATYPICAL_ENVELOPE": _atypical,
    "NO_SECOND_CHARGE_STATE": _no_second,
    "ONE_STATE_ISOTOPE_CHARGE": lambda p: "只有一个电荷态：电荷由同位素峰间距读出。",
    "MASS_SPREAD": lambda p: (f"各电荷态读出的质量相差 {_f(p.get('ppm'), 1)} ppm"
                              + ("（偏大：请核对这些电荷态是否属于同一物种）"
                                 if (p.get("ppm") or 0) >= 40 else "") + "。"),
    "FORMS_FOLDED": lambda p: ("另行报告的加合物形式已计入该物种："
                               + _forms(p.get("items"), p.get("text", "")) + "。"),
    "FORMS_READ_OFF": lambda p: ("以下加合物形式按错一个同位素的质量识别并计入该物种："
                                 + _forms(p.get("items"), p.get("text", ""))
                                 + "。请在质谱图中核对它们的同位素峰位置。"),
    "FORMS_LISTED": lambda p: ("单独列出的加合物形式，计入其“全部形式”含量："
                               + _forms(p.get("items"), p.get("text", "")) + "。"),
    "FORMS_KEPT_OUT": lambda p: ("以下加合物形式不计入其合并含量："
                                 + _forms(p.get("items"), p.get("text", "")) + "。"),
    "FORMS_NOT_MERGED": lambda p: (
        f"有 {p.get('n_forms', '-')} 个加合物形式列在其旁，未合并：基础形式 "
        f"{_f(p.get('percent_base'), 3)} %，全部形式 {_f(p.get('percent_merged'), 3)} %。"),
    "FORM_READ_OFF": lambda p: (f"该加合物形式的质量按错一个同位素读出（{p.get('offset') or '-'}）"
                                "：请核对其同位素峰位置。"),
    "FORM_AMBIGUOUS": lambda p: (
        f"不确定：可能是 {_mass(p.get('parent_mass'))} 物种的 {p.get('adduct', '')} 加合物形式"
        + ("（读错一个同位素）" if p.get("read_off") else "")
        + f"，也可能是其{mod_zh(p.get('modification', ''))}杂质。请审阅决定。"),
    "FORM_TOO_STRONG": lambda p: (
        f"位于 {_mass(p.get('parent_mass'))} 物种的 {p.get('adduct', '')} 位置，但强度为其基础形式的 "
        f"{_f(p.get('share'))} 倍"
        + (f"（计入母体 {p['columns']} 超出其阶梯的部分）" if p.get("columns") else "")
        + "：作为加合物形式过强，按独立物种报告。"),
    "SHARED_ADDUCTS_OUT": lambda p: "落在更强物种包络上的加合物列已从该物种中剔除。",
    "ADDUCT_BOUND": lambda p: "超过区域加合物比例上限的加合物列部分，按独立物种计。",
    "ADDUCT_BOUND_RECEIVED": lambda p: (
        f"来自超过区域加合物比例上限的加合物列：{_mass(p.get('mass'))} 物种的 "
        f"{p.get('adduct', '')} 列超出上限的部分按本物种计。"),
    "ADDUCT_NEAR_MODIFICATION": lambda p: (
        f"加合物 {p.get('adduct', '')} 与 {mod_zh(p.get('modification', ''))} 的质量差在 "
        f"{_g(p.get('tolerance'))} Da 以内：两者难以区分，请核对。"),
    "UNATTRIBUTED_ADDUCT": lambda p: (
        f"在其电荷态（z = {_zs(p.get('charges'))}）上有与之共洗脱的 {p.get('adduct', '')} 信号，"
        f"未归属于任何物种或加合物形式（为基础信号的 {_f(p.get('share'), 3)}）。仅供参考，"
        "不改变含量。"),
    "INSOURCE_CANDIDATE": lambda p: (
        f"与 {_mass(p.get('parent_mass'))} 的物种（#{p.get('parent', '-')}，强 "
        f"{_f(p.get('ratio'), 1)} 倍）共洗脱的较低质量，质量差 {_f(p.get('delta'))} Da"
        + (f"，相当于丢失{loss_zh(p.get('loss'))}" if p.get("loss") else "")
        + (f"，曲线相关 r = {_f(p.get('profile_r'))}" if p.get("profile_r") is not None else "")
        + "：可能是源内碎片。仅凭洗脱无法与共洗脱的杂质区分；只做标记，不改变含量。"),
    "INSOURCE_FRAGMENTS": lambda p: (
        f"有 {p.get('n', '-')} 个较低质量与之共洗脱、信号远弱于它（"
        + "、".join(f"#{i}" for i in p.get("ids") or []) + "）：可能是它的源内碎片。"),
    "ISOBARIC_SPLIT": _isobaric_split,
    "FORM_SPLIT": lambda p: ("该加合物形式中有一部分按洗脱曲线分出为独立物种："
                             + (f"{p['adduct']} -> " if p.get("adduct") else "")
                             + f"{_mass(p.get('mass'))}，{_f(p.get('rt'))} min。"),
    "FORM_EXPLAINED": lambda p: (
        f"其 {p.get('adduct', '')} 加合物形式中含有按其他物种洗脱曲线变化的离子："
        + ("、".join(f"{_mass(s.get('mass'))}（{_f(s.get('rt'))} min）"
                     for s in p.get("sources") or []) or "-") + "。"),
    "FORM_OF_UNLISTED": lambda p: (
        f"其 {p.get('adduct', '')} 加合物列中含有一个未报告物种的 {p.get('other', '')} 形式："
        f"{_mass(p.get('mass'))}，{_f(p.get('rt'))} min，高 {_f(p.get('ratio'), 1)} 倍。"),
    "ISOBARIC_CANDIDATE": _candidate,
    "FORM_TRIMMED": lambda p: (
        f"其 {p.get('adduct', '')} 加合物形式中不随该物种洗脱的读数（占该形式的 "
        f"{_f(p.get('percent'), 0)} %，{p.get('where') or '-'}）已剔除，不归属任何物种。"),
    "MASS_TRACE_ONLY": lambda p: ("仅由质量迹线发现：所在区域的 TIC 上没有峰。是否计入总量由分析人员"
                                  "决定。"),
    "LATER_ELUTION": _later,
    "OTHER_POLARITY": lambda p: ("在" + ("正" if p.get("polarity") == "positive" else "负")
                                 + "离子模式下也可见。"),
    "MONO_NOT_READ": lambda p: ("未读出单同位素质量，报告平均质量："
                                + mono_reason_zh(p.get("reason_code") or p.get("reason") or "")
                                + "。"),
    "MONO_PIECES": lambda p: (f"其各部分读出的单同位素峰相差 {_f(p.get('ppm'), 0)} ppm：请核对单同位素"
                              "质量。"),
    "CLASS_AUTO": lambda p: f"化合物类别由软件自动选择：{class_zh(p.get('compound_class'))}。",
    "POSSIBLE_HARMONIC": lambda p: ("可能是谐波读数（另一物种的离子按其他电荷读出），请核对其电荷态"
                                    "与同位素间距。"),
    "SATURATION": _saturation,
    "UV_PEAK_NOT_COUNTED": lambda p: (
        f"其所在的 UV 峰 #{p.get('peak_id')}（{_f(p.get('rt'))} min）不计入 UV 纯度的"
        f"“{READING_ZH.get(p.get('reading'), p.get('reading'))}”读数："
        f"{uv_reason_zh(p.get('reason'))}。"),
    "REGION_EDGE": _edge,
    "WINDOW_EDGE": _window_edge,
    "LOW_ABUNDANCE": lambda p: (f"含量很低：占所列物种的 {_f(p.get('percent'), 3)} %，低于 "
                                f"{_g(p.get('threshold'))} %。读数的相对误差较大。"),
    "BELOW_FLOOR": lambda p: (f"低于杂质表的下限（{_g(p.get('floor'))} %），不在杂质表中列出。"),
    "RUN_NO_SPECIES": lambda p: "本次运行未发现物种：请核对方法（极性、质量范围、电荷范围）与分析时间窗。",
    "RUN_CHARGE_CHECK": _run_charge_check,
    "RUN_NO_SECOND": lambda p: (
        f"有 {p.get('species', '-')} 个物种未确认第二个电荷态（占信号的 "
        f"{_f(p.get('share_pct'), 4)} %），单独列出待审阅"
        + (f"；质量低于 {_g(p.get('min_mass'))} Da 的不作标记"
           if isinstance(p.get("min_mass"), (int, float)) and p["min_mass"] > 0 else "")
        + "。"),
    "RUN_FORMS_LISTED": _forms_listed_run,
    "RUN_FORMS_MERGED": lambda p: (
        f"{p.get('n', '-')} 个加合物形式已合并入其母体物种（由{SET_BY_ZH.get(p.get('set_by'), p.get('set_by'))}"
        "设定）：主百分比为全部形式的份额。"),
    "RUN_IDENTIFY_ONLY": lambda p: ("本次运行使用了仅供识别的加合物态："
                                    + "、".join(p.get("states") or []) + "。"),
    "RUN_MASS_TRACE_ONLY": lambda p: (
        f"有 {p.get('n', '-')} 个物种仅由质量迹线发现（TIC 上无峰）："
        + "、".join(f"#{i}" for i in p.get("ids") or []) + "。是否计入总量由分析人员决定。"),
    "RUN_SATURATION": lambda p: (
        f"检测到饱和：{p.get('n_peaks', 0)} 个 TIC 峰被标记，{p.get('n_frames', 0)} 张 MS 谱图"
        "检测器信号削顶。被标记峰的 MS 面积偏低，宜以 UV 定量，或稀释后重新进样。"),
    "RUN_UNATTRIBUTED": lambda p: f"列出了 {p.get('n', '-')} 条未归属的加合物信号（仅供参考）。",
    "RUN_INSOURCE": lambda p: (
        f"{p.get('n', '-')} 个物种是与强 {_f(p.get('min_ratio'), 1)} 倍以上的物种共洗脱的较低质量，"
        "标为源内碎片候选（只做标记，不改变含量）。"),
    "RUN_COVERAGE": _coverage,
    "RUN_UNREPORTED_SIGNALS": _unreported_signals,
    "RUN_MS2": _ms2,
    "RUN_SMALL_MOLECULE": _small_molecule,
    "RUN_POLYMER": _polymer,
    "RUN_POLYMER_SCAN": _polymer_scan,
    "RUN_POLYMER_END_UNKNOWN": _polymer_end_unknown,
    "POLYMER_MEMBER": _polymer_member,
    "SM_FORMULA": _sm_formula,
    "SM_NO_FORMULA": _sm_no_formula,
    "SM_ELEMENT_NOT_SEARCHED": lambda p: (
        f"同位素分布提示含 {p.get('elements', '-')}，但分子式搜索没有包括它；如样品可能含该元素，"
        "请在小分子设置中加入，否则上面的分子式候选可能不对。"),
    "SM_CLUSTER_MEMBER": lambda p: (
        f"与组分 {p.get('of', '-')} 共洗脱且质量相差不到 5 Da，按其同位素簇读取（可能是其 37Cl、81Br "
        "等较重的同位素体），分子式见该组分。"),
    "SM_DIMER": lambda p: (
        f"是组分 {p.get('of', '-')} 的 {p.get('form', '-')} 非共价二聚体（{_f(p.get('ppm'), 1)} ppm）："
        "电喷雾源在高浓度下形成的簇离子，不是样品中的杂质。"),
    "ISOTOPE_PLUS1": _isotope_plus1,
    "SM_ADDUCT_ION": lambda p: (
        f"可能是组分 {p.get('of', '-')} 的 {p.get('form', '-')} 加合离子（{_f(p.get('ppm'), 1)} ppm），"
        "被当作独立分子读出。"),
    "RUN_DECOY_FDR": _decoy_fdr,
    "RUN_LOCK_MASS": lambda p: (
        f"锁定质量 {_g(p.get('reference_mz'))}：m/z 校正 {_f(p.get('applied_ppm'), 1)} ppm"
        + (f"，漂移 {_f(p.get('drift_ppm'), 1)} ppm" if p.get("drift_ppm") is not None else "")
        + (f"，{p.get('scans')} 张锁定喷雾谱图" if p.get("scans") is not None else "") + "。"),
    "RUN_UV_DELAY": lambda p: (
        f"UV 与 MS 的时间差 {_f(p.get('delay_min'), 3, sign=True)} min，来源："
        f"{DELAY_FROM_ZH.get(p.get('delay_from'), p.get('delay_from') or '-')}。"),
    "RUN_UV_SCOPE": _uv_scope,
    "RUN_PURITY": _purity,
    "RUN_POTENCY": _potency,
    "RUN_ISOBARIC_SPLIT": lambda p: (
        "同量物种拆分" + ("已开启" if p.get("on") else "已关闭")
        + f"（由{SET_BY_ZH.get(p.get('set_by'), p.get('set_by') or '方法')}设定）：分出 "
        f"{p.get('n_split', 0)} 个物种，{p.get('n_candidates', 0)} 个候选留在加合物形式中。"),
    "RUN_FORM_TRIM": lambda p: (f"加合物列修剪：检查 {p.get('n_tested', '-')} 个，修剪 "
                                f"{p.get('n_trimmed', '-')} 个。"),
    "RUN_WINDOW": _run_window,
    "RUN_UV_BLANK": lambda p: ("已扣除 UV 空白。" if p.get("subtracted")
                               else f"未扣除 UV 空白：{blank_reason_zh(p.get('reason')) or '-'}。"),
    "RUN_POLARITY": lambda p: (f"有 {p.get('untagged', '-')} 张扫描未标极性，按“"
                               + {"positive": "正离子", "negative": "负离子",
                                  "cycle": "极性切换周期"}.get(p.get("stated"), str(p.get("stated")))
                               + "”读取。"),
    "PEAK_SOLVENT": lambda p: "溶剂峰（方法中的积分事件）：不计入纯度。",
    "PEAK_SPLIT": lambda p: "峰被分割（积分事件）。",
    "PEAK_SKIM_REAR": lambda p: "切线撇峰（后肩）：该峰骑在前一大峰的拖尾上。",
    "PEAK_SKIM_FRONT": lambda p: "切线撇峰（前肩）：该峰骑在后一大峰的前沿上。",
    "PEAK_SUM_SLICE": lambda p: "峰加和切片（积分事件）。",
    "PEAK_MANUAL": lambda p: "手动积分。",
    "PEAK_SHOULDER": lambda p: "肩峰：以垂线从主峰切下。",
    "UV_PEAK_CLASS_CHECK": lambda p: "该 UV 峰有离子，但没有方法所设类别的物种：已计入，请核对。",
    "SATURATION_FLAT_TOP": lambda p: f"TIC 在峰的 {_f(p.get('percent'), 0)} % 范围内呈平顶（检测器饱和）。",
    "SATURATION_ESI_DROP": lambda p: (f"相对 UV，MS 响应在峰顶比两翼低 {_f(p.get('percent'), 0)} %"
                                      "（ESI 饱和）。"),
    "flag": lambda p: FLAG_PREFIX_ZH + str(p.get("text", "")),
}


# ------------------------------------------------------------------ table columns
#: the Chinese names of the species table's, the impurity rows' and the peak tables' columns
COLUMN_ZH = {
    # species table (lcmsdeconv.tables.species_columns) and impurity rows
    "id": "编号", "species_id": "物种编号", "name": "物种", "mass": "质量 (Da)",
    "mass_mono": "单同位素质量 (Da)", "mass_average": "平均质量 (Da)",
    "mass_type": "主质量类型", "mass_mono_reason": "未读单同位素质量的原因",
    "delta_vs_main": "与主成分之差 (Da)", "delta_type": "质量差类型", "rt": "保留时间 (min)",
    "rt_apex": "峰顶保留时间 (min)", "area": "面积（基础形式）", "area_all_forms": "面积（全部形式）",
    "area_merged": "面积（合并）", "percent": "含量 %", "percent_base": "含量 %（基础形式）",
    "percent_merged": "含量 %（全部形式）", "charges": "电荷态", "charges_unconfirmed": "未确认电荷态",
    "unconfirmed_charge_share": "未确认电荷态份额", "charge_check": "电荷态检验",
    "mass_spread_ppm": "质量偏差 (ppm)", "adducts": "加合物", "isobaric_with": "同量于",
    "isobaric_with_text": "同量于", "annotation": "注释", "flags": "标记",
    "n_adduct_forms": "加合物形式数", "n_forms_kept_out": "未计入合并量的形式数",
    "form_row": "加合物形式行", "parent_id": "母体物种编号", "adduct_form": "加合物形式",
    "adduct_form_of": "母体物种", "judgement_codes": "判别代码", "polarity": "极性",
    "compound_class": "化合物类别", "max_intensity": "最大强度", "total_intensity": "总强度",
    "base_intensity": "基础形式强度", "score": "得分", "region_id": "区域编号",
    # peak tables (lcmsdeconv.tables.PEAK_COLUMNS and the purity table's extra columns)
    "start": "起点 (min)", "end": "终点 (min)", "height": "峰高", "width_half": "半峰宽 (min)",
    "area_pct": "面积 %", "tailing": "拖尾因子", "symmetry": "对称因子", "code": "基线代码",
    "reading_pct": "面积 %（计入范围）", "counted": "计入", "note": "说明", "is_main": "主峰",
}


#: the peak tables' columns whose key the species table also has with another meaning (a peak's
#: number, a peak's integrated area); :func:`column_zh` with ``table="peaks"`` reads these first
PEAK_COLUMN_ZH = {"id": "峰号", "area": "峰面积", "rt": "保留时间 (min)"}


def column_zh(key: str, en: str | None = None, table: str = "species",
              area_unit: str | None = None) -> str:
    """A table column's Chinese name: :data:`COLUMN_ZH`, with what the English header adds (the
    primary basis, the reading); ``en`` (or ``key``) where the key is unknown. ``table``
    "peaks" names a peak table's column (:data:`PEAK_COLUMN_ZH` first: 峰号, 峰面积), with the
    area's unit where ``area_unit`` is given ("峰面积 (mAU*s)")."""
    key = str(key)
    if table == "peaks" and key in PEAK_COLUMN_ZH:
        zh = PEAK_COLUMN_ZH[key]
        unit = str(area_unit or "").strip()
        return f"{zh} ({unit})" if key == "area" and unit else zh
    zh = COLUMN_ZH.get(key)
    if zh is None:
        return en or key
    en_l = (en or "").lower()
    if key == "mass" and "average" in en_l:
        zh = "平均质量 (Da)"
    if key in ("percent_base", "percent_merged") and "primary" in en_l:
        zh = zh.replace("）", "，主）")
    if key == "reading_pct" and en:
        m = re.search(r"% \((.*?)\)", en)
        if m:
            name = {"all peaks": "全部峰", "sample": "样品峰", "ms": "有物种信号的峰"}.get(
                m[1], m[1])
            zh = f"面积 %（{name}）"
    return zh


# ------------------------------------------------------------------ run warnings
def _w_merge(m) -> str:
    parts = []
    for part in m["parts"].split(", "):
        q = re.fullmatch(r"(\d+) fitted with their species", part)
        if q:
            parts.append(f"{q[1]} 个与其物种一起拟合")
            continue
        q = re.fullmatch(r"(\d+) reported apart and counted with them", part)
        if q:
            parts.append(f"{q[1]} 个另行报告后计入其物种")
            continue
        q = re.fullmatch(r"(\d+) listed apart", part)
        if q:
            parts.append(f"{q[1]} 个单列")
            continue
        parts.append(part)
    return (f"识别出 {m['n']} 个加合物形式，列在其母体物种旁，未合并入母体：{'，'.join(parts)}。"
            "各物种的主百分比为其基础形式的份额；要把这些形式计入其母体（全部形式百分比），可在方法中"
            "设 quant.merge_adduct_forms: true，或在“运行开关”中选择“合并加合物形式”。两种百分比"
            "总是一并给出（percent_base、percent_merged；adduct_forms.csv 列出各形式）。")


def _w_window_text(text: str) -> str:
    m = re.fullmatch(r"(from the start|from (\S+) min) (to the end|to (\S+) min)", text)
    if not m:
        return text
    a = "运行开始" if m[2] is None else f"{m[2]} min"
    b = "运行结束" if m[4] is None else f"{m[4]} min"
    return f"{a} 至 {b}"


#: run warnings by pattern: (regex, Chinese text or function of the match)
_WARNINGS: list[tuple[re.Pattern, Any]] = [
    (re.compile(r"(?P<n>\d+) adduct forms identified and listed beside their parents, not merged "
                r"into them: (?P<parts>.*?)\. The primary % .*", re.S), _w_merge),
    (re.compile(r"the run's isotope peaks are (?P<x>[\d.]+) times as wide as the method's "
                r"instrument model says \(resolution (?P<r>\S+) at m/z (?P<mz>\S+)\): no "
                r"monoisotopic mass is reported; check instrument.resolution"),
     lambda m: (f"本次运行的同位素峰宽是方法仪器模型所述的 {m['x']} 倍（在 m/z {m['mz']} 处分辨率 "
                f"{m['r']}）：不报告单同位素质量；请核对 instrument.resolution。")),
    (re.compile(r"deconvolution\.mass_type auto is read as average \(as before 0\.1\.3\); set mono "
                r"for monoisotopic primary masses"),
     "deconvolution.mass_type 为 auto，按平均质量处理（与 0.1.3 之前相同）；如需以单同位素质量为主"
     "质量，请设为 mono。"),
    (re.compile(r"deconvolution\.mass_type (?P<v>.+?) is not average, mono or auto; the average "
                r"mass is reported"),
     lambda m: f"deconvolution.mass_type 的值 {m['v']} 不是 average、mono 或 auto：报告平均质量。"),
    (re.compile(r"the analysis window \((?P<w>.*?)\) holds no MS scans; the run's scans span "
                r"(?P<span>.*)"),
     lambda m: (f"分析时间窗（{_w_window_text(m['w'])}）内没有 MS 扫描；本次运行的扫描范围为 "
                f"{m['span']}。")),
    (re.compile(r"the analysis window \((?P<w>.*?)\) holds no (?P<pol>positive|negative) scans; "
                r"the run's \w+ scans span (?P<span>.*)"),
     lambda m: (f"分析时间窗（{_w_window_text(m['w'])}）内没有"
                f"{'正' if m['pol'] == 'positive' else '负'}离子扫描；本次运行该极性扫描的范围为 "
                f"{m['span']}。")),
    (re.compile(r"linking\.split_isobaric_forms needs deconvolution\.quantify_frames: no adduct "
                r"form was tested"),
     "linking.split_isobaric_forms 需要 deconvolution.quantify_frames：未检验任何加合物形式。"),
    (re.compile(r"linking\.trim_untracked_forms needs deconvolution\.quantify_frames: no adduct "
                r"form was tested"),
     "linking.trim_untracked_forms 需要 deconvolution.quantify_frames：未检验任何加合物形式。"),
    (re.compile(r"the (?P<name>.+?) integration's slope threshold \((?P<used>\S+) per min\) is "
                r"(?P<x>\S+) x what the trace's noise needs: peaks under about (?P<floor>\S+) "
                r"(?P<unit>.*?) ?\(at the method's peak width\) are not integrated; set "
                r"(?P<key>\S+)\.slope_sensitivity: 0 with slope_noise: blocks, or check the "
                r"trace's units"),
     lambda m: (f"{m['name']} 积分的斜率阈值（每分钟 {m['used']}）是该曲线噪声所需的 {m['x']} 倍："
                f"低于约 {m['floor']} {m['unit']}（按方法的峰宽）的峰不会被积分；请设 "
                f"{m['key']}.slope_sensitivity: 0 并用 slope_noise: blocks，或核对曲线的单位。")),
    (re.compile(r"the (?P<name>.+?) integration found (?P<found>one peak|no peak) although the "
                r"trace holds (?P<held>.+?) that a slope threshold read from its noise integrates "
                r"\(above (?P<f>\S+) x its noise and (?P<floor>.+?)\): check (?P<key>\S+)"
                r"\.slope_sensitivity and peak_width.*", re.S),
     lambda m: (f"{m['name']} 积分只找到{'一个峰' if m['found'] == 'one peak' else '零个峰'}，而该"
                f"曲线有{'若干个' if 'maxima' in m['held'] else '一个'}分开的极大值，按其噪声读出的斜率"
                f"阈值可以积分（高于噪声的 {m['f']} 倍且高于 {m['floor']}）：请核对 "
                f"{m['key']}.slope_sensitivity 与 peak_width（0 表示从曲线噪声读取斜率阈值，需要曲线"
                "中有一段基线；大于 0 的数为手动设定）。")),
    (re.compile(r"no peak was integrated on the (?P<name>.+?) trace with the slope threshold read "
                r"from its noise, although the trace is one band \((?P<w>\S+) of its (?P<span>\S+)"
                r" min wide at half height, (?P<x>\S+) x its point noise\).*?set (?P<key>\S+)"
                r"\.slope_sensitivity by hand.*", re.S),
     lambda m: (f"{m['name']} 曲线按其噪声读出的斜率阈值没有积分出峰，而该曲线是一个谱带（半高宽 "
                f"{m['w']} min，曲线全长 {m['span']} min，为点噪声的 {m['x']} 倍）：没有基线的曲线"
                f"（较短的截取段）会把谱带当作噪声；请手动设定 {m['key']}.slope_sensitivity（大于 "
                "0 的数，单位为曲线单位每分钟）。")),
    (re.compile(r"the UV-to-MS delay was estimated from this run \((?P<d>\S+) min\).*", re.S),
     lambda m: (f"UV 与 MS 的时间差由本次运行估计（{m['d']} min）：请设定仪器从 UV 检测器到离子源"
                "的体积（acquisition.uv_ms_delay_ul）及流速（acquisition.flow_rate_ml_min，文件中无"
                "流速曲线时），或直接设定 saturation.uv_delay_min。")),
    (re.compile(r"the UV-to-MS delay could not be estimated from this run \(no species signal near "
                r"the UV trace's peaks\) and the method sets none: 0 is used"),
     "无法由本次运行估计 UV 与 MS 的时间差（UV 峰附近没有物种信号），方法也未设定：按 0 计。"),
    (re.compile(r"the UV-to-MS delay estimated from this run \((?P<e>\S+) min\) differs from the "
                r"method's \((?P<d>\S+) min, from (?P<src>.+?)\) by more than half a peak width: "
                r"check the setting"),
     lambda m: (f"由本次运行估计的 UV 与 MS 时间差（{m['e']} min）与方法的（{m['d']} min，来自 "
                f"{m['src']}）相差超过半个峰宽：请核对该设置。")),
    (re.compile(r"acquisition\.uv_ms_delay_ul is set but the flow rate is unknown \((?P<why>.*?)"
                r"\): the UV-to-MS delay is (?P<how>estimated from this run|not set)", re.S),
     lambda m: ("已设 acquisition.uv_ms_delay_ul，但流速未知（文件中无流速曲线，"
                "acquisition.flow_rate_ml_min 为空）：UV 与 MS 的时间差"
                + ("由本次运行估计。" if m["how"].startswith("estimated") else "未设定。")
                + f"（原文：{m['why']}）")),
    (re.compile(r"the file's flow rate \((?P<f>\S+) mL/min\) differs from the method's "
                r"acquisition\.flow_rate_ml_min \((?P<m>\S+)\) by more than (?P<p>\S+) %: the "
                r"file's is used for the UV-to-MS delay"),
     lambda m: (f"文件中的流速（{m['f']} mL/min）与方法的 acquisition.flow_rate_ml_min（{m['m']}）"
                f"相差超过 {m['p']} %：计算 UV 与 MS 的时间差时采用文件中的流速。")),
    (re.compile(r"the UV purity's scope needs MS scans; (?P<w>the run has|the analysis window "
                r"holds) none: every UV peak counts"),
     lambda m: ("UV 纯度的计入范围需要 MS 扫描，而"
                + ("本次运行" if m["w"] == "the run has" else "分析时间窗内")
                + "没有：所有 UV 峰都计入。")),
    (re.compile(r"the UV peak with the most species signal \((?P<t>\S+) min\) is not counted in "
                r"the UV purity's (?P<r>\S+) reading: (?P<why>.*)", re.S),
     lambda m: (f"物种信号最多的 UV 峰（{m['t']} min）不计入 UV 纯度的“"
                f"{READING_ZH.get(m['r'], m['r'])}”读数：{uv_reason_zh(m['why'])}。请核对。")),
    (re.compile(r"UV peaks at (?P<where>.+?) min carry the sample's species but lie in a broad run "
                r"outside its elution \(taken for a column wash\) and are not counted in the UV "
                r"purity's (?P<r>\S+) reading; set an analysis window, or check them"),
     lambda m: (f"{m['where']} min 处的 UV 峰含有样品的物种，但位于样品洗脱范围外的宽峰群中（按柱冲洗"
                f"处理），不计入 UV 纯度的“{READING_ZH.get(m['r'], m['r'])}”读数；请设定分析时间窗，"
                "或核对这些峰。")),
    (re.compile(r"UV blank not subtracted: (?P<why>.*); the UV trace is integrated (?P<how>valley "
                r"to valley|on the straight \(common\) baseline)", re.S),
     lambda m: (f"未扣除 UV 空白：{blank_reason_zh(m['why'])}；UV 曲线按"
                + ("谷到谷基线" if m["how"].startswith("valley") else "直线（共同）基线")
                + "积分。")),
    (re.compile(r"Saturation detected: quantify these peaks from UV, or dilute and re-inject\. MS "
                r"areas for flagged peaks under-report the true amount\."),
     "检测到饱和：这些峰宜以 UV 定量，或稀释后重新进样。被标记峰的 MS 面积低于真实量。"),
    (re.compile(r"(?P<n>\d+) MS frames show a clipped \(flat-topped\) detector signal; isotope "
                r"ratios and intensities in those frames are unreliable\."),
     lambda m: f"{m['n']} 张 MS 谱图的检测器信号被削顶（平顶）；这些谱图中的同位素比例与强度不可靠。"),
    (re.compile(r"lock mass (?P<ref>\S+) is set, but the run has no lockspray scans: m/z not "
                r"corrected"),
     lambda m: f"已设锁定质量 {m['ref']}，但本次运行没有锁定喷雾扫描：m/z 未校正。"),
    (re.compile(r"lock mass (?P<ref>\S+): none of the (?P<n>\d+) lockspray scans shows it within "
                r"(?P<w>.+?)(?: \(the peaks read nearest it: (?P<near>.*)\))?: m/z not corrected",
                re.S),
     lambda m: (f"锁定质量 {m['ref']}：{m['n']} 张锁定喷雾扫描中没有一张在 {m['w']} 以内显示该离子"
                + (f"（最近的峰：{m['near']}）" if m["near"] else "") + "：m/z 未校正。")),
    (re.compile(r"lock mass (?P<ref>\S+): the run's m/z were corrected with (?P<other>\S+) already "
                r"and are not corrected again"),
     lambda m: f"锁定质量 {m['ref']}：本次运行的 m/z 已用 {m['other']} 校正过，不再重复校正。"),
    (re.compile(r"lock mass (?P<ref>\S+): (?P<n>\d+) lockspray (?:reading|readings) more than "
                r"(?P<ppm>\S+) ppm off skipped as another ion or a stray point \((?P<list>.*)\)",
                re.S),
     lambda m: (f"锁定质量 {m['ref']}：{m['n']} 个偏离超过 {m['ppm']} ppm 的锁定喷雾读数被视为其他离子"
                f"或离群点而跳过（{m['list']}）。")),
    (re.compile(r"lock mass (?P<ref>\S+): the (?P<n>\d+) readings at (?P<t>\S+) min spread "
                r"(?P<s>\S+) ppm; their median is used"),
     lambda m: f"锁定质量 {m['ref']}：{m['t']} min 处的 {m['n']} 个读数相差 {m['s']} ppm，取其中位数。"),
    (re.compile(r"deconvolution\.mass_type mono had no effect before lcmsdeconv 0\.1\.3.*", re.S),
     "该方法文件写于 lcmsdeconv 0.1.3 之前（无 lcmsdeconv_version），其 deconvolution.mass_type: "
     "mono 在当时不起作用：按平均质量读取（与 0.1.2 报告的质量相同）。如需以单同位素质量为主质量，"
     "请在文件中加上 'lcmsdeconv_version: 0.1.3' 并保留 mass_type: mono。"),
    (re.compile(r"this method file was written before lcmsdeconv 0\.1\.3 \(it carries no "
                r"lcmsdeconv_version\) and (?P<rest>.*)", re.S),
     lambda m: ("该方法文件写于 lcmsdeconv 0.1.3 之前（无 lcmsdeconv_version）：缺少的设置按默认值"
                "读取，0.1.3 修改过的设置保留 0.1.2 的值；如需采用 0.1.3 的改动，请从对应的内置方法中复制"
                f"这些设置。（原文：{m['rest']}）")),
    (re.compile(r"the method processes (?P<every>both polarities|every polarity the run has) "
                r"\(acquisition\.polarity: (?P<p>\w+)\), but only one function of a Waters run is "
                r"read\. (?P<rest>.*)", re.S),
     lambda m: (f"方法要处理{'两种极性' if m['every'] == 'both polarities' else '运行中的所有极性'}"
                f"（acquisition.polarity: {m['p']}），但 Waters 数据只读取了一个功能（function）。"
                f"（原文：{m['rest']}）")),
    (re.compile(r"regions\.tic_exclude leaves out (?P<pct>\S+) % of the (?P<pol>positive|negative) "
                r"ion current: the regions, the TIC peaks and the UV purity's ion excess are read "
                r"on what remains; check that no window covers the sample's own ions"),
     lambda m: (f"regions.tic_exclude 去除了{'正' if m['pol'] == 'positive' else '负'}离子总离子流的 "
                f"{m['pct']} %：区域、TIC 峰和 UV 纯度的离子过量都按剩余部分读取；请确认没有窗口覆盖"
                "样品自身的离子。")),
]


def warning_zh(text: str) -> str:
    """A run warning in Chinese, by pattern; a warning no pattern knows is returned unchanged
    (English)."""
    text = str(text or "")
    for pattern, zh in _WARNINGS:
        m = pattern.fullmatch(text)
        if m:
            return zh(m) if callable(zh) else zh
    return text


def warning_known(text: str) -> bool:
    """Whether :func:`warning_zh` has a Chinese text for ``text``."""
    return any(p.fullmatch(str(text or "")) for p, _ in _WARNINGS)


# ------------------------------------------------------------------ bundled methods
#: the bundled methods' titles in Chinese (lcmsdeconv/configs/*.yaml, by name)
METHOD_TITLES_ZH = {
    "hilic_glycan": "HILIC，正离子 ESI：释放的聚糖与糖肽",
    "iprp_neg_long_rna": "离子对 LC（反相或 HILIC），负离子 ESI：长链 RNA（向导 RNA、mRNA 片段，5–50 kDa，电荷 5–60）",
    "iprp_neg_oligo": "离子对反相 LC（TEA/HFIP），负离子 ESI-ToF：寡核苷酸",
    "orbitrap_iprp_neg_oligo": "离子对 LC（反相或 HILIC），负离子 ESI，Orbitrap 140k：寡核苷酸及其偶联物",
    "orbitrap_rna_digest_map": "RNA 酶切图谱：离子对 LC，负离子 ESI，Orbitrap 140k，固定保留时间窗口",
    "orbitrap_topdown": "Orbitrap 或 FT-ICR：同位素分开的完整蛋白",
    "polymer_pos": "反相或 SEC，正离子 ESI：合成聚合物（PEG 等）",
    "polymer_nh4_pos": "反相或 SEC，正离子 ESI，铵盐流动相：以 NH4+ 携带电荷的聚合物（PEG、泊洛沙姆、聚山梨酯）",
    "qtof_rplc_pos_peptide": "反相 LC，正离子 ESI，Q-TOF 全轮廓谱：合成多肽及其杂质",
    "rda_iprp_neg_oligo": "离子对反相 LC（三丙胺/HFIP），负离子 ESI，Waters RDa ToF（锁定喷雾）：寡核苷酸",
    "rplc_pos_protein": "反相 LC，正离子 ESI-ToF：完整蛋白或多肽",
    "sec_native": "体积排阻 LC，非变性 ESI：蛋白复合物与聚集体",
    "small_molecule_switching": "反相 LC，正负极性切换：小分子",
}


def title_zh(name: str, default: str | None = None) -> str:
    """A bundled method's Chinese title; ``default`` (else the name) for another method."""
    return METHOD_TITLES_ZH.get(str(name), default if default is not None else str(name))
