# 从 TIC 中排除背景离子

流动相添加剂和系统污染物产生的离子每张扫描都有，例如质子化的三乙胺等离子对胺、六氟异丙醇（HFIP）及其簇离子、三氟乙酸（TFA）、甲酸和乙酸的簇离子、环硅氧烷、增塑剂（邻苯二甲酸酯）。它们抬高总离子流（TIC）的基线；喷雾强度在扫描之间的波动又使 TIC 噪声变大，小的色谱峰可能被淹没。

方法设置 `regions.tic_exclude`（设置表中的“从 TIC 中排除的离子”，见[设置：区域](settings.md#regions)）列出一组 m/z 窗口，窗口内的离子强度不计入 TIC。默认为空：所有离子都计入，结果与以前完全相同。内置方法都不带任何条目，要排除哪些离子须由使用者决定。

## 条目格式 {#entries}

每条为下列两种形式之一：

**单个离子**：m/z ± 容差，并可同时排除它的前几个同位素峰。

| 字段 | 含义 | 默认 |
|---|---|---|
| `mz` | 离子的 m/z（大于 0） | 必填 |
| `tol` | 窗口半宽（大于 0；ppm 时最多 1000，Da 时最多 5） | 10 |
| `tol_unit` | `ppm` 或 `Da` | `ppm` |
| `polarity` | `both`（两种极性）、`positive`（正离子）或 `negative`（负离子） | `both` |
| `charge` | 1–10，决定同位素峰的间距 | 1 |
| `isotopes` | 0–3：同时排除 m/z + k × 1.0033548 / 电荷（k = 1…同位素峰数）处的同位素峰，每个峰用同样的容差（ppm 按该峰自身的 m/z 计算） | 0 |
| `label` | 显示在结果和报告中的名称（最多 80 个字符） | 无 |

**m/z 范围**：`mz_min` 到 `mz_max`（`mz_min` 须小于 `mz_max`），可加 `polarity` 和 `label`。

窗口包含两端；重叠或相接的窗口合并为一个。最多 200 条。方法文件中的写法：

```yaml
regions:
  tic_exclude:
    - {mz: 102.12773, tol: 0.05, tol_unit: Da, polarity: positive, isotopes: 1, label: TEA}
    - {mz: 166.99371, tol: 10, polarity: negative, isotopes: 1, label: HFIP}
    - {mz_min: 40.0, mz_max: 60.0, label: 低 m/z 段}
```

条目有误时（未知的键、m/z 或容差不大于 0、`mz_min` 不小于 `mz_max`、电荷或同位素峰数超出范围），设置表在该行下给出中文说明，例如“regions.tic_exclude：第 2 条：mz_min（5）须小于 mz_max（2）”，并且不能开始处理。

**容差怎么选。** 轮廓（profile）数据中一个峰有一定宽度：分辨率 20 000 时，m/z 500 处的峰半高宽约 25 mDa（50 ppm）。10 ppm 的窗口只盖住峰顶一小部分，排除不干净。下面的预设离子因此用 ± 0.05 Da：在分辨率约 10 000 以上、m/z 600 以下可盖住整个峰。质心（centroid）数据或分辨率更高时可用较窄的容差。

**同位素峰的位置。** `isotopes` 按 13C 的间距（1.0033548 / 电荷）放置同位素峰。含 Si、S、Cl、Br 的离子，其 M+2 及以后的同位素峰比这个位置轻，可达十几 mDa（硅氧烷 D5 的 M+2 轻 8 mDa、M+3 轻 11 mDa，在 m/z 371 处相当于 22 和 31 ppm）。这类离子请用 Da 为单位的容差（例如 ± 0.05 Da），不要用几个 ppm 的窄窗口。

## 常见添加剂离子（预设） {#presets}

下表的 m/z 由分子式按单同位素元素质量计算（离子质量减去电子质量），不是手工输入的数值。同位素峰数为强度不低于单同位素峰 1 % 的同位素峰个数。一条条目最多带 3 个同位素峰；硅氧烷含 5–8 个 Si，M+4（以及 D7、D8 的 M+5）也超过 1 %，因此另有一条以该离子 M+4 峰的 m/z（由同位素分布计算）为中心的条目，名称为“… M+4”。排除一个硅氧烷时请两条都加上：漏掉 M+4 时，它在 TIC 中仍占该离子的 2–5 %，按 BPC 划分区域时还会成为基峰（见下面的测定示例）。

这些只是建议，处理时不会自动使用。

| 名称 | 化合物 | 离子 | 离子组成 | 极性 | m/z | 同位素峰数 |
|---|---|---|---|---|---|---|
| TEA | 三乙胺（己胺、N,N-二甲基丁胺同为 C6H15N） | [M+H]+ | C6H16N+ | 正 | 102.12773 | 1 |
| TEA 2M+H | 三乙胺质子化二聚体 | [2M+H]+ | C12H31N2+ | 正 | 203.24818 | 1 |
| DIPEA | N,N-二异丙基乙胺（二丁胺同为 C8H19N） | [M+H]+ | C8H20N+ | 正 | 130.15903 | 1 |
| TBA | 三丁胺 | [M+H]+ | C12H28N+ | 正 | 186.22163 | 1 |
| TPA | 三丙胺（二丁基甲胺同为 C9H21N） | [M+H]+ | C9H22N+ | 正 | 144.17468 | 1 |
| DMCHA | N,N-二甲基环己胺 | [M+H]+ | C8H18N+ | 正 | 128.14338 | 1 |
| DHMA | 二己基甲胺 | [M+H]+ | C13H30N+ | 正 | 200.23728 | 2 |
| siloxane D5 | 十甲基环五硅氧烷 | [M+H]+ | C10H31O5Si5+ | 正 | 371.10123 | 3；另一条 375.09795（M+4） |
| siloxane D6 | 十二甲基环六硅氧烷 | [M+H]+ | C12H37O6Si6+ | 正 | 445.12002 | 3；另一条 449.11696（M+4） |
| siloxane D7 | 十四甲基环七硅氧烷 | [M+H]+ | C14H43O7Si7+ | 正 | 519.13882 | 3；另一条 523.13595（M+4、M+5） |
| siloxane D8 | 十六甲基环八硅氧烷 | [M+H]+ | C16H49O8Si8+ | 正 | 593.15761 | 3；另一条 597.15492（M+4、M+5） |
| DBP | 邻苯二甲酸二丁酯 | [M+H]+ | C16H23O4+ | 正 | 279.15909 | 2 |
| DEHP | 邻苯二甲酸二(2-乙基己基)酯 | [M+H]+ | C24H39O4+ | 正 | 391.28429 | 2 |
| DEHP+Na | 邻苯二甲酸二(2-乙基己基)酯钠加合离子 | [M+Na]+ | C24H38NaO4+ | 正 | 413.26623 | 2 |
| HFIP | 六氟异丙醇 | [M-H]- | C3HF6O− | 负 | 166.99371 | 1 |
| HFIP 2M-H | 六氟异丙醇二聚体 | [2M-H]- | C6H3F12O2− | 负 | 334.99469 | 1 |
| HFIP 3M-H | 六氟异丙醇三聚体 | [3M-H]- | C9H5F18O3− | 负 | 502.99567 | 2 |
| TFA | 三氟乙酸 | [M-H]- | C2F3O2− | 负 | 112.98559 | 1 |
| TFA 2M-H | 三氟乙酸二聚体 | [2M-H]- | C4HF6O4− | 负 | 226.97845 | 1 |
| formate | 甲酸 | [M-H]- | CHO2− | 负 | 44.99820 | 1 |
| formate 2M-H | 甲酸二聚体 | [2M-H]- | C2H3O4− | 负 | 91.00368 | 1 |
| acetate | 乙酸 | [M-H]- | C2H3O2− | 负 | 59.01385 | 1 |
| acetate 2M-H | 乙酸二聚体 | [2M-H]- | C4H7O4− | 负 | 119.03498 | 1 |

## 在网页中填写 {#adding}

设置表中该行是一个小表格（m/z、容差、单位、极性、同位素数、名称），可逐行添加、修改、删除，也可添加 m/z 范围；“背景离子建议”列出在至少 90 % 的扫描中出现、变异系数不超过 0.5 的 m/z 通道，与预设离子相符的给出名称，点“加入”加入该离子的全部条目；在“自由浏览”的质谱上可选“从 TIC 中排除此离子”。

该行在“处理”页设置表的“区域”组中（“从 TIC 中排除的离子”），表格下方的按钮：

- **+ 添加离子**：新加一行，m/z 待填，容差 ± 0.05 Da，极性取所打开数据的极性（数据有两种极性时为“两种极性”），同位素数 1。
- **+ 添加 m/z 范围**：新加一行 m/z 下限 – 上限，排除这一段内的全部离子。
- **预设 ▾**：列出[常见添加剂离子](#presets)，点“加入”加入该离子的全部条目（如硅氧烷的 M+4 条目）；已在列表中的显示“已加入”。与所打开数据极性相同的排在前面。
- **背景离子建议**：在打开的数据中查找背景离子（每种极性最多 20 个，按占 TIC 的比例排列），列出 m/z、极性、出现比例、变异系数、占 TIC 的比例和名称（与预设相符时）。处理之后再查找时，处理结果中各物种电荷态的 m/z 窗口不列入建议。建议只是依据，是否排除须由使用者判断。
- **JSON**：以文本查看整个列表，或粘贴列表后点“应用”；写法与方法文件相同（见[条目格式](#entries)）。
- **清空**：删除全部条目（再点一次“确认清空？”才生效）。空表即不排除任何离子。

修改单位时按该行的 m/z 换算容差，窗口不变。条目有误时该行标红并在下方说明（中文，括号内为英文原文），不能开始处理；处理程序拒绝的设置在点“开始处理”后同样显示在对应的行下（以“处理程序：”开头）。改动只用于这一次处理；所用的条目随结果保存（结果中的“设置与版本”，以及 results.json 的 `tic_exclude`）。

在“自由浏览”的质谱上单击一个峰，质谱下方显示“所选峰”和 **从 TIC 中排除此离子**：点它即在列表中加入一条——该峰的 m/z、容差 ± 0.05 Da、当前显示的极性、1 个同位素峰；名称取相符的预设离子（± 0.05 Da 以内），否则为“m/z 数值”。该 m/z 已在列表的窗口内时不再加入，并说明是第几条。

列表一有改动，结果页和“自由浏览”的 TIC 图即按当前列表从打开的数据计算排除后的 TIC，可在“全部离子 / 已排除背景离子 / 两者”之间切换（见[结果中的显示](#outputs)）；结果本身要重新处理后才按新列表计算。

下面是全部预设离子的条目，与“预设”中的相同；也可整行复制到“JSON”文本或方法文件的列表中（每行末尾的逗号用于分隔；列表最后一条后面不要逗号）。

正离子：

```json
{"mz": 102.12773, "tol": 0.05, "tol_unit": "Da", "polarity": "positive", "charge": 1, "isotopes": 1, "label": "TEA"},
{"mz": 203.24818, "tol": 0.05, "tol_unit": "Da", "polarity": "positive", "charge": 1, "isotopes": 1, "label": "TEA 2M+H"},
{"mz": 130.15903, "tol": 0.05, "tol_unit": "Da", "polarity": "positive", "charge": 1, "isotopes": 1, "label": "DIPEA"},
{"mz": 186.22163, "tol": 0.05, "tol_unit": "Da", "polarity": "positive", "charge": 1, "isotopes": 1, "label": "TBA"},
{"mz": 144.17468, "tol": 0.05, "tol_unit": "Da", "polarity": "positive", "charge": 1, "isotopes": 1, "label": "TPA"},
{"mz": 128.14338, "tol": 0.05, "tol_unit": "Da", "polarity": "positive", "charge": 1, "isotopes": 1, "label": "DMCHA"},
{"mz": 200.23728, "tol": 0.05, "tol_unit": "Da", "polarity": "positive", "charge": 1, "isotopes": 2, "label": "DHMA"},
{"mz": 371.10123, "tol": 0.05, "tol_unit": "Da", "polarity": "positive", "charge": 1, "isotopes": 3, "label": "siloxane D5"},
{"mz": 375.09795, "tol": 0.05, "tol_unit": "Da", "polarity": "positive", "charge": 1, "isotopes": 0, "label": "siloxane D5 M+4"},
{"mz": 445.12002, "tol": 0.05, "tol_unit": "Da", "polarity": "positive", "charge": 1, "isotopes": 3, "label": "siloxane D6"},
{"mz": 449.11696, "tol": 0.05, "tol_unit": "Da", "polarity": "positive", "charge": 1, "isotopes": 0, "label": "siloxane D6 M+4"},
{"mz": 519.13882, "tol": 0.05, "tol_unit": "Da", "polarity": "positive", "charge": 1, "isotopes": 3, "label": "siloxane D7"},
{"mz": 523.13595, "tol": 0.05, "tol_unit": "Da", "polarity": "positive", "charge": 1, "isotopes": 1, "label": "siloxane D7 M+4"},
{"mz": 593.15761, "tol": 0.05, "tol_unit": "Da", "polarity": "positive", "charge": 1, "isotopes": 3, "label": "siloxane D8"},
{"mz": 597.15492, "tol": 0.05, "tol_unit": "Da", "polarity": "positive", "charge": 1, "isotopes": 1, "label": "siloxane D8 M+4"},
{"mz": 279.15909, "tol": 0.05, "tol_unit": "Da", "polarity": "positive", "charge": 1, "isotopes": 2, "label": "DBP"},
{"mz": 391.28429, "tol": 0.05, "tol_unit": "Da", "polarity": "positive", "charge": 1, "isotopes": 2, "label": "DEHP"},
{"mz": 413.26623, "tol": 0.05, "tol_unit": "Da", "polarity": "positive", "charge": 1, "isotopes": 2, "label": "DEHP+Na"}
```

负离子：

```json
{"mz": 166.99371, "tol": 0.05, "tol_unit": "Da", "polarity": "negative", "charge": 1, "isotopes": 1, "label": "HFIP"},
{"mz": 334.99469, "tol": 0.05, "tol_unit": "Da", "polarity": "negative", "charge": 1, "isotopes": 1, "label": "HFIP 2M-H"},
{"mz": 502.99567, "tol": 0.05, "tol_unit": "Da", "polarity": "negative", "charge": 1, "isotopes": 2, "label": "HFIP 3M-H"},
{"mz": 112.98559, "tol": 0.05, "tol_unit": "Da", "polarity": "negative", "charge": 1, "isotopes": 1, "label": "TFA"},
{"mz": 226.97845, "tol": 0.05, "tol_unit": "Da", "polarity": "negative", "charge": 1, "isotopes": 1, "label": "TFA 2M-H"},
{"mz": 44.9982, "tol": 0.05, "tol_unit": "Da", "polarity": "negative", "charge": 1, "isotopes": 1, "label": "formate"},
{"mz": 91.00368, "tol": 0.05, "tol_unit": "Da", "polarity": "negative", "charge": 1, "isotopes": 1, "label": "formate 2M-H"},
{"mz": 59.01385, "tol": 0.05, "tol_unit": "Da", "polarity": "negative", "charge": 1, "isotopes": 1, "label": "acetate"},
{"mz": 119.03498, "tol": 0.05, "tol_unit": "Da", "polarity": "negative", "charge": 1, "isotopes": 1, "label": "acetate 2M-H"}
```

加入前请在质谱上确认这些离子在您的数据中确实是一直存在的背景，而不是样品自身的离子。

## 处理时的作用 {#effects}

有条目时，处理中凡是读取 TIC 的地方都读取排除后的 TIC：

- 结果中的 TIC 色谱（TIC+、TIC−）及其峰表；
- 按 TIC 划分区域（`regions.source: tic`），以及按 BPC 划分区域时的基峰（取窗口以外的最高点）；
- 区域的相对下限（`min_rel_tic`）；
- UV 纯度用来与 UV 比较的离子曲线；
- 饱和检查。

质量通道（`regions.mass_traces`）也跳过这些窗口。反卷积读取的谱图不变：被排除的离子如果落在某个物种之下，仍然参与拟合。

## 结果中的显示 {#outputs}

- **色谱**：有条目时可在“全部离子 / 已排除背景离子”之间切换（也可同时显示）。结果页和“自由浏览”的 TIC 图上方有“全部离子”“已排除背景离子”“两者”三个按钮，副标题注明去除了多少离子流；处理前或列表改动后尚未重新处理时，按当前列表从打开的数据计算，副标题注明“尚未重新处理”。
- **TIC 峰表**：按排除后的 TIC 积分。
- **results.json**：`tic_exclude` 记录所用条目，以及每种极性的窗口数和被排除的离子流比例（`removed_share`）；列表为空时没有这一项。
- **警告**：窗口排除了某一极性一半以上的离子流时给出警告，例如“regions.tic_exclude 去除了正离子总离子流的 85.7 %：区域、TIC 峰和 UV 纯度的离子过量都按剩余部分读取；请确认没有窗口覆盖样品自身的离子。”（英文原文：“regions.tic_exclude leaves out 85.7 % of the positive ion current: the regions, the TIC peaks and the UV purity's ion excess are read on what remains; check that no window covers the sample's own ions”）。背景很强时这是正常的，但须确认窗口没有盖住样品离子。
- **报告**：本机程序的 HTML 报告在色谱图中用灰线画出全部离子的 TIC，并在图下说明排除了哪些离子、各占多少离子流（英文原文：“Background ions left out of the TIC.”）。

## 注意事项 {#cautions}

- 不要把样品自身的离子放进列表：被排除的离子不再出现在 TIC 中，按 TIC 找峰时可能漏掉含这些离子的组分。
- 同分异构体共用一个 m/z：例如 C6H15N（三乙胺、己胺、N,N-二甲基丁胺）。
- 排除硅氧烷时连同它的“M+4”条目一起加入；自己输入含 Si、S、Cl、Br 的离子时用 Da 容差（见[同位素峰的位置](#entries)）。
- 背景随梯度变化很大时，排除后的 TIC 仍可能有起伏；可以加宽容差，或加入更多的同位素峰。

## 测定示例 {#measured}

合成数据（`rplc_pos_protein`，两个蛋白，4 分钟，1 Hz，分辨率 20 000 的轮廓数据）。背景为三乙胺、硅氧烷 D5–D7、DBP 和 DEHP（各离子强度不低于 1 % 的同位素峰），总强度为主峰顶点离子流的一半，扫描间波动 2 %：

| | TIC 噪声 | TIC 中位数 | 区域数 | 1.2 min 处的杂质（12 582 Da，约占 TIC 的 1 %） |
|---|---|---|---|---|
| 无背景 | 0 | 0 | 2 | 找到 |
| 有背景，不排除 | 126 075 | 4.74e6 | 1 | 漏掉 |
| 有背景，排除这 6 个预设离子的全部 9 条 | 42 | 40 | 2 | 找到 |
| 同上，但只加每个离子的第一条（硅氧烷缺 M+4） | 2 165 | 43 400 | 2 | 找到 |

排除的离子流占 87 %。按 BPC 划分区域（`regions.source: bpc`）时：不排除得到 8 个区域，其中多数是噪声；排除全部 9 条后得到 2 个区域，杂质找到；只加第一条时，留下的硅氧烷 M+4 峰成为基线上的基峰，杂质漏掉。合成背景只含所列离子，排除后几乎没有剩余；实际数据中还有其他化学噪声，改善幅度会小一些。

在不含背景的合成数据上（蛋白、肽、寡核苷酸三组标准数据用五个内置方法，另有一个寡核苷酸样品和两个正负极性切换的样品）加入同极性的全部预设条目：区域、物种、含量和警告都不变，只有 TIC 峰的面积和高度略有变化，标准数据上不超过 4e-5（相对值），极性切换的蛋白样品上为 5e-4（窗口内的离子流占 0.05 %）。
