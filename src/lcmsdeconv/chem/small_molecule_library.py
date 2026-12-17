"""The products expected beside a small-molecule target given by its formula: the common
transformations of a drug substance or a synthesis intermediate (oxidation, reduction,
hydrolysis, dealkylation, dehalogenation, ...) and the loss of the protecting or activating
groups the user says the target carries (Boc, tert-butyl, silyl ethers, boronic esters).

:func:`related_products` lists them for :func:`lcmsdeconv.chem.target.related`, each named
after the target ("目标分子 +O"). A transformation is listed only where the product's formula has
no negative count, so a dechlorination needs a chlorine and a silyl loss a silicon; one that
needs a group (a Boc loss) is listed only where the user named the group, since a mass
difference alone cannot say a molecule held it.
"""

from __future__ import annotations

from collections.abc import Iterable, Mapping

#: the transformations listed for every small-molecule formula target where the product's
#: formula allows: (id, Chinese label, English label, what is gained, what is lost, basis)
TRANSFORMATIONS: tuple[dict, ...] = (
    {"id": "oxidation", "label_zh": "+O（氧化、羟基化或 N-氧化）",
     "label_en": "+O (oxidation, hydroxylation or N-oxide)", "gain": "O", "loss": "",
     "basis_zh": "储存和强制降解（过氧化物、光照）中最常见的降解途径"},
    {"id": "dioxidation", "label_zh": "+2O（两次氧化）", "label_en": "+2O (dioxidation)",
     "gain": "O2", "loss": "", "basis_zh": "进一步氧化（如硫醚→砜）"},
    {"id": "dehydrogenation", "label_zh": "−2H（脱氢、芳构化）",
     "label_en": "-2H (dehydrogenation)", "gain": "", "loss": "H2",
     "basis_zh": "氧化脱氢或芳构化"},
    {"id": "hydrogenation", "label_zh": "+2H（加氢、还原）", "label_en": "+2H (reduction)",
     "gain": "H2", "loss": "", "basis_zh": "还原（双键、羰基、硝基中间态）"},
    {"id": "hydrolysis", "label_zh": "+H2O（水解开环或加水）",
     "label_en": "+H2O (hydrolysis, ring opening)", "gain": "H2O", "loss": "",
     "basis_zh": "内酯、内酰胺、环氧等开环水解"},
    {"id": "dehydration", "label_zh": "−H2O（脱水、环化）", "label_en": "-H2O (dehydration)",
     "gain": "", "loss": "H2O", "basis_zh": "脱水或分子内环化"},
    {"id": "demethylation", "label_zh": "−CH2（脱甲基、甲酯水解）",
     "label_en": "-CH2 (demethylation, methyl ester hydrolysis)", "gain": "", "loss": "CH2",
     "basis_zh": "O/N-脱甲基或甲酯水解"},
    {"id": "methylation", "label_zh": "+CH2（甲基化、甲酯）",
     "label_en": "+CH2 (methylation, methyl ester)", "gain": "CH2", "loss": "",
     "basis_zh": "甲醇中成酯或过度甲基化"},
    {"id": "deethylation", "label_zh": "−C2H4（脱乙基、乙酯水解）",
     "label_en": "-C2H4 (deethylation, ethyl ester hydrolysis)", "gain": "", "loss": "C2H4",
     "basis_zh": "N/O-脱乙基或乙酯水解"},
    {"id": "ethylation", "label_zh": "+C2H4（乙酯、乙基化）",
     "label_en": "+C2H4 (ethyl ester, ethylation)", "gain": "C2H4", "loss": "",
     "basis_zh": "乙醇中成酯"},
    {"id": "acetylation", "label_zh": "+C2H2O（乙酰化）", "label_en": "+C2H2O (acetylation)",
     "gain": "C2H2O", "loss": "", "basis_zh": "乙酸、乙酸酐或乙酰氯带来的乙酰化"},
    {"id": "decarboxylation", "label_zh": "−CO2（脱羧）", "label_en": "-CO2 (decarboxylation)",
     "gain": "", "loss": "CO2", "basis_zh": "羧酸受热脱羧"},
    {"id": "dechlorination", "label_zh": "Cl→H（脱氯）", "label_en": "Cl -> H (dechlorination)",
     "gain": "H", "loss": "Cl", "basis_zh": "还原脱卤（如催化氢化）"},
    {"id": "debromination", "label_zh": "Br→H（脱溴）", "label_en": "Br -> H (debromination)",
     "gain": "H", "loss": "Br", "basis_zh": "还原脱卤或偶联中的副反应"},
    {"id": "deiodination", "label_zh": "I→H（脱碘）", "label_en": "I -> H (deiodination)",
     "gain": "H", "loss": "I", "basis_zh": "还原脱卤或光解"},
    {"id": "defluorination", "label_zh": "F→H（脱氟）", "label_en": "F -> H (defluorination)",
     "gain": "H", "loss": "F", "basis_zh": "少见；氟原料中的去氟杂质"},
    {"id": "chloro_hydrolysis", "label_zh": "Cl→OH（氯被羟基取代）",
     "label_en": "Cl -> OH (hydrolysis of a chloride)", "gain": "HO", "loss": "Cl",
     "basis_zh": "活泼氯（酰氯、杂芳基氯）水解"},
    {"id": "bromo_hydrolysis", "label_zh": "Br→OH（溴被羟基取代）",
     "label_en": "Br -> OH (hydrolysis of a bromide)", "gain": "HO", "loss": "Br",
     "basis_zh": "活泼溴水解"},
    {"id": "chlorination", "label_zh": "+Cl−H（多一个氯）",
     "label_en": "+Cl -H (one more chlorine)", "gain": "Cl", "loss": "H",
     "basis_zh": "过度氯化或氯代原料杂质"},
    {"id": "bromination", "label_zh": "+Br−H（多一个溴）",
     "label_en": "+Br -H (one more bromine)", "gain": "Br", "loss": "H",
     "basis_zh": "过度溴化"},
    {"id": "deboronation_boh2", "label_zh": "B(OH)2→H（硼酸质子化脱硼）",
     "label_en": "B(OH)2 -> H (protodeboronation)", "gain": "", "loss": "BHO2",
     "basis_zh": "芳基硼酸在碱或加热下质子化脱硼"},
    {"id": "oxidative_deboronation", "label_zh": "B(OH)2→OH（硼酸氧化成酚）",
     "label_en": "B(OH)2 -> OH (oxidative deboronation)", "gain": "", "loss": "BHO",
     "basis_zh": "芳基硼酸被过氧化物等氧化为酚"},
)

