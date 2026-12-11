# spikegen 0.2.0：profile MS1 数字加标生成器

按公开数据清单「数字加标步骤」里的新方案，把低丰度物种注入真实 profile MS1 mzML，并写出真值表。只依赖 numpy 和 lxml（`pip install numpy lxml`）。

## 做了什么

1. **读基底**：只读 `rt_window` 内的 MS1 profile 谱图，centroid 谱图和 MS2 原样保留。
2. **从基底估仪器模型**（`--inspect` 只做这一步，不写文件）：
   - 峰宽规律 FWHM = a·(m/z)^c（Orbitrap 默认 c = 1.5，TOF 1.0，FT-ICR 2.0），由主物种同位素峰的对数抛物线拟合得到；
   - 实测峰形：主物种强同位素峰按 σ 归一化后取中位数，±3σ 内用实测，外侧接高斯；
   - 采样网格：点间距 = a·(m/z)^c（Orbitrap 1.5，TOF 0.5），由连续段的最小间距估计；
   - 质量校准偏差：主物种同位素峰的中位 ppm 误差，注入物种按同样偏差放置；
   - 每电荷强度 q（峰高/电荷）：用主物种同位素比例在扫描间的散布估计（计数噪声下无偏，真实数据中混入其他噪声，所以是上限，对应离子更少、噪声更大，偏保守）。也可在配置里直接给定；
   - 噪声阈值：每 20 Th 窗口内存储点的下限（Orbitrap profile 已丢弃阈值以下的点）。
3. **生成杂质信号**：主物种元素组成加上质量差公式，算同位素分布；每个扫描、每个电荷态的目标信号按 `rt_shift` 平移主物种洗脱曲线得到。默认（0.2.0 起，`level_basis: area`）按峰面积：杂质在 m/z 和时间上积分的信号 = 水平 × 主物种同电荷态的积分信号（各同位素在 ±3σ 内按网格间距加权求和）；`level_basis: height` 保留 0.1.x 的峰高比。离子数 = 峰高 /(q·z)，各同位素按泊松抽样；质心按 σ/√n 抖动；用实测峰形渲染。
4. **补网格并施加阈值**：杂质落在基底已丢弃点的区域时，在仪器自己的采样网格上补点（相位对齐到最近的存储点），补点处加 σ = `gap_noise_sigma_frac` × 阈值的噪声，叠加后低于阈值的补点删掉。原有点只加不减。
5. **写出**：profile mzML（同精度、同压缩；去掉 indexedmzML 外壳，TIC/BPI 等 cvParam 同步更新）和真值表 CSV。

## 用法

```
python3 spikegen.py --inspect config.json   # 先看仪器模型和主物种电荷分布
python3 spikegen.py config.json             # 按 runs 逐个写出加标文件
python3 tests/check_output.py base.mzML spiked.mzML spiked.truth.csv config.json   # 核对输出
```

同一质量差的不同水平要放在不同的 run 里（一个 run 一个输出文件）。

## 配置字段

| 字段 | 说明 |
|---|---|
| `input` | profile mzML（msconvert 转换时不要加 peakPicking，不要用 numpress） |
| `polarity` | `negative` 或 `positive` |
| `analyzer` | `orbitrap`、`tof`、`fticr`；决定峰宽和网格的指数，可用 `fwhm_exponent`、`spacing_exponent` 覆盖 |
| `rt_window` | 分钟；应覆盖主峰整个洗脱过程 |
| `main.formula` | 主物种元素组成（中性）；或 `averagine`（dna、rna、dna_ps、rna_ps、protein）加 `avg_mass` |
| `main.charges` | 主物种电荷态列表 |
| `intensity_per_charge` | `auto`（同位素比例散布估计，真实数据中为上限）、`agc`（由 AGC 目标和注入时间推算）或数值（峰高/电荷） |
| `agc_target` | `agc` 方式必填，AGC 目标电荷数，例如 1e6 |
| `max_injection_time_ms` | `agc` 方式可选，最大注入时间；只用注入时间低于它 90% 的扫描 |
| `injection_time_scaling` | 默认 true；文件带注入时间时，每电荷强度按扫描换算为 it_ref/it |
| `threshold` | `auto`、数值、或 `none`（不丢弃低点的数据，例如多数 TOF profile） |
| `gap_noise_sigma_frac` | 补点噪声 σ 与阈值之比，默认 1/3（假设值） |
| `delta_table` | 可选，质量差表，例如 Transformation_synONIM.txt；`delta` 可写表中的名称或 ID |
| `avoid_tol_da` | 注入质量差与表中条目的比对容差，结果写进真值表 `matches_delta_table` |
| `level_basis` | `area`（默认）或 `height` |
| `calibrate_area` | 默认 false；为 true 时按阈值后保留的面积再校准一次注入水平 |
| `runs[].impurities[]` | `name`、`delta`、`level`（比例，0.001 = 0.1%）、`rt_shift`（分钟）、`charge_shift`（整数） |

