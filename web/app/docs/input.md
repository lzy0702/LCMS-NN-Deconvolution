# 输入数据

## 数据文件格式 {#formats}

网页版读取两种格式：

| 格式 | 扩展名 | 说明 |
| --- | --- | --- |
| mzML | `.mzML`、`.xml` | 开放的标准格式（文本 + base64 数组） |
| mzMLb | `.mzMLb`、`.h5` | mzML 存入 HDF5，数组可压缩（gzip），文件小、读取快 |

mzMLb 的数组须不压缩或用 gzip（zlib）压缩；用其他压缩过滤器（如 Blosc）写的 mzMLb 网页版读不了（错误代码 E_INPUT），请用 msconvert 重新转换或转为 mzML。

谱图可以是轮廓（profile）或质心（centroid）数据。文件中的 UV 色谱（如 PDA 或 VWD 通道）会一并读入；没有 UV 时也可另给 UV 文件（见下）。

读入文件后，页面显示扫描数、保留时间范围、m/z 范围、极性和估计内存。原始数据读入后就可以在“自由浏览”中查看，不必等处理完成。

## 用 msconvert 转换原始文件 {#msconvert}

仪器厂商的原始文件（Thermo `.raw`、Waters `.raw` 文件夹、Agilent `.d` 文件夹）需要先用 ProteoWizard 的 msconvert 转换。建议：

```
msconvert run.raw --mzMLb -o out/
msconvert run.raw --mzML --zlib -o out/
```

第一行写 mzMLb，第二行写压缩数组的 mzML；在 msconvert 的图形界面中选择相应的输出格式也可以。注意：

- 无需峰拾取（peakPicking）或其他滤波器：轮廓数据可直接处理。
- Waters 数据通常含锁定喷雾（lockspray）功能。本机程序默认读取 MS1 扫描最多的功能；需要锁定质量校正时在方法中设定锁定质量（见[设置：锁定质量](settings.md#lock-mass)）。
- 有些转换器不写扫描极性。这时处理前需要说明极性（见下文“极性”）。

本机程序（lcmsdeconv）还能直接读取 Thermo `.raw`；网页版不能。

## UV 数据（可选） {#uv-csv}

当 UV 色谱不在 mzML/mzMLb 中时，可在“处理”页的“UV 数据（可选）”中给一个两列文本文件：

- 第一列保留时间（分钟），第二列吸光度（AU）。
- 第一行是列名（例如 `time_min,absorbance`）；以 `#` 开头的行是注释。
- `.csv` 文件用逗号分隔；`.txt` 文件用制表符分隔。

示例：

```
time_min,absorbance
0.000,0.00012
0.005,0.00013
0.010,0.00011
```

UV 与 MS 之间有时间差（检测池到离子源的管路），软件会估计或按设置计算这个时间差（见[设置：UV 与 MS 的时间差](settings.md#uv-delay)）。

## 名称别名（可选） {#aliases}

别名用于在页面、结果和导出文件中把运行名称、通道名称中的某段文字换成另一段，例如把内部编号换成“样品A”。在“处理”页的“名称别名（可选）”中选一个 UTF-8 文本文件（`.txt`、`.tsv` 或 `.csv`），每行一对：

```
# 注释行以 # 开头
XYZ-0001=样品A
XYZ-0002=样品B
```

规则：每行在第一个 `=` 处分开，左边是原文字，右边是显示的文字，两边的空格忽略；空行和 `#` 开头的行跳过。别名只在本页使用，不保存到浏览器。与本机程序的 `--alias OLD=NEW`、`--alias-file` 相同。

## 极性 {#polarity}

方法规定处理哪种极性（自动、正离子、负离子或两种）。文件中的每张扫描通常标明极性。

有些转换器不写扫描极性。含这类扫描的运行需要说明它们的极性才会处理：在“处理”页的“未标极性的扫描按”中选择正离子、负离子或“按极性切换周期”。所说明的极性与文件中已标的扫描矛盾时拒绝处理（错误代码 E_POLARITY，见[错误代码](troubleshooting.md#e_polarity)）。也可在方法中设定（见[设置：未标极性的扫描](settings.md#assume-polarity)）。

## 文件大小与内存 {#memory}

浏览器中单个处理引擎约有 3 GB 内存上限。读入文件后页面显示估计内存；超过上限时会提示。处理很大的运行时：

- 关闭其他占内存的标签页；
- 用“分析时间窗”只处理运行的一部分（见[设置：分析时间窗](settings.md#rt-window)）；
- 或在本机程序中处理（见[与本机程序的关系](native.md#run-natively)）。

内存不足时处理会停止，错误代码 E_MEM（见[错误代码](troubleshooting.md#e_mem)）。