#: the protecting and activating groups a user can say the target carries, with the products
#: their loss or change gives: (id, name, Chinese and English labels, gained, lost, basis)
GROUPS: tuple[dict, ...] = (
    {"id": "Boc", "name_zh": "Boc（叔丁氧羰基）", "products": (
        {"id": "boc_loss", "label_zh": "脱 Boc（−C5H8O2）", "label_en": "Boc removed (-C5H8O2)",
         "gain": "", "loss": "C5H8O2", "basis_zh": "酸性条件下 Boc 脱除"},
        {"id": "boc_tbu_loss", "label_zh": "Boc 失去叔丁基（−C4H8，成氨基甲酸）",
         "label_en": "Boc losing isobutene (-C4H8)", "gain": "", "loss": "C4H8",
         "basis_zh": "Boc 部分裂解"})},
    {"id": "tBu", "name_zh": "叔丁酯或叔丁醚（tBu）", "products": (
        {"id": "tbu_loss", "label_zh": "脱叔丁基（−C4H8）", "label_en": "tBu removed (-C4H8)",
         "gain": "", "loss": "C4H8", "basis_zh": "酸性条件下叔丁酯或叔丁醚水解"},)},
    {"id": "Cbz", "name_zh": "Cbz（苄氧羰基）", "products": (
        {"id": "cbz_loss", "label_zh": "脱 Cbz（−C8H6O2）", "label_en": "Cbz removed (-C8H6O2)",
         "gain": "", "loss": "C8H6O2", "basis_zh": "氢解脱 Cbz"},)},
    {"id": "Fmoc", "name_zh": "Fmoc", "products": (
        {"id": "fmoc_loss", "label_zh": "脱 Fmoc（−C15H10O2）",
         "label_en": "Fmoc removed (-C15H10O2)", "gain": "", "loss": "C15H10O2",
         "basis_zh": "碱性条件下 Fmoc 脱除"},)},
    {"id": "Bn", "name_zh": "苄基（Bn）", "products": (
        {"id": "bn_loss", "label_zh": "脱苄基（−C7H6）", "label_en": "Bn removed (-C7H6)",
         "gain": "", "loss": "C7H6", "basis_zh": "氢解脱苄"},)},
    {"id": "Ac", "name_zh": "乙酰基（Ac）", "products": (
        {"id": "ac_loss", "label_zh": "脱乙酰基（−C2H2O）", "label_en": "Ac removed (-C2H2O)",
         "gain": "", "loss": "C2H2O", "basis_zh": "乙酰基水解"},)},
    {"id": "TMS", "name_zh": "TMS（三甲基硅基）", "products": (
        {"id": "tms_loss", "label_zh": "脱 TMS（−C3H8Si）", "label_en": "TMS removed (-C3H8Si)",
         "gain": "", "loss": "C3H8Si", "basis_zh": "硅醚水解"},)},
    {"id": "TES", "name_zh": "TES（三乙基硅基）", "products": (
        {"id": "tes_loss", "label_zh": "脱 TES（−C6H14Si）", "label_en": "TES removed (-C6H14Si)",
         "gain": "", "loss": "C6H14Si", "basis_zh": "硅醚水解"},)},
    {"id": "TBS", "name_zh": "TBS/TBDMS（叔丁基二甲基硅基）", "products": (
        {"id": "tbs_loss", "label_zh": "脱 TBS（−C6H14Si）", "label_en": "TBS removed (-C6H14Si)",
         "gain": "", "loss": "C6H14Si", "basis_zh": "硅醚水解或氟离子脱除"},)},
    {"id": "TIPS", "name_zh": "TIPS（三异丙基硅基）", "products": (
        {"id": "tips_loss", "label_zh": "脱 TIPS（−C9H20Si）",
         "label_en": "TIPS removed (-C9H20Si)", "gain": "", "loss": "C9H20Si",
         "basis_zh": "硅醚水解或氟离子脱除"},)},
    {"id": "TBDPS", "name_zh": "TBDPS（叔丁基二苯基硅基）", "products": (
        {"id": "tbdps_loss", "label_zh": "脱 TBDPS（−C16H18Si）",
         "label_en": "TBDPS removed (-C16H18Si)", "gain": "", "loss": "C16H18Si",
         "basis_zh": "硅醚水解或氟离子脱除"},)},
    {"id": "Bpin", "name_zh": "Bpin（硼酸频哪醇酯）", "products": (
        {"id": "bpin_hydrolysis", "label_zh": "Bpin→B(OH)2（频哪醇酯水解，−C6H10）",
         "label_en": "Bpin -> B(OH)2 (-C6H10)", "gain": "", "loss": "C6H10",
         "basis_zh": "硼酸频哪醇酯在水相或色谱中水解"},
        {"id": "bpin_deboronation", "label_zh": "Bpin→H（质子化脱硼，−C6H11BO2）",
         "label_en": "Bpin -> H (protodeboronation)", "gain": "", "loss": "C6H11BO2",
         "basis_zh": "偶联反应中的质子化脱硼副产物"},
        {"id": "bpin_oxidation", "label_zh": "Bpin→OH（氧化成酚，−C6H11BO）",
         "label_en": "Bpin -> OH (oxidative deboronation)", "gain": "", "loss": "C6H11BO",
         "basis_zh": "硼酸酯被氧化为酚"})},
)