`delta` 可写：预设名（`PS_to_PO`、`PO_to_PS`、`deamination`、`Na`、`K`、`oxidation`、`H2O_loss`）、质量差表里的名称或 ID、带符号的公式（`S-1O1`、`C10H11N5O5P1F1`），或它们的列表（相加）。读质量差表时，若公式算出的单同位素质量差与表中所列不符而差值正好是整数个 H，会自动补 H（表中 Na、K 加合物行只写了 Na、K，所列质量差对应 Na−H、K−H）。

## 真值表列

`level_basis` 水平的定义；`level_target` 目标水平；`level_realised` 泊松抽样后实际注入的水平（面积基准时为注入面积比）；`level_height` 同一注入对应的峰高比；`level_area_kept` 阈值处理后保留的面积比；`main_signal_in_rt_window` `rt_window` 内含主物种信号的比例（杂质只复制窗口内的洗脱曲线，窗口切掉主峰拖尾时小于 1）；`level_vs_whole_main` 相对整个主峰的水平 = `level_realised` × 前者；`ions_injected` 注入离子数；`height_kept_fraction` 阈值处理后峰顶仍保留的注入峰高比例（低水平时会明显小于 1，这正是阈值造成的真实检出损失）；`base_signal_at_position_rel_level` 基底在该物种最强同位素位置已有的信号与注入水平之比，大于 0.3 会报警，说明该位置有天然物种或主峰同位素重叠（例如脱氨与 ¹³C 峰只差 0.019 Da），该物种的召回不能直接计分；`matches_delta_table` 与质量差表重合的条目。文件头注释里记录分辨率、网格、校准偏差、q、阈值和随机种子。

## 自测结果（合成 Orbitrap 数据，tests/make_base.py）

已知真值：R = 120,000 @ m/z 200，每 FWHM 5 个点，q = 4.0，阈值 100，校准偏差 +1.5 ppm，含 0.5% n−1 和 0.3% PS→PO 天然杂质。

- 估计值：R @ m/z 1000 = 53,670（真值 53,666），网格指数 1.50，校准 +1.50 ppm，q = 3.96；
- 补点落在仪器网格上，相位误差中位数 4×10⁻⁶ 步；输出 XML 可解析，原有点没有丢失或减小，新补点没有低于阈值的；
- 1% Na 加合和 3% K 加合（+0.03 min）：差谱测得 1.05% 和 3.00%，质量误差 +1.5 ppm（等于注入的校准偏差）；
- 0.1% 水平时阈值后只保留 22–44% 的峰高，0.03% 和 0.01% 基本被阈值截掉，符合该 AGC 水平下的计数统计；
- 已存在于基底的 PS→PO（0.3%）和与 ¹³C 重叠的脱氨都被报警。

## 局限

- 已在合成数据和 Zenodo 14927266（Tutiš et al. 2025）三组实测数据上验证注入量；还没有和同水平的实物加标逐一比较检出与定量。
- 杂质只复制 `rt_window` 内的洗脱曲线；窗口切掉主峰拖尾时，相对整个主峰的水平要看 `level_vs_whole_main`。
- 与主峰共洗脱的低水平杂质每个同位素只有少量离子，阈值会截掉大部分信号（看 `level_area_kept`），这是计数统计的结果，不是注入不足。
- 不模拟离子抑制、空间电荷、检测器饱和，也不模拟杂质与主峰电荷分布的差异（只能整体平移 `charge_shift`）。
- 补点噪声水平是假设值；q 在真实数据中是上限。
- 杂质洗脱曲线与主峰同形，只做平移。
- 只改 rt_window 内的 MS1 profile 谱图；色谱图（TIC）不更新；输出不带索引；不支持 numpress。

## 0.2.0 自测

- 合成数据：面积基准下 1% 三个物种注入面积比 0.999–1.024%（峰高比 0.926–1.009%）；输出 XML 可解析，原有点不变，新补点没有低于阈值的。
- 实测数据（Tutiš et al. 2025 IP-HILIC NC）：独立的差谱积分（加标测试分发包里的 scripts/05_area_check.py）显示 IP-HILIC NC 2% 的三个加标在各自时间窗内与真值表中阈值后保留的面积相差 0.1% 到 2.5%；该文件 `rt_window` 只含主峰 93.8% 的信号，真值表据此给出相对整个主峰的水平。
