# 与本机程序的关系

## 同一套代码 {#same-code}

网页版的处理引擎就是本机程序 lcmsdeconv 的 Python 代码，通过 Pyodide（编译为 WebAssembly 的 Python）在浏览器中运行。读取文件、反卷积、关联、积分、定量、判别意见都与本机程序同一份代码；方法文件（YAML）和设置的键也完全相同。网页版多出的部分（审阅、样品信息、报告与导出）不改变软件的处理结果。

## 与本机程序的差别 {#differences}

| 项目 | 网页版 | 本机程序 |
| --- | --- | --- |
| 输入 | mzML、mzMLb | mzML、mzMLb，以及 Thermo `.raw` |
| 电荷判断 | 只用峰梳估计器（comb） | 默认用内置电荷网络（未安装时用峰梳估计器），也可指定 comb |
| 计算 | 浏览器中（WebAssembly），CPU | 本机 Python，CPU（训练电荷网络时可用 GPU） |
| 内存 | 单个引擎约 3 GB 上限 | 只受电脑内存限制 |
| 输出 | 页面、审阅文件、最终结果、Excel、Word、PDF、results.json、species.csv | results.json、species.csv、HTML 报告等 |

数值：同一文件、同一方法、同样的电荷判断（comb）时，物种、质量和含量与本机程序一致；数学库（浮点运算的实现）不同，最后几位小数可能略有差别。本机程序使用电荷网络时，结果可能与网页版（comb）不同：这是两种电荷判断方法的差别，不是网页版的错误。

## 用本机程序处理同一运行 {#run-natively}

在本机用同一方法处理（选峰梳估计器，与网页版一致）：

```
lcmsdeconv process run.mzML --method iprp_neg_oligo --out results/
```

`--method` 可以是内置方法名（`lcmsdeconv methods` 列出全部）或方法 YAML 文件的路径。网页版设置表中改动过的设置，在 YAML 中改为同样的值即可（键相同，见[设置](settings.md)）；要与网页版一样只用峰梳估计器，在方法中设 `deconvolution.model: comb`。“处理”页可查看所选内置方法的 YAML（“查看方法文件（YAML）”）；Excel 的“设置与版本”表列出本次处理的全部设置。

## 运行开关与命令行选项 {#cli-switches}

设置表最上方的“运行开关”对应本机程序的命令行选项：

| 网页版运行开关 | 本机程序 |
| --- | --- |
| 合并加合物形式：合并 / 不合并 | `--merge-adduct-forms` / `--no-merge-adduct-forms` |
| 同量物种拆分：关闭 | `--no-isobaric-split` |
| 同量物种拆分：开启 | 在方法中设 `linking.split_isobaric_forms: true`（无命令行选项） |
| 分析时间窗 | `--rt-window START END` |
| 未标极性扫描的极性 | `--assume-polarity positive`（或 `negative`、`cycle`） |
| UV 数据（可选） | `--uv-csv FILE` |
| 名称别名（可选） | `--alias-file FILE` 或 `--alias OLD=NEW` |

## 离线与数据安全 {#privacy}

网页版不需要安装，不连接网络：程序、Python 引擎、所需的库和说明都在解压后的文件夹中。数据文件只在浏览器内存中读取，不上传、不发送到任何地方。审阅草稿只保存在本机浏览器的存储中。导出的文件由浏览器保存到本机。