GROUP_IDS = tuple(g["id"] for g in GROUPS)


def group_ids(raw) -> tuple[list[str], list[str]]:
    """The group ids named in ``raw`` (a list, or text separated by commas, semicolons or spaces;
    case does not matter), and the names it held that are no group here."""
    if raw is None:
        return [], []
    items = raw if isinstance(raw, (list, tuple)) else str(raw).replace("，", ",").replace(
        "、", ",").replace(";", ",").replace("；", ",").replace(" ", ",").split(",")
    by_lower = {g.lower(): g for g in GROUP_IDS} | {"tbdms": "TBS"}
    out: list[str] = []
    unknown: list[str] = []
    for it in items:
        key = str(it).strip()
        if not key:
            continue
        g = by_lower.get(key.lower())
        if g is None:
            unknown.append(key)
        elif g not in out:
            out.append(g)
    return out, unknown


def products(groups: Iterable[str] = ()) -> list[dict]:
    """The transformations, then the products of each group named in ``groups``."""
    named = set(groups)
    out = [dict(t, group=None) for t in TRANSFORMATIONS]
    for g in GROUPS:
        if g["id"] in named:
            out += [dict(p, group=g["id"]) for p in g["products"]]
    return out


def delta_text(gain: str, loss: str) -> str:
    """A transformation as a signed composition: ``O``, ``-H2``, ``H-Cl``."""
    return (gain or "") + (f"-{loss}" if loss else "")


def group_names_zh(ids: Iterable[str]) -> list[str]:
    names = {g["id"]: g["name_zh"] for g in GROUPS}
    return [names.get(i, i) for i in ids]


def lookup(pid: str) -> Mapping | None:
    for p in products(GROUP_IDS):
        if p["id"] == pid:
            return p
    return None
