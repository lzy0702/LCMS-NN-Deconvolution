/* lcmsdeconv web page: the help texts of the page's options, keyed by the id their "?" button
 * carries (data-help). The settings rows' texts come with the method's settings, not from here.
 *
 * Entry: {title_zh, what_zh (text or paragraphs), default_zh, when_zh, doc ('page#anchor' of the
 * 说明 tab, or null), and optionally type_zh, unit, range_zh, see ['page#anchor'], setting (a
 * settings key whose facts are shown), value_of (id of the element whose value is shown), key
 * (monospace line shown instead of the id), action (true: buttons that do something once, no
 * default_zh)}. Every text is read on its own in the help panel:
 * it names what it refers to instead of pointing at a neighbouring option. The comment above each
 * entry names the code it was checked against. */
(function () {
  'use strict';
  var LCMS = window.LCMS = window.LCMS || {};

  LCMS.helpText = {
    // ------------------------------------------------------------------ 处理 (process.js)

    // process.js drawInput(): #file-run, #btn-choose-run, #dropzone; setRunFile -> openFile
    // (S.dropResults keeps the review); accept list of #file-run
    'file-run': {
      title_zh: '数据文件（mzML / mzMLb）',
      what_zh: [
        '选择要处理的运行文件：mzML（.mzML、.xml）或 mzMLb（.mzMLb、.h5）；也可以把文件拖放到虚线框中。' +
          '读入后页面显示扫描数、保留时间和 m/z 范围、极性与估计内存，「自由浏览」和「二维图」随即可以查看原始数据。',
        '更换数据文件时引擎重新读入数据：已有的处理结果被清除，需要重新处理；人工结论、备注和标注保留。处理期间不能更换。'
      ],
      default_zh: '未选择。',
      when_zh: '开始处理前选择。Thermo .raw、Waters .raw、Agilent .d 须先用 msconvert 转换为 mzML 或 mzMLb。',
      doc: 'input#formats',
      see: ['input#msconvert', 'input#memory'],
      type_zh: '文件'
    },

    // process.js filePick('UV 数据（可选）') -> openFile opts.uvCsv; web/api.py open_run calls
    // io/mzml.py attach_uv_csv (name "UV", or "UV (CSV)" where the file holds a "UV" trace,
    // which is kept; marked attached, put first); process.py takes Run.processing_uv: the
    // attached trace, else acquisition.uv_channel, else the first UV trace (integration, purity,
    // potency); features/regions.py: regions.source 'uv' takes Run.processing_uv() (the
    // attached trace, else the first; default source 'tic'); runchrom.js defaults to the same
    'file-uv': {
      title_zh: 'UV 数据（可选）',
      what_zh: [
        '另给一份 UV 色谱：两列文本文件，第一列保留时间（min），第二列吸光度；.csv 以逗号分隔，.txt 以制表符分隔；' +
          '第一行作为列名读取，以 # 开头的行为注释。',
        '读入后作为名为 UV 的 UV 色谱加入运行（文件中已有名为 UV 的色谱时，这份改名为“UV (CSV)”，文件中的那条保留），' +
          '用于显示，也用于处理中的 UV 积分、面积纯度和效价。',
        '给了这份文件，处理就用它，即使数据文件里有自己的 UV 通道，也不看设置「UV 通道」（acquisition.uv_channel）；' +
          '文件里的 UV 通道仍可在图中选看。未给时，处理用「UV 通道」所指的一条，空时取第一个 UV 通道。',
        '区域划分默认按 TIC，与 UV 无关；只有设置「区域来源」（regions.source）为 UV 时才按 UV 划分区域，' +
          '此时用这份 UV 数据，未给时用运行中的第一个 UV 通道，不看「UV 通道」。',
        '选择或移除后数据文件重新读入，原处理结果被清除。'
      ],
      default_zh: '未选择：使用数据文件内的 UV 色谱（如有）。',
      when_zh: 'UV 色谱不在 mzML / mzMLb 文件中（例如由 UV 检测器单独导出）时选择。',
      doc: 'input#uv-csv',
      see: ['settings#uv-delay'],
      type_zh: '文件（.csv、.txt）'
    },

    // process.js filePick('名称别名（可选）') -> st.aliasText -> openFile opts.aliases;
    // web/api.py parse_aliases (one OLD=NEW per line, '#' lines skipped) -> Aliases.parse
    'file-alias': {
      title_zh: '名称别名（可选）',
      what_zh: [
        '把运行名称、色谱名称、方法名称等文字中的某段文字换成另一段，例如把内部编号换成「样品A」；页面、结果和导出文件都显示替换后的文字。匹配区分大小写。',
        '文件为 UTF-8 文本（.txt、.tsv 或 .csv），每行一对「原文字=显示文字」，在第一个等号处分开，两边的空格忽略；' +
          '空行和以 # 开头的行跳过。别名只在本页使用，不保存到浏览器。选择或移除后数据文件重新读入，原处理结果被清除。'
      ],
      default_zh: '未选择：不替换任何文字。',
      when_zh: '结果或报告中不宜出现内部编号、项目名称时使用。',
      doc: 'input#aliases',
      type_zh: '文件（.txt、.tsv、.csv）'
    },

    // process.js #assume-polarity -> openFile opts.assumePolarity; web/api.py open_run /
    // process: the page's choice, else the method's acquisition.assume_polarity
    'assume-polarity': {
      title_zh: '未标极性扫描的极性（本次运行）',
      what_zh: [
        '有些转换器不在 mzML 中写扫描极性。含这类扫描的运行要说明它们的极性才会处理：' +
          '选正离子或负离子时，未标极性的扫描都按所选极性读取；所说明的极性与文件中已标的扫描矛盾时拒绝处理（错误代码 E_POLARITY）。',
        '「按文件标注」不另作说明：处理时用方法中的「未标极性扫描的极性」（acquisition.assume_polarity）。' +
          '「按极性切换周期」只能在那一项设置中选择。',
        '更改后数据文件按新的说明重新读入，原处理结果被清除；处理期间不能更改。'
      ],
      default_zh: '按文件标注。',
      when_zh: '读入文件后提示扫描没有极性标注，或错误代码为 E_POLARITY 时。',
      doc: 'input#polarity',
      see: ['settings#assume-polarity', 'troubleshooting#e_polarity'],
      type_zh: '选项',
      setting: 'cli.assume_polarity',
      value_of: 'assume-polarity',
      key: 'cli.assume_polarity'
    },

    // runchrom.js: #runchrom-card after run:opened (LCMS.view.chromatograms(): the TIC of each
    // polarity, the UV traces); #rc-mode 查看 / 选择处理范围 / 配对 UV–TIC 峰 (pair mode needs
    // both traces); #rc-polarity and #rc-uv-channel only where the run has more than one
    'runchrom': {
      title_zh: 'TIC 与 UV（处理页）',
      what_zh: [
        '数据文件读入后显示所选极性的 TIC 和文件中的 UV 色谱，两图一起缩放。这里可以在处理前选出要处理的时间范围，' +
          '并用对应的 UV 峰和 TIC 峰定出 UV 与 MS 的时间差。两者都写入下方的设置表，处理时使用。',
        '操作：「查看」= 拖动放大、双击复原；「选择处理范围」= 在图上拖动选出范围；' +
          '「配对 UV–TIC 峰」= 先点 UV 上的一个峰、再点 TIC 上同一物质的峰（顺序不限）。',
        '运行有两种极性时可选 TIC 的极性；有多条 UV 曲线时可选 UV 通道（默认为处理所用的一条：另给的 UV 数据文件，否则方法设置「UV 通道」所指的一条，再否则第一条）。' +
          '这里的 TIC 是全部离子的总和，不扣除「从 TIC 中排除的离子」。'
      ],
      default_zh: '查看。',
      when_zh: '要去掉进样前沿或柱冲洗，或 UV 与 MS 的时间差未知、估计不准时，在开始处理之前使用。',
      doc: 'input#run-chrom',
      see: ['settings#rt-window', 'settings#uv-delay'],
      type_zh: '选项'
    },

    // runchrom.js paintRange / setWindow: cli.rt_window via LCMS.ui.settings.set; shown value
    // cli.rt_window, else regions.rt_window; a drag past the first / last point leaves that end
    // null; 3 decimals; shorter than 0.01 min refused; 清除 -> settings.reset('cli.rt_window')
    'runchrom-range': {
      title_zh: '处理范围',
      what_zh: [
        '只处理这段保留时间（分钟）：区域划分、反卷积、TIC 和 UV 积分、纯度与含量都只在范围内进行。' +
          '在「选择处理范围」下于 TIC 或 UV 上拖动（「查看」下按住 Shift 拖动亦可），或直接填写起点和终点；任一端留空表示从运行开始或到运行结束。' +
          '拖过曲线的起点或终点时，该端留空。',
        '写入设置「分析时间窗（本次运行）」（cli.rt_window），只用于本次运行，优先于方法的「分析时间窗」（regions.rt_window）。' +
          '本次运行未设定时这里显示方法的时间窗；「清除」去掉本次运行的范围。重新选择方法时设置表恢复方法的值。',
        '范围按 MS 的保留时间计。在 UV 图上拖动且 UV 显示原始时间时，已知 UV 与 MS 的时间差就按它换算到 MS 时间。'
      ],
      default_zh: '未设定（用方法的分析时间窗；方法也没有时处理整个运行）。',
      when_zh: '去掉进样前沿、柱冲洗或与样品无关的时间段；数据很大时只处理一部分以节省内存。',
      doc: 'input#run-chrom',
      see: ['settings#rt-window', 'settings#run-switches'],
      type_zh: '时间范围（min）',
      unit: 'min',
      setting: 'cli.rt_window',
      key: 'cli.rt_window'
    },

    // runchrom.js onPlotClick / apex(): ±max(0.02 min, 1.5 % of the view) around the click, then
    // uphill, then the parabola vertex; pairs = {uv, ms}; pairStats mean / range / sd; spread >
    // 0.05 min warned; applyDelay -> settings.set('saturation.uv_delay_min', mean to 4 decimals)
    'runchrom-pairs': {
      title_zh: 'UV–TIC 峰配对',
      what_zh: [
        '在「配对 UV–TIC 峰」下，先点 UV 上的一个峰，再点 TIC 上同一物质的峰（顺序不限），两点组成一对，表中列出两者的峰顶时间和 UV − TIC 的差。' +
          '点击处附近（视图宽度的 1.5 %，至少 0.02 min）最高的一点沿上坡走到峰顶，再用相邻三点的抛物线定出峰顶时间，所以不必点得很准；峰挨得近时先放大再点。',
        '可以配多对：下方给出平均值、范围和标准差，各对相差超过 0.05 min 时提示检查是否配错。' +
          '「应用为 UV 与 MS 的时间差」把平均值写入设置「UV 与 MS 的时间差」（saturation.uv_delay_min，保留 4 位小数），处理时用它把 UV 峰对应到物种。',
        '符号：UV 峰晚于 MS 峰时为正；UV 检测池在离子源上游时 UV 峰先出现，时间差为负。' +
          '配对只在本页保留，读入另一个数据文件时清除；设置表中的值可在那里改回方法的值。',
        '不配对、不应用时，时间差按方法设置：直接给出的值，否则由管路体积与流速计算，再否则由运行估计并给出警告。'
      ],
      when_zh: '方法没有给出时间差、仪器的管路或流速变了，或处理结果提示时间差由运行估计时。选单独洗脱、峰形清楚的峰配对，多配几对更可靠。',
      doc: 'input#run-chrom',
      see: ['settings#uv-delay'],
      type_zh: '操作',
      action: true,
      setting: 'saturation.uv_delay_min',
      key: 'saturation.uv_delay_min'
    },

    // runchrom.js toolbar #rc-uv-time 原始 / 对齐到 MS: enabled with a delay from
    // saturation.uv_delay_min, else acquisition.uv_ms_delay_ul and acquisition.flow_rate_ml_min
    // (-volume / (1000 x flow)); aligned draws the UV at t - delay; display only
    'runchrom-align': {
      title_zh: 'UV 时间：原始 / 对齐到 MS',
      what_zh: [
        '原始：UV 检测器记录的时间。对齐到 MS：按处理将使用的 UV 与 MS 的时间差把 UV 色谱移到 MS 的时间轴上（UV 时间 − 时间差），' +
          '核对应用后 UV 峰与 TIC 峰是否对齐。副标题写明所用的时间差。',
        '时间差取设置「UV 与 MS 的时间差」，没有时由「UV 到离子源的体积」与「流速」计算（文件中有流速曲线时处理以文件为准）；都没有时只能看原始时间。只改变显示。'
      ],
      default_zh: '原始。',
      when_zh: '应用配对结果或改了时间差的设置后，核对对齐的效果。',
      doc: 'input#run-chrom',
      see: ['settings#uv-delay'],
      type_zh: '选项'
    },

    // process.js drawMethods / selectMethod: METHOD_KEY kept in storage; settings.render(rows)
    // starts every row at the method's value; no reprocessing
    'method-select': {
      title_zh: '方法',
      what_zh: [
        '选择处理所用的方法（一套按色谱、离子化方式和分析物选好的设置）。「查看方法文件（YAML）」显示其原文。',
        '选择后下方的设置表按该方法重新填写，之前在表中所做的修改不保留。已有的处理结果不变，重新处理后才按新方法计算。' +
          '所选方法记在本机浏览器中，下次打开页面时沿用。'
      ],
      default_zh: '上次所选的方法；第一次打开页面时为列表中的第一个。',
      when_zh: '换一类样品或色谱条件时选相应的方法；在设置表中改值之前先选好方法。',
      doc: 'settings',
      see: ['index#quick-start'],
      type_zh: '选项',
      value_of: 'method-select'
    },

    // settings.js buildHead #set-show-advanced; draw(): advanced rows shown when the switch is
    // on, when changed or found by the search; showEngineErrors turns it on
    'set-show-advanced': {
      title_zh: '显示高级设置',
      what_zh: '显示设置表中的高级设置。高级设置很少需要改动，内置方法已按实测选好，因此默认隐藏；' +
        '已改动的和被「查找设置」找到的高级设置不论开关都显示，处理程序拒绝某项高级设置时开关自动打开。' +
        '只改变设置表的显示，不改变任何设置值。',
      default_zh: '关；页面打开期间保持所选。',
      when_zh: '要查看或修改高级设置时打开。',
      doc: 'settings',
      type_zh: '开关'
    },

    // ------------------------------------------------------------------ 样品信息 (sample.js)

    // sample.js KINDS, draw() (#sample-kind, #sample-name, the 清除 button), resetForm(),
    // toSpec() (one kind's fields; name trimmed; composition counts of the kind's letters),
    // compInput() (both grids read and write form.composition by letter; AA holds A C G T),
    // S.setSample (store.js: review.sample, S.match = null); target.py compute() (name before the
    // description); report/final.py SPEC_ZH (名称)
    'sample:kind': {
      title_zh: '样品信息：类型、名称与清除',
      what_zh: [
        '「类型」决定如何说明期望的分子：分子式；核酸：序列（5′→3′）；核酸：碱基组成（各残基个数和 PS 连接数）；' +
          '肽段：序列（N→C）；肽段：氨基酸组成；期望质量（只有一个质量）。下方随之换成该类型的栏目；计算和保存只用当前类型的栏目，' +
          '切换类型时已填的内容不清空（核酸和肽段的序列共用一栏文字，碱基组成与氨基酸组成中 A、C、G、T 的个数也共用：' +
          '例如核酸的 A 5 切换后成为丙氨酸 A 5，按肽段计算）。',
        '「名称」可选，例如「主成分」，只用于标识：显示在理论值的说明中，随样品信息保存在审阅文件中，并列在导出的报告和工作簿中，不参与计算和比对。',
        '「清除」清空名称和所填的内容（分子式、序列、碱基或氨基酸个数、其他残基、PS 连接数、期望质量、附加组成、端基定义、文献质量；二硫键数回到 0），' +
          '并移除样品信息和与结果的比对。类型、骨架、「* 的含义」、肽段的末端、质量类型、文献质量类型和比对容差不变；' +
          '5′ 端或 3′ 端选的是自定义端基时回到羟基 OH，选的是磷酸或库中端基时保持。',
        '样品信息只作参照，不改变处理结果：填写后即计算理论值（正在处理数据时等处理结束），处理完成后与结果中的物种比对。'
      ],
      default_zh: '类型为分子式；名称为空。',
      when_zh: '按手头的信息选类型：有序列时选序列，只有组成时选组成，只有一个质量时选期望质量。换一个样品时先点「清除」。',
      doc: 'sample#kinds',
      see: ['sample#theory'],
      type_zh: '选项、文字、按钮',
      value_of: 'sample-kind'
    },

    // sample.js draw() #sample-formula, toSpec() (white space removed); target.py parse_formula
    // (case-sensitive symbols, () [] {} groups, + - and '·', a leading multiplier, isotope labels
    // refused, negative counts refused for this kind, unknown symbols listed)
    'sample:formula': {
      title_zh: '分子式',
      what_zh: [
        '期望分子的元素组成：中性分子，不含加合物和电荷，例如 C10H13N5O4。元素符号区分大小写（Co 是钴，CO 是碳和氧）；可用括号（C2H5(CH2)3OH）；' +
          '几部分可用 +、- 或 · 连接，部分前的数字表示倍数（CuSO4·5H2O、C10H13N5O4-H2O）；空格忽略。',
        '不认识的元素符号报错，并列出支持的元素；同位素标记（如 (13C)）和为负的原子数不接受。由分子式算出单同位素质量、平均质量和同位素分布；分子式没有相关形式。'
      ],
      default_zh: '空（不计算）。',
      when_zh: '知道样品的确切组成，又不按序列描述核酸或肽段时（小分子、整体给出组成的缀合物）。',
      doc: 'sample#formula',
      type_zh: '文字'
    },

    // sample.js draw() #sample-backbone (sequence: '' 自动, dna, rna; composition: dna, rna, sent as
    // backbone || 'dna'), #sample-backbone-auto, compLetters(); oligo_tokens.py _structure (no
    // backbone: T and U an error, U rna, T dna, RNA nucleotides / RNA_ONLY / RNA_ENDS without DNA
    // nucleotides rna; dna with RNA marks, plain letters and no T an error; T on RNA, U on DNA);
    // target.py _token_chain (rna and every unit but spacers in the dna group: an error) and
    // _backbone (forced d(...) on rna: the same error)
    'sample:backbone': {
      title_zh: '骨架',
      what_zh: [
        '核酸的糖：DNA（2′-脱氧核糖，普通字母 A、C、G、T）或 RNA（核糖，普通字母 A、C、G、U）。骨架决定不带糖信息的写法按哪种糖计算：' +
          '单字母 A、C、G、T、U、I，以及 MeC、m5C、m5U、m6A 这类记号；dA、rA、mA、fA 等记号自身已说明糖，骨架不改变它们的计算。',
        '「核酸：序列」可选「自动（按序列）」：普通字母中有 U 时按 RNA，有 T 时按 DNA，T 与 U 同时出现时报错；都没有时，序列中有 RNA 核苷酸（rA 等）、' +
          'RNA 特有的修饰（Ψ、m1Ψ、mo5U）或 RNA 特有的端基（帽结构 Cap0、ARCA、5′-三磷酸）而没有 DNA 核苷酸（dA 等）时按 RNA 并提示，否则按 DNA。',
        '选 DNA 而序列中有 RNA 特有的修饰或端基、普通字母中又没有 T 时报错：请改选 RNA，或把普通字母写成 dA、rA 等明确的记号。' +
          'DNA 中的 U、RNA 中的 T 也报错（请写 dU、dT 或 m5U）；m6A 只有 RNA 形式。' +
          '整条序列都是 DNA 核苷酸（dA、dMeC、d(…) 等；间隔臂不计）而骨架选 RNA 时报错：请改选 DNA 或「自动」。',
        '「核酸：碱基组成」只有 DNA 和 RNA 两项，四个格的字母随之为 A、C、G、T 或 A、C、G、U。'
      ],
      default_zh: '核酸：序列为「自动（按序列）」；核酸：碱基组成为 DNA。',
      when_zh: '序列只用普通字母而没有 T 或 U 可判断时（例如只有 A、C、G），或自动判断与实际不符时，明确选择。',
      doc: 'sample#oligo',
      see: ['sample#oligo-tokens'],
      type_zh: '选项',
      value_of: 'sample-backbone'
    },

    // sample.js endSelect()/fillEndSelect() (OH, phosphate, the library's end groups whose `ends`
    // hold that end, the user's names), endNewBtn() (Mod5/Mod3 via uniqueName, chosen for the end,
    // type smiles, focus on its value), draw() .eg-bound; target.py _end_field and _oligo_ext (an
    // end at the wrong end, the field and the sequence must agree, RNA ends and the backbone);
    // library(): the end groups and their ends
    'sample:ends': {
      title_zh: '末端（5′ 端、3′ 端）',
      what_zh: [
        '核酸两端的基团。羟基 OH：线性寡核苷酸的 5′-OH、3′-OH，不另加组成。磷酸 phosphate：加 HPO3。' +
          '「库中端基」列出可用于这一端的库中端基（如硫代磷酸、5′-二磷酸、5′-三磷酸、帽结构 Cap0、ARCA、5′-DMT、氨基修饰 C6/C12/C7、巯基修饰、5′-己炔基、' +
          '6-FAM、C3 间隔臂末端、生物素、3′-反向 dT；只能用于另一端的不列出）。「自定义端基」列出「端基定义」中已有的名称；选了某个自定义端基时，它的定义行显示在该端下方。',
        '带端基时，「相关形式」中除了缺该端基的产物，还列出该端基的典型杂质（如帽结构未加帽、三磷酸少一个磷酸、氨基上 MMT 未脱或被乙酰化、巯基的 S-S 未还原和二硫键二聚体、' +
          '生物素亚砜、RNA 3′-磷酸的 2′,3′-环磷酸），每项注明来由；名称中有 GalNAc、L96、NAG 或马来酰亚胺（Mal、SMCC）的自定义端基也列出相应杂质。',
        '「新建…」新建一行自定义端基（名称 Mod5 或 Mod3，已有同名时加 _2 等，定义方式为 SMILES）并选为该端，光标移到该行的定义栏。',
        '端基也可以写在序列的开头或末尾（如 Amino-C6 dA dC、/5Phos/dAdC、pACGT）。两处只能写一处，两处都写而不相同时报错。' +
          '帽结构、ARCA 和 5′-三磷酸是 RNA 特有的：骨架为「自动」而普通字母中没有 T、序列中也没有 DNA 核苷酸时，普通字母随之按 RNA 计算；' +
          '骨架为 DNA、序列中有普通字母而其中没有 T 时报错。'
      ],
      default_zh: '5′ 端与 3′ 端都是羟基 OH。',
      when_zh: '分子带末端磷酸、帽结构、氨基或巯基连接臂、生物素等末端修饰，而序列中没有写出时；库中没有的端基用「新建…」定义。',
      doc: 'sample#oligo',
      see: ['sample#end-groups', 'sample#end-impurities'],
      type_zh: '选项、按钮'
    },

    // sample.js LINKAGE, draw() #sample-linkage (#sample-ps-note under star_po), starPo(), toSpec()
    // (linkage_convention sent only as star_po; ps_count then not sent), seqHints()
    // #sample-to-starpo (>= 4 residues, 1-2 '*', >= 2 linkages left PO, no PS count; focus back on
    // the list), useRow(); oligo_tokens.py (convention maps '*'); target.py _compare_reference
    // (its warning names 文献质量: sample.js msgPlace puts it under that field)
    'sample:linkage': {
      title_zh: '* 的含义（连接约定）',
      what_zh: [
        '「核酸：序列」中 * 代表哪种连接。「* = 硫代（PS），未标出的为磷酸二酯（PO）」：多数论文和合成单的写法，A*C*G 有 2 个 PS。' +
          '「* = 磷酸二酯（PO），未标出的为硫代（PS）」：全硫代的寡核苷酸常这样只标出少数 PO 连接，并在表注中说明；此时 A*CGT 有 1 个 PO、2 个 PS，' +
          '「PS 连接数」一栏不显示，PS 数由序列得出。',
        'PS 连接比 PO 多一个 S、少一个 O（约 +16 Da），选错时每个连接都差这么多。软件不按序列猜测，请按来源选择；' +
          '填写了文献质量而差值约为 16 Da 的整数倍时，「文献质量」一栏下方提示检查这一项。',
        '按「* = 硫代」读取、序列中只有 1–2 个 *、其余至少 2 个连接按 PO 计算、又没有填写 PS 连接数时（至少 4 个残基），序列下方提示，' +
          '并有按钮「改为 * = 磷酸二酯（PO）」一键改选。用「从论文表格粘贴」时，表注或表中质量能可靠说明 * 的含义的，使用某行即按表格改过来。',
        '选第二项时，审阅文件和导出的样品信息中记为连接约定 star_po；默认的第一项（star_ps）不另记。'
      ],
      default_zh: '* = 硫代（PS），未标出的为磷酸二酯（PO）（star_ps）。',
      when_zh: '来源（表注、合成单）说明 * 标出的是 PO 连接、其余为 PS 时，选第二项。',
      doc: 'sample#linkage',
      see: ['sample#oligo-paste'],
      type_zh: '选项',
      value_of: 'sample-linkage',
      key: 'linkage_convention'
    },

    // sample.js draw() textarea#sample-sequence (序列 5′→3′), seqInfo(), seqHints() #sample-casehint,
    // renderPreview()/legend()/tokenLine() (chips, PS/PO marks, 记号对照, button.sq-unknown ->
    // defineEnd), renderMessages() (.eg-define); oligo_tokens.py (case-sensitive codes, separators
    // " -_,;", run-together codes, '*' placement, MC_AMBIGUOUS, _LNA_LITERAL, _MOE_LITERAL;
    // _read: two equally preferred readings that differ an error; _run_together_m: AmCmG read as
    // A mC mG with a warning); target.py parse_oligo_sequence (letters, d(...), 5'-/-3' marks,
    // '*' rules), _backbone (d(...) on rna an error)
    'sample:sequence': {
      title_zh: '序列 5′→3′（核酸）',
      what_zh: [
        '按 5′→3′ 填写，两种写法自动识别。单字母写法：A*C*G*T、5\'-ACGT-3\'、d(ACGT)；字母不区分大小写，空格、- 和 _ 忽略，' +
          '字母代表的糖由「骨架」决定（d(…) 为 DNA；骨架选 RNA 时报错）。记号写法：每个核苷酸一个记号，区分大小写（只差大小写时提示正确写法），' +
          '可用空格、-、_、逗号或分号分开，也可连写（dAdCdG）：连写能分成两种不同的记号、又无法确定用哪一种时报错，请用空格分开。' +
          '\'m\' 可属于前后两个核苷酸时（AmCmG 可读作 A mC mG 或 Am Cm G）不因此报错，而是按前一种读取并提示：两种读法组成相同，' +
          '但缺一个核苷酸的相关产物（n-1）不同，指后一种时请用空格分开（Am Cm G）或写成 oA、2\'-OMe-A 等明确的记号。',
        '记号的前缀说明糖：d 为 DNA（dA），r 为 RNA（rA），m 或 o 为 2′-OMe（mA、oA），f 为 2′-F（fA），e 为 2′-MOE（eA、e5mC），+ 或 l 为 LNA（+A、+MeC），' +
          'cEt- 为 cEt（cEt-A）；也可写 2\'-OMe-A、A(2\'-OMe) 等。dMeC、d5mC 为 5-甲基-dC；Ψ、m1Ψ、mo5U 为 RNA 碱基修饰；SpC3、Sp18 等为间隔臂（计入链长）；' +
          '合成单的 /…/ 代码（/5Phos/、/iMe-dC/、/3InvdT/ 等）可直接用。用后缀表示修饰的写法（Ae、mCe、Af）还不支持，会报错。',
        '* 写在两个核苷酸之间，表示一个连接（PS 还是 PO 见「* 的含义」）；不能写在第一个核苷酸之前或最后一个之后，不能连写两个，' +
          '也不能写在端基与核苷酸之间。序列开头或末尾可写端基：库中端基的名称或代码，或在「端基定义」中定义的名称。',
        'mC 在其余核苷酸都是 DNA 时有两种可能（2′-OMe-C 或 5-甲基-dC），报错：请写 oC 或 2\'-OMe-C，或 dMeC；与 2′-OMe、RNA 等其他核苷酸同在时按 2′-OMe-C 读取。' +
          '+C 按未甲基化的 LNA C、eC 和 eU 按未甲基化的碱基计算，并提示（是否应为 +MeC、eMeC、eT）。单字母中大小写混用时（如 siRNA 中小写表示 2′-OMe），' +
          '序列下方提示：修饰核苷酸请写成记号。',
        '序列下方给出链长和 PS、PO 连接数，以及软件的读法：每个残基一格，其间标出 PS 或 PO，两端标出端基；「记号对照」列出每种记号的读法、残基组成和个数。' +
          '不认识的记号标出；位于两端的可以点击，或点「定义端基 \'…\'…」，在「端基定义」中为它新建一行。',
        '「相关形式」中，5′ 端为游离 OH 时另列出「5′ 端少一个核苷酸且已乙酰封端」：合成是 3′→5′ 延长的，偶联失败的链被封端（capping）后 5′-OH 带乙酰基。' +
          '5′ 端有磷酸、帽结构或其他端基时不列出这一条（端基是合成后加上的，带端基的 n-1 不是被封端的失败序列）。'
      ],
      default_zh: '空（不计算）。',
      when_zh: '知道核酸序列时填写；从论文或合成单复制的序列可直接粘贴，再核对下方的读法。',
      doc: 'sample#oligo-tokens',
      see: ['sample#oligo', 'sample#linkage', 'sample#end-groups'],
      type_zh: '文字'
    },

    // sample.js draw() #sample-ps (oligo_sequence under star_ps), psGiven(), toSpec() (sent when
    // filled); target.py _oligo_legacy / _token_chain (the '*' count wins; 0 beside '*' ignored with
    // a warning; another count an error; more than n-1 an error; positions unknown without '*'
    // unless 0 or n-1: no n-1 products)
    'sample:ps': {
      title_zh: 'PS 连接数',
      what_zh: [
        '「核酸：序列」中硫代磷酸酯（PS）连接的个数：每个 PS 连接把一个非桥连的 O 换成 S（约 +16 Da）。序列没有用 * 标出硫代位置时在这里填写：' +
          '质量按个数计算，但 PS 的位置未知，5′ 端或 3′ 端少一个核苷酸的产物（n-1）无法确定含几个 PS，不列出（全部连接都是 PS 时除外）。',
        '留空时按序列中 * 的个数计算。序列中有 * 时，所填个数须与 * 的个数相同，否则报错；填 0 时不采用，按 * 计数并提示。个数不能超过连接数（残基数 − 1）。',
        '只在「* 的含义」为「* = 硫代（PS）」时有这一栏；改为「* = 磷酸二酯（PO）」时 PS 数由序列得出，这一栏换成一句说明。'
      ],
      default_zh: '空：按序列中的 * 计数。',
      when_zh: '来源只给出序列和 PS 个数（或「全硫代」），没有逐个标出 * 时填写。',
      doc: 'sample#oligo',
      see: ['sample#linkage', 'sample#related-forms'],
      type_zh: '整数',
      range_zh: '0 – 连接数（残基数 − 1）'
    },

    // sample.js draw() oligo_composition: #sample-bases (compInput per compLetters()) with
    // #sample-ps (0 when empty), toSpec() (counts > 0, backbone || 'dna', ps_count); target.py
    // oligo_formula (residues - HPO3 + H2O, S for O per PS, ends), ps > n-1 an error; related
    // forms of a composition (no n-1)
    'sample:composition': {
      title_zh: '碱基组成（碱基数与 PS 连接数）',
      what_zh: [
        '「核酸：碱基组成」：只知道组成、不知道序列时，填写四种普通核苷酸各自的个数和 PS 连接数。格中的字母随「骨架」而定：' +
          'DNA 为 A、C、G、T（脱氧核苷酸），RNA 为 A、C、G、U（核糖核苷酸）。空格计为 0；其他残基填在「其他残基」中。',
        '组成按线性寡核苷酸计算：各残基之和 − HPO3 + H2O，每个 PS 连接把一个 O 换成 S，两端按「5′ 端」「3′ 端」加上端基。' +
          'PS 的位置未知，因此不列出 n-1 等要按序列才能确定的相关形式。',
        'PS：PS 连接的个数，不能超过残基数（含其他残基）− 1。'
      ],
      default_zh: '各格为空（0）；PS 为 0。',
      when_zh: '只有碱基组成时用这种类型；有序列时用「核酸：序列」。',
      doc: 'sample#oligo',
      see: ['sample#related-forms'],
      type_zh: '整数',
      range_zh: '各格 ≥ 0；PS 为 0 – 残基数 − 1'
    },

    // sample.js draw() #sample-comp-other, otherResidues() (code and count, ':' '=' or a space
    // between, items split by space , ; 、), toSpec() (added to the four boxes; text that does not
    // split goes to the engine as it is), fromSpec(); target.py _code_composition (MC_AMBIGUOUS,
    // U on DNA, T on RNA)
    'sample:comp-other': {
      title_zh: '其他残基',
      what_zh: [
        '「核酸：碱基组成」中四个格以外的残基：修饰核苷酸、间隔臂等，写记号和个数，例如 dMeC 4, mA 2。记号与个数之间可用空格、: 或 =，' +
          '各项之间用空格、逗号、分号或顿号分开；记号以数字结尾时（如 Sp18），个数前加 : 或空格（Sp18:2）。记号与「序列」中的相同，区分大小写；' +
          '同一记号写两次时个数相加，写了格中的字母时也加到该格的个数上。',
        '组成中有 mC 而其余都是 DNA 残基时报错（2′-OMe-C 与 5-甲基-dC 无法区分）：请写 oC 或 dMeC。骨架为 DNA 时不能有 U，为 RNA 时不能有 T。'
      ],
      default_zh: '空。',
      when_zh: '组成中有修饰核苷酸或间隔臂时填写。',
      doc: 'sample#oligo',
      see: ['sample#oligo-tokens'],
      type_zh: '文字'
    },

    // sample.js END_TYPES, egRow() (name, type, value, mass kind, 删除, hint, the engine's reading
    // under the row: defText), rename()/builtinName()/badNameNote(), removeRow() (an end using the
    // name goes back to OH), #sample-eg-add, endGroupsSpec() (rows without a name and repeated
    // names not sent); target.py _end_group_defs (20 at most, name pattern, builtin and residue
    // names, library override warning, one field, mass within 1e5 Da, unused errors as warnings),
    // _evaluate_end_def; smiles.end_group (one '*', O-O warning, charges, '.' parts)
    'sample:endgroups': {
      title_zh: '端基定义（自定义端基）',
      what_zh: [
        '为库中没有的端基（如 GalNAc 偶联物）起一个名称并说明其组成；这个名称可写在序列的开头或末尾，或在「5′ 端」「3′ 端」中选择。' +
          '每行：名称、定义方式、定义；「删除」删去这一行（某一端正在用它时，该端回到 OH）。行下给出软件算出的净增组成和质量（单同位素、平均），' +
          '或错误所在；定义了却没有用到时注明。',
        '定义方式（只填一项）：SMILES——端基的结构，恰好一个 *，* 代表寡核苷酸末端的氧，端基取代该羟基上的 H，例如 5′-氨基 C6 为 *P(=O)(O)OCCCCCCN；' +
          '* 直接连在 O 上时提示可能多写了一个氧；带电荷的结构按中性计算（每个电荷加减一个 H）并提示，用 . 分开的反离子不计入。' +
          'R 的分子式——取代末端 OH 上 H 的基团 R（R–O–寡核苷酸），例如 C6H15NO3P，净增为 R − H。' +
          '净增组成——端基使分子增加的组成（相对于末端为 OH），可写以 - 开头的部分表示减去，例如磷酸为 HO3P。' +
          '库中端基——库中的名称、别名或合成单代码（amino_c6、Amino-C6、5AmMC6）。' +
          '只给质量——端基使分子增加的质量（Da，绝对值不超过 100000）及其类型（平均或单同位素）：结果只有这一种质量，没有分子式和同位素分布。',
        '名称以字母开头，最多 40 个字符，可含字母、数字和 _ + . ( ) -；不能重名（不区分大小写），不能用内置端基的写法（OH、phosphate、p；页面不接受这样的改名并说明），' +
          '也不能与库中的残基记号相同或能读成序列。与库中端基同名时按这里的定义计算并提示。最多 20 条；有误的定义只在用到时报错，未用到时只提示。'
      ],
      default_zh: '没有定义；新行的定义方式为 SMILES。',
      when_zh: '序列或末端中有库中没有的端基、偶联物或连接臂时。有结构时宜用 SMILES（结果才有分子式和同位素分布），只知道质量时用「只给质量」。' +
        '名称中写出 GalNAc（三价的写 L96、GalNAc3 或 NAG37 等）或 Mal、Maleimide、SMCC 时，相关形式中列出这类偶联物的典型杂质。',
      doc: 'sample#end-groups',
      see: ['sample#oligo-paste', 'sample#end-impurities'],
      type_zh: '列表（名称、定义方式、定义）'
    },

    // sample.js useRow() (row.implied from pairRow() or the row's implied_net), egRow() (the
    // button while the row is a mass or has no value: type mass, value toFixed(2), its kind,
    // implied_used), refCell() (a mass from that row's own paper mass: no independent check)
    'sample:eg-implied': {
      title_zh: '采用表中推得的质量',
      what_zh: [
        '用「从论文表格粘贴」使用了一行、而该行序列中有一个未定义的端基名称时，该名称的定义行中出现这个按钮，写明推得的质量、质量类型和推得时 * 的读法。' +
          '点它，这一行改为「只给质量」，填入推得的质量（保留两位小数）和类型，之后可照常修改。定义已填写、又不是「只给质量」时不出现。',
        '来源写在按钮旁：表中另有一行与它只差这个名称时（如含与不含 GalNAc 的两行），用两行质量之差，不依赖序列其余部分的计算；' +
          '否则用这一行的质量减去其余部分的计算值，这依赖当时 * 的读法，而且采用后这一行「文献质量」的比较不再是独立的检验（差值必然接近 0），' +
          '理论值处会写明，不再显示「相符」。',
        '只给质量的端基没有分子式：结果只有这一种质量，没有元素组成和同位素分布。'
      ],
      action: true,
      when_zh: '文献没有给出端基结构，只给出含端基的分子质量时；有结构时宜用 SMILES 定义。',
      doc: 'sample#oligo-paste',
      see: ['sample#end-groups'],
      type_zh: '按钮'
    },

    // sample.js pasteBox() (#sample-paste-text, #sample-paste-parse; open state and text kept while
    // the page is open, not saved), parsePaste(), renderPaste() (row colour: average max(0.5 Da,
    // 50 ppm), mono max(0.05 Da, 10 ppm); skipped lines; 读取说明), useRow(); oligo_table.py rows
    // (MAX_TABLE_ROWS 200, MAX_TABLE_LINES 1000, MAX_TABLE_TEXT 200000)
    'sample:paste': {
      title_zh: '从论文表格粘贴',
      what_zh: [
        '「核酸：序列」下方的粘贴框：把论文或补充材料表格中的若干行（名称、序列、质量）连同表头和表注粘贴进来，点「读取表格行」。' +
          '每行列出行号、名称、序列、表中质量、计算值和「计算 − 表中」之差，在容差内（平均质量 0.5 Da 与 50 ppm 中较大者，单同位素质量 0.05 Da 与 10 ppm 中较大者）' +
          '与超出时标色不同。序列中有未定义端基名称的行写出「缺 \'…\'」和推得的质量，有误的行写出错误；没有作为序列行读取的行列在表下。' +
          '一次最多读取 200 行序列（只看前 1000 个非空行，超过 200,000 个字符时不读取）。',
        '读取按上方的骨架和已有的端基定义进行；改了它们后，再点一次「读取表格行」重新计算。粘贴框的内容只在页面打开期间保留，不随样品信息保存。',
        '「使用此行」把这一行填到上方：类型改为「核酸：序列」，填入名称和序列，表中质量填入「文献质量」（类型同表中质量），PS 连接数清空，' +
          '5′ 端和 3′ 端回到 OH（表中序列已写出端基）；表格可靠地说明了 * 的含义时「* 的含义」随之改过来，否则保留并提示核对；' +
          '缺定义的名称在「端基定义」中新建一行。框中的提示说明改了什么；之后改动序列，这一行不再标为「已填入」。'
      ],
      default_zh: '收起，框中为空。',
      when_zh: '序列来自论文的表格、尤其是表中给出了质量时：读取后核对「计算 − 表中」，再使用要的那一行。只有一条序列时也可直接粘贴到「序列 5′→3′」中。',
      doc: 'sample#oligo-paste',
      see: ['sample#linkage', 'sample#end-groups'],
      type_zh: '文字、按钮'
    },

    // sample.js pasteBox() #sample-paste-convsel ('' auto, star_ps, star_po), #sample-paste-kind
    // ('' auto, average, mono), both re-read a table already read; parsePaste() (auto: read with
    // the form's convention, again with detectConvention()'s when the table shows the other),
    // convNote(), renderPaste() kind note, useRow(); oligo_table.py (footnote convention_hint,
    // convention_check by row masses, header _AVG / _MONO words)
    'sample:paste-reading': {
      title_zh: '表中 * 的含义与质量类型',
      what_zh: [
        '读取粘贴的表格时，* 按哪种连接、表中质量按哪种类型与计算值比较。改选后，已读取的表格立即重新读取。',
        '「表中 * 的含义」为「自动」时：表注写明了 * 的含义（如「* PO linkage」），或表中有行的质量只在一种含义下与计算值相符、又没有相反的迹象时，按表格读取' +
          '（与上方「* 的含义」不同时改用表格的含义重新读取）；否则按上方「* 的含义」读取并提示核对。读取结果上方写明用了哪一种及其依据。' +
          '选定一种时总按所选读取，表注或表中质量说法不同时注明。',
        '「表中质量」为「自动」时：表头中有 avg、average、MW、molecular weight、平均、分子量时按平均质量，有 mono、monoisotopic、exact、单同位素、精确质量时按单同位素质量，' +
          '都没有时按平均质量并提示。',
        '使用某行时，「* 的含义」改为所选或表格说明的含义（为「自动」而表格说明不了时保留上方的选择），文献质量的类型随这一行质量的类型。'
      ],
      default_zh: '两项都是「自动」。',
      when_zh: '自动判断的依据不对，或表格没有表注和表头时，按来源指定。',
      doc: 'sample#oligo-paste',
      see: ['sample#linkage'],
      type_zh: '选项'
    },

    // sample.js draw() #sample-nterm (H, acetyl), #sample-cterm (OH, amide), toSpec(); target.py
    // _peptide (the notation's termini win over the defaults H and OH, another choice that differs
    // is an error), peptide_composition_formula (_ACETYL, NH3 for H2O)
    'sample:peptide-ends': {
      title_zh: '末端（N 端、C 端）',
      what_zh: [
        '肽段两端的形式。N 端：游离 H（游离氨基）或乙酰化 acetyl（加 C2H2O）。C 端：游离酸 OH（游离羧基）或酰胺 amide（−OH 换为 −NH2，约 −0.984 Da）。',
        '「肽段：序列」中写成 H-…-OH、Ac-…-NH2 时末端按写法读取：这里为默认值（H、OH）时以写法为准；选了别的值而与写法不同时报错。'
      ],
      default_zh: 'N 端为游离 H，C 端为游离酸 OH。',
      when_zh: '肽段 N 端乙酰化或 C 端酰胺化，而序列中没有写出时。',
      doc: 'sample#peptide',
      type_zh: '选项'
    },

    // sample.js draw() #sample-ss, toSpec() (Number or 0); target.py _peptide (2 Cys per bond,
    // else an error), peptide_composition_formula (H2 per bond)
    'sample:disulfides': {
      title_zh: '二硫键',
      what_zh: '肽段中二硫键的个数。每个二硫键由两个半胱氨酸（C）形成，组成减去 H2（约 −2.016 Da）。所需的半胱氨酸多于序列或组成中的个数时报错。',
      default_zh: '0。',
      when_zh: '肽段中的半胱氨酸以二硫键（氧化）形式存在时填写。',
      doc: 'sample#peptide',
      type_zh: '整数',
      range_zh: '0 – 半胱氨酸个数的一半'
    },

    // sample.js draw() k === 'protein': .ch-field #sample-chains, chainRow() per chain,
    // #sample-chain-add; toSpec() chainsSpec(); target.py _protein, _chain (each chain's own
    // errors carry its name; copies, glycan_sites)
    'sample:chains': {
      title_zh: '链',
      what_zh: '蛋白由哪几种多肽链组成：每种链一行，给出序列（N→C，单字母或三字母代码）、「份数」（分子中有几条这样的链）和「糖基化位点」（每条链上的 N-糖基化位点数）。整分子的质量为各链之和，再按「二硫键」每个减去 H2，并按位点加上糖型。完整 IgG 填两行：重链 2 份、每份 1 个位点，轻链 2 份；还原后分别测定时，只填该链一行。',
      default_zh: '一行空白的链。',
      when_zh: '样品是单抗、融合蛋白、ADC 或其它多链蛋白时。单链蛋白也可只填一行。',
      doc: 'sample#protein',
      see: ['sample#protein-glycan', 'sample#peptide'],
      type_zh: '每行：名称、序列、份数、位点数'
    },

    // sample.js draw() #sample-glycostate, glycanSelect() #sample-glycan; target.py
    // _glycosylation (state glycosylated | pngase | none), glycan_library.GLYCANS
    'sample:glycan': {
      title_zh: '糖基化与主糖型',
      what_zh: '「糖基化」= 位点上有没有糖：「糖基化」按所选主糖型计入每个位点；「PNGase F 脱糖」按酶切后计算（位点的 Asn 变为 Asp，每个位点 +0.98 Da）；「无糖基」不计糖。「主糖型」= 目标分子每个位点带的糖型，相关形式中的其它糖型都相对它给出。糖型的质量为各单糖残基（脱水形式）之和，例如 G0F = HexNAc4Hex3Fuc1 = +1444.53 Da（单同位素）。',
      default_zh: '糖基化，主糖型 G0F（CHO 表达 IgG 的主要糖型）。',
      when_zh: '样品为糖蛋白时按实际工艺选择；完整质量法测定脱糖样品时选 PNGase F。',
      doc: 'sample#protein-glycan',
      see: ['sample#protein', 'sample#related-forms'],
      type_zh: '选项'
    },

    // sample.js glycanBox() details#sample-glycans (a tick #sample-gl-<id> per lib.glycans entry
    // -> form.glycans, sent as "glycans"); target.py _glycoform_combos, glycan_library
    // .combinations (unordered combinations over the sites, MAX_COMBINATIONS)
    'sample:glycan-list': {
      title_zh: '列出的糖型',
      what_zh: '哪些糖型列入「相关形式」。位点多于一个时，勾选的糖型按位点两两（或多个）组合，例如两个位点给出 G0F/G1F、G1F/G1F 等；MS1 无法区分位点顺序，因此组合不分先后。位点超过 4 个时只列出每个位点糖型相同的组合。组合过多时只列出前 200 组。',
      default_zh: 'G0F、G1F、G2F、G0、G0F−GlcNAc、Man5 与无糖基这几种常见糖型。',
      when_zh: '需要比对唾液酸化、高甘露糖等更多糖型，或只想看少数几种时。',
      doc: 'sample#protein-glycan',
      see: ['sample#protein-glycan'],
      type_zh: '多选'
    },

    // sample.js payloadBox() details#sample-payload: #sample-payload-kind, #sample-payload-value,
    // #sample-payload-masskind, #sample-payload-attach, #sample-maxdar; toSpec() payloadSpec();
    // target.py _payload, _payload_item, match() _dar_summary
    'sample:payload': {
      title_zh: '载荷（ADC）',
      what_zh: '抗体偶联药物上一个载荷的组成：可给出分子式、质量（平均或单同位素），或载荷自身的序列（多肽、寡核苷酸）。「连接方式」决定成键使质量怎样变化：半胱氨酸偶联（链间二硫键还原后的马来酰亚胺加成）每个载荷另加 H；赖氨酸偶联（活化酯成酰胺）每个载荷减去 H2O，此时载荷按羧酸形式给出；「直接按净增组成计」不另加减原子。目标分子为未偶联形式（DAR 0），相关形式中列出 DAR 1 至「最大载荷数」，并与前几种糖型组合。比对后按匹配物种的峰面积加权给出平均载荷数（DAR）与分布。',
      default_zh: '不填 = 不是偶联物；连接方式为半胱氨酸，最大载荷数 8。',
      when_zh: '样品是 ADC，需要 DAR 分布与平均 DAR 时。',
      doc: 'sample#protein-payload',
      see: ['sample#protein', 'sample#compare'],
      type_zh: '分子式、质量或序列'
    },

    // sample.js draw() textarea#sample-sequence (序列 N→C), seqInfo(); target.py
    // _peptide_sequence_text (one-letter codes, U upper case, O only as Pyl, B Z X J refused;
    // three-letter codes; D-/L- prefixes; H-/Ac-, -OH/-NH2; FASTA headers and position numbers
    // standing alone ignored; all-caps text that reads as three-letter codes an error)
    'sample:peptide-sequence': {
      title_zh: '序列 N→C（肽段）',
      what_zh: [
        '按 N 端到 C 端填写。单字母代码不区分大小写（大小写混用时小写按同一种氨基酸计算并提示：D-构型与 L-构型组成相同）；U 为硒代半胱氨酸，须大写；' +
          '吡咯赖氨酸只接受三字母 Pyl；B、Z、X、J 不是确定的氨基酸，报错。',
        '三字母代码用 -、_ 或空格分开（Asp-Arg-Val），或首字母大写连写（AspArgVal）；D-、L- 构型前缀忽略。全为大写、整段又能读作三字母代码的序列（如 ASPARGVAL）有两种读法，报错。',
        '开头的 H-、Ac- 和末尾的 -OH、-NH2 读作末端。空格、-、_、单独成段的位置编号（如 1 DRVYIHPF 8）和以 > 开头的 FASTA 标题行忽略，其他字符报错。序列下方给出氨基酸个数。',
        '「相关形式」按序列列出合成与降解可能产生的产物（计算值，仅供比对）：缺 1 个或多 1 个某残基（缺失的注明该残基在序列中的位置）、' +
          'N 端或 C 端缺 1–3 个残基的截短序列（N 端另列乙酰封端的一组）、Fmoc/tBu 路线各保护基未脱尽（tBu、Boc、Trt、Pbf、Acm 按序列中有的残基列出，N 端 Fmoc）、' +
          'Asp 的天冬酰亚胺与哌啶加成物、N 端 Gln/Glu 的焦谷氨酸、Met 氧化、Trp 氧化成犬尿氨酸、Cys 的 β-消除、二硫键被还原或二聚、C 端酰胺水解、三氟乙酸加合等；' +
          '每条都给出为什么会出现。残基数超过 100 时按重组蛋白处理，只列降解产物，不列固相合成的杂质。',
        '质量相同或相差 50 mDa 以内的两条相关形式会互相标出（如缺 Leu 与缺 Ile 质量相同、脱酰胺与 C 端酰胺水解都是 +0.984），提示 MS1 无法区分，需要二级质谱或色谱分离。'
      ],
      default_zh: '空（不计算）。',
      when_zh: '知道肽段序列时填写；含库中没有的非标准残基时，可用「附加组成」补上组成差。',
      doc: 'sample#peptide',
      type_zh: '文字'
    },

    // sample.js draw() peptide_composition: #sample-aa (compInput per AA, label title = AA3),
    // toSpec() (counts > 0); target.py _peptide, peptide_composition_formula
    'sample:aa-composition': {
      title_zh: '氨基酸组成（氨基酸个数）',
      what_zh: '「肽段：氨基酸组成」：只知道组成时，填写 20 种常见氨基酸各自的个数（格旁为单字母代码，指针停在格上显示三字母代码）。空格计为 0。' +
        '组成按线性肽段计算：各残基之和加 H2O（C 端为酰胺时加 NH3），再按 N 端、C 端和二硫键修正。' +
        '「相关形式」与序列类型列出的相同，但缺 1 个残基不注明位置，也没有截短序列（需要序列才能确定）。',
      default_zh: '各格为空（0）。',
      when_zh: '没有序列、只有组成时用这种类型；有序列时用「肽段：序列」。',
      doc: 'sample#peptide',
      type_zh: '整数',
      range_zh: '各格 ≥ 0'
    },

    // sample.js draw() #sample-mass (number), #sample-masskind (average, mono), toSpec() (not sent
    // when empty); target.py _compute_mass (positive, at most MAX_MASS; one kind; no pattern and
    // no related forms; extra_formula ignored); review.js expected m/z marks for a mass only
    'sample:mass': {
      title_zh: '期望质量与质量类型',
      what_zh: [
        '只知道期望分子的质量时，填写中性分子的质量（Da），并说明是平均质量还是单同位素质量；与结果比对时只用这一种质量。',
        '这种类型没有分子式、同位素分布和相关形式；「审阅」页的质谱图上只在各电荷态处标出预期 m/z。没有附加组成和文献质量两栏。'
      ],
      default_zh: '质量为空（不计算）；类型为平均质量。',
      when_zh: '组成未知、只有质量（例如合成单或文献给出的分子量）时。',
      doc: 'sample#mass',
      see: ['sample#envelope', 'sample#compare'],
      type_zh: '数值、选项',
      unit: 'Da',
      range_zh: '大于 0，不超过 10,000,000'
    },

    // sample.js draw() #sample-conjugates (peptide and nucleic-acid kinds), conjSpec() ([{id,
    // count}]); target.py _conjugates (the library's ids, by compound class), _conjugate_related
    // (not conjugated, one unit short, each group's own impurity); library() conjugate_groups
    // sample.js draw() #sample-synthesis (peptide kinds), schemeHint(); target.py _peptide
    // (synthesis: fmoc | boc | unknown), _peptide_protecting_groups (which groups are listed),
    // _peptide_side_reactions (a reaction only one scheme makes), match() _scheme_guess
    'sample:synthesis': {
      title_zh: '合成工艺',
      what_zh: [
        '固相合成所用的保护基体系。它只决定「相关产物」里列出哪一套保护基残留与哪些工艺特有的副产物，不改变目标分子本身的组成与质量。',
        'Fmoc/tBu：哌啶脱 Fmoc、TFA 裂解，列出 tBu、Trt、Pbf、Fmoc 等残留，以及天冬酰亚胺的哌啶加成物、二苯并富烯加成等哌啶相关副产物。',
        'Boc/Bzl：TFA 脱 Boc、HF 裂解，列出 Bzl、2-Cl-Z、2-Br-Z、Tos、OcHex、4-MeBzl、For、Bom 等残留。',
        '未知（由杂质推测）：两套都列出，比对结果后按命中了哪一套的特有产物给出工艺推测，并在比对结果下方说明依据；两套都能产生的产物（例如 +100.05 的 Boc、与 Bom 同质量的 Mob）不计入依据。推测只基于质量，必要时需二级质谱或与已知工艺的样品对照确认。'
      ],
      default_zh: 'Fmoc/tBu（肽类药物的主流工艺）。',
      when_zh: '样品来自 Boc/Bzl 工艺，或来源不明、希望由杂质特征反推工艺时改选。',
      doc: 'sample#peptide',
      see: ['sample#protecting-groups'],
      type_zh: '选项'
    },

    // sample.js draw() #sample-pg (peptide kinds), optionalGroups(), pgBox(); target.py _peptide
    // (protecting_groups: ids), peptide_library.protecting_groups(scheme, extra)
    'sample:protecting-groups': {
      title_zh: '其它保护基',
      what_zh: [
        '工艺中用到、但不在所选工艺默认列表里的保护基：正交保护（Mtt、Mmt、ivDde、Dde、Alloc、OAll，用于支链修饰或在树脂上成环）、Cys 的 StBu/Mob、主链酰胺保护（Hmb、Dmb）、假脯氨酸，以及较早的 Arg 保护基（Pmc、Mtr）等。',
        '勾选后，该保护基未脱尽的产物按它所保护的残基列入「相关产物」；未勾选的不列出，以免给出工艺里根本没有的质量。'
      ],
      default_zh: '不勾选（只列出所选工艺的默认保护基）。',
      when_zh: '已知合成中使用了正交保护或主链保护，或怀疑某个质量差来自这类基团时。',
      doc: 'sample#protecting-groups',
      see: ['sample#extra'],
      type_zh: '多选'
    },

    'sample:transformations': {
      title_zh: '常见转化产物',
      what_zh: [
        '分子式类型的样品，在「相关产物」中列出小分子药物和中间体最常见的转化产物：+O（氧化、羟基化或 N-氧化）、+2O、−2H、+2H、±H2O、脱甲基、甲酯、脱乙基、乙酯、乙酰化、脱羧、脱卤（Cl/Br/I/F→H）、卤素被羟基取代、多一个卤素，以及硼酸的脱硼和氧化成酚。',
        '只列出分子式允许的产物（例如脱氯要求含 Cl）。与结果比对时，相符的组分命名为「目标分子 +O（…）」这类名称；同一质量差可有几种结构解释，名称只说明质量相符。'
      ],
      default_zh: '勾选。',
      when_zh: '样品是原料药、中间体或其降解样品，想直接看到哪些峰与目标分子的常见转化产物质量相符时。不勾选则只比对目标分子本身。',
      doc: 'sample#transformations',
      see: ['sample#related-forms', 'sample#sm-groups'],
      type_zh: '开关'
    },

    'sample:sm-groups': {
      title_zh: '保护或活化基团',
      what_zh: [
        '目标分子（多为合成中间体）带有的保护或活化基团：Boc、叔丁酯/醚、Cbz、Fmoc、苄基、乙酰基、硅醚（TMS、TES、TBS、TIPS、TBDPS）和硼酸频哪醇酯（Bpin）。',
        '勾选后，脱去或转化该基团的产物（如脱 Boc、Boc 失去叔丁基、脱 TBS、Bpin 水解成硼酸、质子化脱硼、氧化成酚）也列入「相关产物」；未勾选的不列出，以免仅凭质量差给出结构里没有的基团。'
      ],
      default_zh: '不勾选。',
      when_zh: '已知中间体带有这些基团，想核对脱保护或基团转化的产物时。含 B 或 Si 的分子式还需在「小分子」设置的「样品可能含的其它元素」中写上 B、Si，未知峰的分子式候选才会考虑这些元素。',
      doc: 'sample#sm-groups',
      see: ['sample#transformations', 'settings#small-molecule'],
      type_zh: '多选'
    },

    'sample:conjugates': {
      title_zh: '缀合物/连接臂',
      what_zh: [
        '人工合成药用分子上偶联的基团：脂肪酸或脂肪二酸支链、γGlu 与 AEEA（OEG）间隔臂、司美格鲁肽型完整支链、马来酰亚胺己酰基（MC）等连接臂、生物素与 FITC 标记、DOTA/NOTA/DTPA 螯合剂（多肽），以及 GalNAc 配体（核酸）。',
        '每行选一个基团并给出个数（例如 AEEA ×2），其组成按缩合（失水后）的净增量计入目标分子，理论值的说明中注明「缀合 …」。',
        '相关形式中会列出偶联不完全（缺整个基团）、少一个重复单元（个数大于 1 时），以及该基团自身的常见杂质，例如马来酰亚胺环水解开环（+H2O）、生物素亚砜（+O）、GalNAc 上乙酰基未脱尽（+C2H2O）。'
      ],
      default_zh: '空（不带缀合物）。',
      when_zh: '目标是脂肪酸修饰肽、偶联肽、标记肽或 GalNAc-siRNA 等带连接臂的合成分子时。库中没有的基团用「附加组成」直接写分子式。',
      doc: 'sample#conjugates',
      see: ['sample#extra'],
      type_zh: '选项、个数'
    },

    // sample.js draw() #sample-extra (every kind but mass), toSpec() (trimmed, sent when filled);
    // target.py _extra (parse_formula with negative parts), _apply_extra (a negative count or an
    // empty formula is an error), related() from the formula with it
    'sample:extra': {
      title_zh: '附加组成',
      what_zh: [
        '加到计算出的组成上的另一部分：缀合物、保护基，或序列写法表示不了的修饰。写法与分子式相同（区分大小写，可用括号）；以 - 开头的部分减去，例如 C2H4O -H2O。',
        '分子式、核酸和肽段都可填写；理论质量、同位素分布和相关形式都按加上后的组成计算，理论值的说明中注明「另加组成」。加上后某元素的原子数为负或组成为空时报错。'
      ],
      default_zh: '空（不加）。',
      when_zh: '分子带有序列或端基写法表示不了的部分时（例如肽段上的非标准修饰，或整体加上的保护基）。',
      doc: 'sample#extra',
      type_zh: '文字'
    },

    // sample.js draw() #sample-refmass (numberGiven: '1,631.73', '1631,73', '1631.73 Da', '−'),
    // #sample-refkind, toSpec() (every kind but mass), refCell() (tolerance; a mass implied from
    // this row); target.py _reference_spec (positive, at most MAX_MASS), _compare_reference
    // (REFERENCE_TOL; whole PS<->PO steps; the other mass kind; no mass of that kind; these
    // warnings name 文献质量: sample.js msgPlace puts them under the field, refCell only says
    // 相符 / 超出容差)
    'sample:refmass': {
      title_zh: '文献质量',
      what_zh: [
        '论文、补充材料或合成单给出的质量及其类型（平均或单同位素），用来核对所填的序列或组成：理论值中与计算值并列，给出「计算 − 文献」之差（Da 和 ppm），' +
          '在容差内写「相符」，超出时写「超出容差」。这里的容差固定：平均质量 0.5 Da 与 50 ppm 中较大者，单同位素质量 0.05 Da 与 10 ppm 中较大者，与「比对容差」无关。',
        '超出容差时，「文献质量」一栏下方提示可能的原因：核酸相差约 16 Da（一个 S 与 O 之差）的整数倍时，提示检查「* 的含义」；与另一种质量类型的计算值相符时，提示检查质量类型。' +
          '目标没有所选类型的质量时（端基只给出另一种质量）无法比较。端基质量是由这一文献质量推得的（「采用表中推得的质量」，按单行推得）时，比较不是独立的检验，页面注明而不写「相符」。',
        '可写 1631.73、1,631.73、1631,73 或 1631.73 Da；须为正数。用「从论文表格粘贴」使用某行时，自动填入表中质量。文献质量不改变理论值，也不参与与结果的比对。'
      ],
      default_zh: '空（不比较）；类型为平均质量。',
      when_zh: '来源给出了分子质量时填写，以发现序列、* 的含义、端基或质量类型上的输入错误。',
      doc: 'sample#reference-mass',
      see: ['sample#linkage'],
      type_zh: '数值、选项',
      unit: 'Da',
      range_zh: '大于 0，不超过 10,000,000'
    },

    // sample.js draw() #sample-tol ('' = default; > 0 used), #sample-tolunit (Da, ppm), matchSoon()
    // -> match() (tolDa / tolPpm), S.sampleTolerance -> export.js currentOptions (final results and
    // reports); not in toSpec (not saved); target.py match() (mono 20 ppm, average max(0.5 Da,
    // 50 ppm); a given value replaces both: max(tol_da, tol_ppm x mass))
    'sample:tol': {
      title_zh: '比对容差',
      what_zh: [
        '样品信息的理论值（及其相关形式）与结果中各物种的质量相差多少以内算相符。留空用程序默认值：单同位素质量 20 ppm，平均质量 0.5 Da 与 50 ppm 中较大者。' +
          '填一个正数并选单位（Da 或 ppm）时，单同位素质量和平均质量都用这一个值。',
        '改动后即重新比对（处理完成后）；「报告与导出」页的最终结果和报告也用这个容差。容差不随审阅文件保存，重新打开页面时回到默认。',
        '比对只标出质量相符的物种，不是鉴定，也不改变处理结果。'
      ],
      default_zh: '空：程序默认值（单同位素 20 ppm；平均 0.5 Da 与 50 ppm 中较大者）。',
      when_zh: '仪器的质量准确度明显好于或差于默认值，或要放宽到能找到质量相近的物种时。',
      doc: 'sample#compare',
      type_zh: '数值、选项',
      unit: 'Da 或 ppm',
      range_zh: '大于 0；空或 0 时用默认值'
    },

    // ------------------------------------------------------------------ 结果 (results.js, filters.js)

    // results.js basisControl -> S.setBasis; S.rows/S.columns by basis; export.js
    // currentOptions passes S.basis to the final results and reports; store.js resets S.basis
    'basis-switch': {
      title_zh: '含量基准',
      what_zh: [
        '切换物种表的主百分比：「基本形式」为各物种基础形式（不含加合物）的面积占比；' +
          '「全部形式（合并）」为把识别出的加合物形式并入其物种后的占比（防护规则排除的形式除外）。',
        '切换不重新处理。「审阅」页列表的百分比，以及「报告与导出」页的最终结果和报告，也按所选基准作为主要计量基准。' +
          '所选与处理时不同时，旁边标出「与处理时不同，仅显示」。'
      ],
      default_zh: '处理时的基准：方法设置「合并加合物形式」关闭时为基本形式，开启时为全部形式；每次处理后回到处理时的基准。',
      when_zh: '想把加合物形式计入其物种的含量时选全部形式；与只按基础形式计算的结果比较时选基本形式。',
      doc: 'review#basis',
      see: ['settings#merge-adduct-forms'],
      type_zh: '选项'
    },

    // results.js columnPicker / DEFAULT_HIDDEN / COLS_KEY; drawTable header click sorts
    'col-picker': {
      title_zh: '列',
      what_zh: [
        '选择物种表显示哪些列：勾选显示，取消勾选隐藏；「恢复默认」恢复默认的隐藏列。审阅、编号和判别意见三列始终显示。',
        '单击列标题按该列排序，再点一次反向，第三次取消排序；「审阅」页的物种列表跟随这一排序。鼠标停在列标题上可看到英文原名。',
        '只改变表格的显示，导出的文件不受影响。所选的列记在本机浏览器中。'
      ],
      default_zh: '面积（基础形式）、面积（全部形式）、面积（合并）三列隐藏，其余显示。',
      when_zh: '需要面积列，或屏幕较窄、想少显示几列时。',
      doc: 'review#results-page',
      type_zh: '多选'
    },

    // filters.js apply(): text vs name, '#id', id, annotation, comment, species name; a number
    // also matches a mass within max(1 Da, 20 ppm) or the id; store.js keeps the filters but
    // the text
    'flt-text': {
      title_zh: '搜索',
      what_zh: '在物种表和「审阅」页的物种列表中，只保留名称、编号（#编号）、注释、审阅备注或物种名中含有所输入文字的物种（不分大小写）。' +
        '输入一个数（可带 #）时，还保留主质量、单同位素质量或平均质量与它相差不超过 1 Da 或 20 ppm（取较大者）的物种，以及编号等于它的物种。' +
        '只改变显示，不重新处理，也不影响导出。',
      default_zh: '空：不按文字筛选。搜索的文字不保存，重新打开页面后为空。',
      when_zh: '按质量、名称或编号找某个物种时。',
      doc: 'review#filters',
      type_zh: '文本'
    },

    // filters.js apply(): primaryPct(row) >= minPct (basis shown); form rows follow their species
    'flt-minPct': {
      title_zh: '含量 ≥',
      what_zh: '只保留主百分比（按当前「含量基准」）不低于此值的物种；没有百分比的物种不显示。列在物种下方的加合物形式行随其物种显示或隐藏。' +
        '作用于物种表和「审阅」页的物种列表；只改变显示，不重新处理，也不影响导出。',
      default_zh: '空：不按含量筛选。设定的值记在本机浏览器中，下次打开页面时沿用。',
      when_zh: '物种很多时只看主要组分；审阅前清空，以免漏看小组分。',
      doc: 'review#filters',
      type_zh: '数值',
      unit: '%',
      value_of: 'flt-minPct'
    },

    // filters.js apply(): rtMin <= row.rt <= rtMax, each bound only where given
    'flt-rt': {
      title_zh: 'RT 起–止',
      what_zh: '只保留保留时间（物种表的 RT 列）在起点和终点之间的物种，两端都包括在内；只填一端时只按这一端筛选，设了任一端时没有保留时间的物种不显示。' +
        '作用于物种表和「审阅」页的物种列表；只改变显示，不重新处理，也不影响导出。',
      default_zh: '两端都空：不按保留时间筛选。设定的值记在本机浏览器中，下次打开页面时沿用。',
      when_zh: '只看某一段洗脱时间内的物种时。',
      doc: 'review#filters',
      type_zh: '数值（起、止）',
      unit: 'min'
    },

    // filters.js apply(): massMin <= row.mass <= massMax, each bound only where given
    'flt-mass': {
      title_zh: '质量 起–止',
      what_zh: '只保留主质量在起点和终点之间的物种，两端都包括在内；只填一端时只按这一端筛选。' +
        '作用于物种表和「审阅」页的物种列表；只改变显示，不重新处理，也不影响导出。',
      default_zh: '两端都空：不按质量筛选。设定的值记在本机浏览器中，下次打开页面时沿用。',
      when_zh: '只看某个质量范围（例如主成分附近的截短物和加合物）时。',
      doc: 'review#filters',
      type_zh: '数值（起、止）',
      unit: 'Da'
    },

    // filters.js draw(): shown when the result holds both polarities (or one is chosen);
    // apply(): species polarity > 0 / < 0
    'flt-polarity': {
      title_zh: '极性（筛选）',
      what_zh: '只保留正离子或负离子的物种。结果中两种极性都有物种（或已选了一种极性）时才显示这一项。' +
        '作用于物种表和「审阅」页的物种列表；只改变显示，不重新处理，也不影响导出。',
      default_zh: '全部。所选记在本机浏览器中，下次打开页面时沿用。',
      when_zh: '正、负离子一起处理时分开查看。',
      doc: 'review#filters',
      see: ['input#polarity'],
      type_zh: '选项',
      value_of: 'flt-polarity'
    },

    // filters.js apply(): level 'warn' keeps warn or problem, 'problem' keeps problem; levelOf
    // takes the row's own judgements on the basis shown; updateCounts writes the counts
    'flt-level': {
      title_zh: '判别（筛选）',
      what_zh: '按软件判别意见的级别筛选：「需关注及问题」保留最高级别为需关注或问题的物种，「仅问题」只保留最高级别为问题的物种；括号中是各级别的物种数。' +
        '级别取物种自己的判别意见。作用于物种表和「审阅」页的物种列表；只改变显示，不重新处理，也不影响导出。',
      default_zh: '全部。所选记在本机浏览器中，下次打开页面时沿用。',
      when_zh: '先审阅软件认为需要核对的物种时。',
      doc: 'review#filters',
      see: ['judgements'],
      type_zh: '选项',
      value_of: 'flt-level'
    },

    // filters.js apply(): verdict 'none' keeps species without a verdict, else that verdict
    'flt-verdict': {
      title_zh: '审阅（筛选）',
      what_zh: '按人工结论筛选：未审阅（尚无结论）、确认、否决、存疑；括号中是各类的物种数。「审阅」页的「只看未审」改的也是这一项。' +
        '作用于物种表和「审阅」页的物种列表；只改变显示，不重新处理，也不影响导出。',
      default_zh: '全部。所选记在本机浏览器中，下次打开页面时沿用。',
      when_zh: '找出还没有结论的物种，或复核已否决、存疑的物种时。',
      doc: 'review#filters',
      see: ['review#verdicts'],
      type_zh: '选项',
      value_of: 'flt-verdict'
    },

    // results.js coveragePanel(): bundle.spectrum_coverage (features/coverage.py), display only
    'coverage': {
      title_zh: '谱图解释率',
      what_zh: [
        '已报告物种的包络解释了各区域加和谱中多少信号（高于 10 倍噪声的部分），整次运行按各区域的信号加权；「剔除读数」是其中由拟合后又剔除的读数（谐波、多聚体等）解释的比例。',
        '下表列出每个区域最强的未解释信号：m/z、占该区域信号的比例、电荷（同位素分开时由同位素间距读出，分不开时由同一质量的电荷态系列读出）、由电荷得到的质量、该处已被拟合解释的比例，以及最接近的已报告物种和质量差。点物种编号可选中该物种。',
        '类别：「无对应物种」读出了质量且与本区域已报告的物种都不同，可能是漏检的物种；「未读出电荷」是孤立的峰；「在已拟合包络上」是拟合留下的残差；「已报告物种」是某个已报告物种没有拟合到的部分（很强时它的含量可能偏低）。'
      ],
      default_zh: '默认折叠；展开与否记在本机浏览器中。处理设置「谱图解释率」关闭时不显示。',
      when_zh: '怀疑漏检杂质、或想知道这次反卷积有多完整时查看；「无对应物种」的信号应在谱图上核对。',
      doc: 'settings#coverage',
      see: ['judgements#run-coverage', 'judgements#run-unreported-signals'],
      type_zh: '表'
    },

    // filters.js apply(): insource 'only' keeps species with the judgement INSOURCE_CANDIDATE,
    // 'hide' drops them; the select is drawn only when the result has such a species
    'flt-insource': {
      title_zh: '源内碎片（筛选）',
      what_zh: '按“可能是源内碎片”的判别意见筛选：「只看候选」只保留与强得多的物种共洗脱的较低质量，「隐藏候选」不显示它们；括号中是物种数。' +
        '候选只是标记，仅凭洗脱无法与共洗脱的杂质区分。作用于物种表和「审阅」页的物种列表；只改变显示，不重新处理，也不影响导出。' +
        '结果中有候选时才显示此项。',
      default_zh: '全部。所选记在本机浏览器中，下次打开页面时沿用。',
      when_zh: '集中核对源内碎片候选（可接着用「批量判定」一次设定结论），或审阅其他物种时把它们隐藏。',
      doc: 'review#filters',
      see: ['judgements#insource-candidate', 'settings#insource'],
      type_zh: '选项',
      value_of: 'flt-insource'
    },

    // filters.js batchDialog(): store.js S.batchDecide over the species rows apply() shows;
    // skips species with a verdict unless unticked; the toast's 「撤销」 restores them
    'flt-batch': {
      title_zh: '批量判定',
      what_zh: '对当前筛选出的全部物种（不含加合物形式行）一次设定人工结论（确认、否决、存疑或清除）和/或「计入总量」（计入、不计入，或清除设定、按结论）。' +
        '默认跳过已有结论的物种。应用后提示中有「撤销」，可把这些物种恢复原样；之后也可以逐个物种再改。结论写入审阅，随审阅文件保存。',
      default_zh: '人工结论和计入总量都为「不改」，勾选「跳过已有结论的物种」。',
      when_zh: '先用筛选选出一批同类物种（例如「源内碎片」设为「只看候选」并逐个看过曲线后），再一次给出结论。',
      doc: 'review#batch',
      see: ['review#verdicts', 'review#include-in-total'],
      type_zh: '按钮'
    },

    // filters.js apply(): form rows dropped when hideForms
    'flt-hideForms': {
      title_zh: '隐藏加合物形式行',
      what_zh: '不显示列在物种下方的加合物形式子行（编号带括号的行）；物种行本身照常显示。只改变物种表的显示，不重新处理，也不影响导出。',
      default_zh: '关：显示加合物形式行。所选记在本机浏览器中，下次打开页面时沿用。',
      when_zh: '只看物种、不看各物种的加合物形式时打开。',
      doc: 'review#filters',
      type_zh: '开关'
    },

    // filters.js apply(): onlyTarget keeps species in S.match.matches; updateCounts disables
    // the switch while there is no match result
    'flt-onlyTarget': {
      title_zh: '只看与样品相符',
      what_zh: '只保留与「样品信息」理论值相符的物种。先在「处理」页填写样品信息并得到比对结果，开关才可用。' +
        '作用于物种表和「审阅」页的物种列表；只改变显示，不重新处理，也不影响导出。',
      default_zh: '关。所选记在本机浏览器中，下次打开页面时沿用。',
      when_zh: '只核对目标物种及其相关形式时。',
      doc: 'review#filters',
      see: ['sample#compare'],
      type_zh: '开关'
    },

    // filters.js apply(): verdict 'rejected' dropped when hideRejected
    'flt-hideRejected': {
      title_zh: '隐藏已否决',
      what_zh: '不显示人工结论为「否决」的物种及其加合物形式行。只改变物种表和「审阅」页列表的显示；否决的物种是否计入总量仍按「计入总量」的规则。',
      default_zh: '关。所选记在本机浏览器中，下次打开页面时沿用。',
      when_zh: '审阅中途只看仍需判断的物种时。',
      doc: 'review#filters',
      see: ['review#include-in-total'],
      type_zh: '开关'
    },

    // ------------------------------------------------------------------ 审阅 (results.js, review.js)

    // results.js drawList: #rl-unreviewed sets S.filters.verdict to 'none' or 'all'; store.js
    // setFilters keeps the filters (all but the search text) in storage
    'rl-unreviewed': {
      title_zh: '只看未审',
      what_zh: '打开时把筛选条中的「审阅」设为「未审阅」：左侧的物种列表和「结果」页的物种表都只列出尚未给出结论的物种；' +
        '给出结论的物种随即离开列表。关闭时把「审阅」筛选设回「全部」。只改变显示。',
      default_zh: '关。它跟随「结果」页筛选条中的「审阅」筛选：那里选了「未审阅」时它也是开的，所选记在本机浏览器中，下次打开页面时沿用。',
      when_zh: '逐个审阅时，配合「给出结论后跳到下一个未审物种」使用。',
      doc: 'review#review-page',
      see: ['review#filters'],
      type_zh: '开关'
    },

    // results.js drawPanel: #review-heatmap emits heatmap:show {species_id, kind}; shell.js
    // switches tab; heatmap.js focus(): RT window, all states' m/z (m/z map) or mass +-10 %
    'review-heatmap': {
      title_zh: '在二维图中查看',
      what_zh: [
        '转到「二维图」页，放大到当前物种并选中它。旁边的选择框决定图类型。',
        'm/z × 时间：放大到物种的保留时间窗口和全部电荷态的 m/z 范围，可看到各电荷态在原始数据中的位置，以及附近的其他物种、加合物和背景离子。' +
          '中性质量 × 时间：放大到物种质量 ±10% 的范围。二维图只是显示辅助，不改变结果。'
      ],
      default_zh: '图类型为 m/z × 时间；所选类型在页面打开期间保持。',
      when_zh: '想看物种附近的其他离子、加合物或背景，或核对电荷态在原始数据中的位置时。',
      doc: 'review#heatmap',
      see: ['heatmap#kinds'],
      value_of: 'review-heatmap-kind'
    },

    // results.js verdictButtons / decide -> S.setDecision; keys 1/2/3/0 in the review keydown
    'review-verdict': {
      title_zh: '人工结论',
      what_zh: [
        '给当前物种一个结论：确认（按 1）、否决（按 2）、存疑（按 3）；清除（按 0）回到「未审阅」。' +
          '结论记入审阅文件，导出时与软件结果并列，不改变软件的数值。',
        '否决的物种默认不计入「最终 %（按审阅结果重算）」的分母，可在「计入总量」中另行设定。'
      ],
      default_zh: '未审阅。',
      when_zh: '看过物种的图和软件判别意见之后。',
      doc: 'review#verdicts',
      see: ['export#final-results'],
      type_zh: '选项'
    },

    // results.js decide(): R.autoAdvance -> nextUnreviewed(list before the verdict): no wrap;
    // else step(1), or the species now at the decided one's place where it left the list; not
    // for 清除; R.autoAdvance starts true and is not stored
    'review-auto': {
      title_zh: '给出结论后跳到下一个未审物种',
      what_zh: '打开时，用按钮或数字键给出结论后，自动选中列表中当前物种下方的下一个尚未给出结论的物种（不回到列表开头；下方没有未审物种时移到下一个物种）。' +
        '「只看未审」打开时，给出结论的物种离开列表，选中的是原来排在它下面的那一个（它是最后一个时为新的最后一个）。清除结论（0）时不跳。',
      default_zh: '开；页面打开期间保持所选，重新打开页面后恢复为开。',
      when_zh: '想在给出结论后留在同一物种上（例如再写备注）时关闭。',
      doc: 'review#verdicts',
      type_zh: '开关'
    },

    // results.js drawPanel include segment -> S.setInclude; S.effectiveInclude; key T
    'review-include': {
      title_zh: '计入总量',
      what_zh: [
        '决定当前物种是否参与「最终 %（按审阅结果重算）」的分母：默认（否决的不计入，其余计入）、计入、不计入；明确的设定优先于默认。' +
          '旁边显示当前实际是否计入；在「审阅」页按 T 在计入与不计入之间切换。',
        '只影响按审阅结果重算的百分比；软件给出的原始百分比不变，也一并导出。'
      ],
      default_zh: '默认：否决的物种不计入，确认、存疑和未审的物种计入。',
      when_zh: '某物种不属于样品但不想否决它，或否决的物种仍应计入总量时。',
      doc: 'review#include-in-total',
      see: ['export#final-results'],
      type_zh: '选项'
    },

    // results.js drawPanel states table -> S.setStateVerdict (click again clears)
    'review-charge-verdicts': {
      title_zh: '电荷态结论',
      what_zh: '对当前物种的每个电荷态单独给出确认（✔）、否决（✘）或存疑（?），再点一次取消。表中列出电荷态、m/z、软件状态（已列出、未确认、仅拟合）和同位素峰检验结果。' +
        '电荷态结论记在审阅文件和导出的「电荷态」表中，不改变含量。每个电荷态下的「✎ 备注」可写对该电荷态的说明，随审阅文件保存（见「给软件的判别意见写备注」）。',
      default_zh: '无：每个电荷态都没有结论。',
      when_zh: '软件列为未确认、而从质谱判断确属该物种的电荷态，或已列出但实为干扰的电荷态。',
      doc: 'review#charge-verdicts',
      see: ['judgements#charge-states'],
      type_zh: '选项（每个电荷态）'
    },

    // results.js commentSection: U.onText(400 ms) / blur -> S.setComment; Escape back to the list
    'review-comment': {
      title_zh: '备注',
      what_zh: '对当前物种的文字说明，随审阅文件保存，并导出到最终结果、Excel 和报告。在「审阅」页按 Enter 进入备注框，按 Esc 退出并回到物种列表；' +
        '停止输入片刻或离开备注框时保存。',
      default_zh: '空。',
      when_zh: '记下结论的理由，或需要他人核对的地方。',
      doc: 'review#comment',
      type_zh: '文本'
    },

    // results.js newNote -> 'note:new' -> review.js onNoteNew (plot last hovered at its last
    // cursor x, else the EIC plot at the middle of its range) -> plot.promptNote; plots.js
    // 添加标注 tool -> startNote (click or drag); S.addNote / S.removeNote
    'review-notes': {
      title_zh: '标注',
      what_zh: [
        '列出当前物种图上的标注（图的种类、位置和文字），可逐条删除。',
        '「添加标注」（或在「审阅」页按 N）在指针最后停留过的审阅图上、最后的指针位置放一条标注（没有停留过时放在 EIC 图当前范围的中间），' +
          '然后输入文字，Enter 保存，Esc 取消。各图工具栏上的「添加标注」则是先单击放置标注或拖动标注一个范围。',
        '标注随审阅文件保存，导出到 Excel 的「标注」表和报告的「人工标注」一节。'
      ],
      default_zh: '无标注。',
      when_zh: '要在图上指出某个峰、肩峰或干扰并留下说明时。',
      doc: 'review#notes'
    },

    // review.js renderStates / selectState: chips zoom the spectrum to mz_lo..mz_hi (+ pad)
    // and bold the EIC; 全谱 = fullXRange; selectedZ reset when the species changes
    'review:states-zoom': {
      title_zh: '电荷态（单击缩放质谱）',
      what_zh: [
        '每个电荷态一个按钮（如 z=7）：单击把质谱缩放到该电荷态的 m/z 窗口并加粗它的 EIC；「全谱」把质谱恢复到全范围。' +
          '实心圆点为已列出的电荷态，空心为未确认或仅拟合的电荷态。',
        '鼠标停在按钮上可看到软件状态、同位素峰检验结果、占拟合量和原因原文。只改变显示。'
      ],
      default_zh: '全谱；换物种时回到全谱。',
      when_zh: '核对某个电荷态的同位素峰、m/z 窗口和 EIC 峰形时。',
      doc: 'review#review-page',
      see: ['judgements#charge-states']
    },

    // review.js spectrumSpec tool pin-compare (shown when LCMS.ui.viewer.addPin exists and the
    // view's spectrum has a two-value rt) -> pinToViewer -> viewer.addPin({kind: 'range', rt0,
    // rt1, polarity, scans, from: 'species', species: {mass, name}}); viewer.js fetchPin reads it
    // with LCMS.view.spectrum (all m/z, all scans of the polarity in the range)
    'review:pin-compare': {
      title_zh: '加入对比',
      what_zh: [
        '把该物种平均谱所用的保留时间范围作为一张对比谱图加到「自由浏览」页（不切换页面），提示中说明是第几张；' +
          '已有同一时间范围和极性的对比谱图，或已有 8 张时不加入，并说明原因。',
        '「自由浏览」按显示用平均谱计算这张谱图：该时间范围内该极性的全部扫描、全部 m/z。这里的质谱只是该物种各电荷态窗口内的平均，' +
          '因此两处的强度可能略有差别。'
      ],
      action: true,
      when_zh: '要把几个物种（例如主峰和相邻的杂质峰）的质谱放在一起对比时。',
      doc: 'review#review-page',
      see: ['viewer#pins'],
      type_zh: '按钮'
    },

    // ------------------------------------------------------------------ 图 (plots.js, review.js, viewer.js)

    // review.js uvSpec / viewer.js renderChroms: tools only with a known delay (bundle uv_delay
    // or the view's); review drops the UV plot from the shared zoom in raw time
    'plot:uv-align': {
      title_zh: 'UV 对齐 / 原始',
      what_zh: [
        '对齐：按 UV→MS 的时间差把 UV 色谱移到 MS 的时间轴上，UV 峰与 TIC、EIC 上同一物质的峰对齐。原始：显示 UV 检测器记录的原始时间。副标题写明所用的时间差。',
        '只改变显示。处理结果给出了 UV→MS 时间差时才有这两个按钮，没有时显示原始时间。' +
          '在「审阅」页，选原始时 UV 图不再与其他保留时间图一起缩放。'
      ],
      default_zh: '对齐。「审阅」页与「自由浏览」页各自保持所选，直到页面关闭。',
      when_zh: '核对时间差是否合适，或要读 UV 检测器的原始保留时间时选原始。',
      doc: 'settings#uv-delay',
      see: ['review#review-page', 'viewer#chromatograms'],
      type_zh: '选项'
    },

    // review.js eicSeries: scaled when st.deconvScaled, else automatically when the ratio of
    // the maxima is above 5 or below 0.2; k = state max / deconvolved max
    'plot:deconv-scale': {
      title_zh: '反卷积：已缩放 / 原值',
      what_zh: '决定 EIC 图中反卷积 EIC 的高度。原值：按其本身的强度画出。已缩放：乘以一个系数，使它的最高点与最强电荷态 EIC 的最高点一样高（图例中写明 ×系数），便于比较峰形。只改变显示。',
      default_zh: '自动：反卷积 EIC 与最强电荷态 EIC 的最高点相差 5 倍以上时缩放，否则按原值。点过按钮后按所选显示，换物种时沿用，直到页面关闭。',
      when_zh: '比较反卷积 EIC 与各电荷态 EIC 的峰形时用已缩放；比较强度时用原值。',
      doc: 'review#review-page',
      type_zh: '开关'
    },

    // plots.js TIC_MODES / ticApply / setTicMode (TICX.mode 'both' by default, one for every
    // TIC plot); excludedTrace: the result's trace, else computed from the run with the list
    'plot:tic-mode': {
      title_zh: 'TIC：全部离子 / 已排除背景离子 / 两者',
      what_zh: [
        '设置「从 TIC 中排除的离子」（regions.tic_exclude）有条目时，TIC 图上方有三个按钮：全部离子只画全部离子的 TIC；' +
          '已排除背景离子只画去掉这些离子后的 TIC（处理时划分区域、积分 TIC 峰所用的 TIC）；两者同时画出。副标题注明去除了多少离子流。',
        '处理前或排除列表改动后尚未重新处理时，排除后的 TIC 按当前列表从打开的数据计算，副标题注明「尚未重新处理」。' +
          '所选对本页所有 TIC 图（「审阅」和「自由浏览」）一起生效；只改变显示。'
      ],
      default_zh: '两者；页面打开期间保持所选。',
      when_zh: '检查排除的背景离子是否只去掉了基线、没有去掉样品自身的离子时。',
      doc: 'tic_exclude#outputs',
      see: ['viewer#chromatograms', 'tic_exclude#cautions'],
      type_zh: '选项'
    },

    // plots.js renderTools (save-image menu, export-csv, add-note, zoom-back, reset-zoom),
    // onSelect (a sideways drag zooms x, shared by syncKey; an up-or-down drag zooms y, shared by
    // y.zoomGroup; a box zooms both), zoomBack (history), dblclick -> resetZoom (home, then
    // full; drops the y zoom), renderLegend (click
    // hides a series); plotexport.js (current zoom, light theme, visible series)
    'plot:common': {
      title_zh: '图的操作',
      what_zh: [
        '横向拖动：放大所框的横轴范围；同一页的各保留时间图一起缩放，并共用指针。竖向拖动：放大纵轴，纵轴顶端取拖到的高度（底部仍为 0），用来看清小峰；斜向拖出一个框：两个轴一起放大。' +
          '「后退缩放」：回到上一步的缩放（横轴与纵轴），可连续后退。双击图或点「重置缩放」：先回到初始范围（例如物种的保留时间窗口），再按一次显示全部；纵轴的放大同时取消。' +
          '自由浏览中，联动 m/z 时当前谱和固定的谱图一起缩放，纵轴也一起放大：相对强度时各图放大到同一百分比，绝对强度和统一纵轴时放大到同一原始强度；切换纵轴时信号最高的那张图画面不变，其余跟随；双击复原到它们共同的全部范围。' +
          '单击图例中的一项：隐藏或显示该曲线。',
        '保存图片 ▾：SVG 矢量图或 PNG 图片（2 倍分辨率），按当前缩放保存，始终为白底浅色样式；图中的标注、图例和坐标轴一并保存。' +
          '导出数据：图中显示的各曲线在当前横轴范围内的数据（CSV，UTF-8）。',
        '添加标注：单击放置标注或拖动标注一个范围，输入文字后 Enter 保存，Esc 取消；标注保存在审阅文件中。'
      ],
      action: true,
      when_zh: '要细看一段范围、把图放进报告，或用其他软件处理图中数据时。',
      doc: 'viewer#save-plots',
      see: ['viewer#zoom', 'viewer#notes']
    },

    // ------------------------------------------------------------------ 自由浏览 (viewer.js)

    // viewer.js buildDom polSel / load(): polarities of the run's traces; change refetches the
    // EICs, clears the spectrum and the picked peak
    'viewer:polarity': {
      title_zh: '极性（自由浏览）',
      what_zh: '选择色谱、质谱和 EIC 显示哪种极性的数据，列出运行中出现的极性。切换后 EIC 按新的极性重新提取，质谱和所选峰清除；' +
        '固定的对比谱图保留，色谱上只标出该极性的固定谱图。只改变显示。',
      default_zh: '运行中的第一种极性。',
      when_zh: '正、负离子交替采集的运行中查看另一种极性时。',
      doc: 'viewer#chromatograms',
      type_zh: '选项'
    },

    // viewer.js buildDom show-tic/show-bpc/show-uv -> st.show; renderChroms: TIC and BPC each
    // their own plot, UV only where the run has UV traces
    'viewer:traces': {
      title_zh: '色谱 TIC / BPC / UV',
      what_zh: '勾选显示 TIC（总离子流色谱）、BPC（基峰色谱）和 UV 色谱（数据文件中的，或「处理」页另给的 UV 数据）。TIC 和 BPC 各用一张图，纵轴各自缩放；' +
        '运行中没有 UV 色谱时不画 UV。只改变显示。',
      default_zh: '全部勾选。',
      when_zh: '只需要其中一两种色谱、想少滚动页面时取消其余的勾选。',
      doc: 'viewer#chromatograms',
      type_zh: '开关（每种色谱）'
    },

    // viewer.js species-overlay -> st.speciesOverlay -> applyOverlays (bundle species only)
    'viewer:species-overlay': {
      title_zh: '显示物种标记',
      what_zh: '处理完成后，在色谱上标出当前极性的各物种：虚线为峰顶，数字为质量（Da），绿条为保留时间范围。' +
        '在质谱上标出所示扫描或时间段内洗脱的物种（按面积取前 4 个）各电荷态的 m/z：实线为已列出，虚线为未确认，灰色点线为仅拟合。' +
        '只改变显示；处理前没有可标的物种。',
      default_zh: '关。',
      when_zh: '在原始数据中找某个物种的位置，或查看某个峰是否已归入某个物种时。',
      doc: 'viewer#chromatograms',
      type_zh: '开关'
    },

    // viewer.js pickEntry / excludePick: m/z +- 0.05 Da, polarity shown, one isotope, the
    // preset's label where it matches; settings.addTicExclude(..., {covered: true})
    'viewer:tic-exclude-peak': {
      title_zh: '从 TIC 中排除此离子',
      what_zh: [
        '在质谱上单击一个峰后出现。把该峰作为一条加入处理设置「从 TIC 中排除的离子」（regions.tic_exclude）：该峰的 m/z、容差 ±0.05 Da、当前显示的极性、1 个同位素峰；' +
          '与预设离子相符时取预设的名称。该 m/z 已在列表的某个窗口内时不再加入，并说明是第几条。',
        '它改变的是处理设置：重新处理后，区域划分和 TIC 峰积分按排除后的 TIC 进行；在此之前可在 TIC 图上切换「全部离子 / 已排除背景离子」查看效果。' +
          '条目可在「处理」页的设置表中修改或删除。'
      ],
      action: true,
      when_zh: '流动相添加剂（如三乙胺、HFIP）或污染物（如硅氧烷）的离子几乎每张扫描都有、抬高 TIC 基线时。',
      doc: 'viewer#exclude-ion',
      see: ['tic_exclude#entries', 'tic_exclude#cautions']
    },

    // viewer.js EIC row: eic-mz, eic-tol, eic-unit, eic-add, eic-clear; defaultTol() by
    // instrument kind; spectrum onClick -> addEic with the tolerance typed; polarity shown
    'viewer:eic': {
      title_zh: 'EIC m/z ± 容差',
      what_zh: [
        '提取并叠加显示离子色谱：输入 m/z 和容差（ppm 或 Da），按 Enter 或点「提取 EIC」。在质谱上单击一个峰也按这里的容差提取该峰的 EIC。' +
          '可同时显示多条，每条可单独移除（×），「清除全部 EIC」全部移除。',
        '按当前显示的极性提取；只改变显示，不影响处理。'
      ],
      default_zh: '容差按仪器类型：Orbitrap 和 FT-ICR 为 10 ppm，TOF 为 30 ppm，其他为 20 ppm。',
      when_zh: '查看某个 m/z 的离子何时洗脱，或比较几种离子的色谱峰形时。',
      doc: 'viewer#eic',
      type_zh: '数值（m/z、容差）',
      unit: 'ppm 或 Da'
    },

    // viewer.js liveTools pin -> pinLive (the live arrays, no new reading) -> addPin (dedupe by
    // kind, polarity and times within tol(): half the run's shortest median scan interval, at
    // most 1e-4 min; at most MAX_PINS = 8; lowest free slot; a toast for each outcome); onKey: P
    // on the viewer, no modifier, not while typing
    'viewer:pin': {
      title_zh: '固定此谱（对比谱图）',
      what_zh: [
        '把当前质谱（单次扫描或区间平均谱）固定到下方作对比，之后单击色谱换谱时它保持不变；也可按 P 键（光标不在输入框中时）。' +
          '最多 8 张，每张有固定的编号和颜色；同一张谱图（同一时间、同一极性）不重复固定，相邻的两次扫描总是两张谱图。按钮上显示已固定的张数（如「固定此谱（3/8）」），' +
          '固定成功、已固定过或已满 8 张时页面右下角另有提示。只改变显示。',
        '区间内没有扫描、显示的是最近一次扫描时，固定的是那一次扫描。'
      ],
      action: true,
      when_zh: '比较不同保留时间（如峰前、峰顶、峰后，或相邻的两个峰）的质谱时。',
      doc: 'viewer#pins',
      see: ['viewer#spectrum'],
      type_zh: '按钮'
    },

    // viewer.js liveTools y-rel / y-abs / y-common and the bar's pin-ymode -> setYMode -> yAxis():
    // spec.y.relative (relGroup: 低信号 below 5 % of the group's largest reference; plots.fmtRef,
    // 3 significant digits) or spec.y.shared (plots.js: ticks and labels only, data unchanged;
    // 1.16 x the largest in-view maximum for the common axis, empty panels too); kept in
    // localStorage lcmsdeconv.web.viewer
    'viewer:spectrum-y': {
      title_zh: '质谱纵轴',
      what_zh: [
        '相对强度：每张谱图以当前显示范围内的最高点为 100 %，右上角（谱峰在右上角时移到左上角）以粗体标出它的原始强度（100 % = …，3 位有效数字，如 7.52e3），缩放后重新归一（与 MassLynx、Xcalibur 相同）。' +
          '某张谱图的 100 % 不到显示中最强谱图的 5 % 时，标注改为醒目颜色并注明「低信号（为最高者的 x %）」：它被放大到满高，峰的高低不能与其他谱图直接比较。',
        '绝对强度：每张谱图用自己的原始强度纵轴。统一纵轴：当前谱和所有固定的谱图共用一个原始强度纵轴（显示范围内最高点的 1.16 倍），可直接比较高低。',
        '对当前谱和全部固定的谱图一起生效，只改变纵轴的刻度；可在当前谱的工具栏或「对比谱图」栏的「纵轴」中选择。导出的数据（CSV）始终是原始强度，指针提示中给出原始强度，相对强度时另给百分数。' +
          '显示范围内没有数据点的谱图注明「视图内无信号」（导出的图中也注明）。'
      ],
      default_zh: '相对强度（在本浏览器中记住上次的选择）。',
      when_zh: '比较峰形和同位素分布用相对强度；比较不同时间的信号高低用统一纵轴。',
      doc: 'viewer#pins',
      type_zh: '选项'
    },

    // viewer.js liveTools peak-labels -> setPeakLabels (spec.peakLabels on the live panel and the
    // pins; localStorage lcmsdeconv.web.viewer); plots.js layoutPeakLabels (5 % of the axis top,
    // 3 x the median in view for lines, one per 70 px, no overlap, none crossed by another peak,
    // parabola apex, decimals from the spacing), plotexport.js (the labels drawn)
    'viewer:peak-labels': {
      title_zh: '标峰',
      what_zh: [
        '在当前谱和所有固定的谱图上，标出显示范围内最高的几个峰的 m/z：从最高的峰开始，标签互不重叠，也不放在被别的峰穿过的位置，' +
          '所以缩小时一组同位素峰只标最高的一个，放大到峰分开后逐个标出。每 70 像素宽度最多一个标签（3 至 12 个）；只标不低于纵轴顶端 5 % 的峰，' +
          '有连续噪声基底的轮廓谱还要求高于显示范围内强度中位数的 3 倍，噪声不标。',
        '轮廓谱的峰位取最高点与两侧相邻点的抛物线顶点；小数位数按数据点间距定（间距 0.01 时 3 位，0.001 时 4 位，最多 4 位），缩小时显示的点经过压缩，位数随之减少。' +
          '棒状（centroid）谱标出每根棒的 m/z，4 位小数。导出的图片中保留屏幕上的标签。',
      ],
      default_zh: '开（在本浏览器中记住上次的选择）。',
      when_zh: '对比不同时间的谱图时快速读出主峰位置；需要准确的质量时放大到单个峰，或用指针提示读取数据点。',
      doc: 'viewer#pins',
      type_zh: '选项'
    },
    'viewer:background': {
      title_zh: '扣背景',
      what_zh: [
        '与 MassLynx 的 Subtract 相同：按“扣背景”后在 TIC、BPC、EIC 或 UV 图上拖动，选出一段只有背景（流动相、离子对试剂、柱流失）的时间；' +
          '这段时间内该极性各次扫描的平均谱从这张谱中逐点扣除，扣到 0 为止，不出现负值。拖动之前再按一次“扣背景”或按 Esc 取消。',
        '轮廓谱在每个 m/z 处取背景两侧相邻数据点连线上的值，超出背景的 m/z 范围或背景数据的空缺处不扣；棒状谱每根棒扣去 EIC 容差（m/z 输入框旁的 ppm 或 Da）内最高的背景棒。',
        '当前谱的背景在换扫描、换时间范围后继续扣除，直到按“取消扣背景”；固定谱图时一起固定，每张对比谱图可以有自己的背景，也可以把同一张谱图扣与不扣各固定一张对比。' +
          '扣除后图例为“单次扫描 − 背景”或“平均谱 − 背景”，副标题写明背景的时间和扫描数，色谱上以括号和“背景”（对比谱图为“背景 n”）标出背景的时间。',
      ],
      default_zh: '不扣除。',
      when_zh: '低丰度组分被背景离子盖住或混在其中时，选一段紧挨目标峰、没有其他组分流出的时间作背景；背景离子随梯度变化时，背景离目标峰越近越好。' +
        '扣除只改变显示和导出的谱图，不改变软件的判别与定量。',
      doc: 'viewer#pins',
      type_zh: '按钮'
    },

    // viewer.js buildPinBar pin-link -> setLinked: panels made again with or without the sync
    // key viewer-mz (spec.groupReset: 复原 to the union of the members' full ranges); relinking
    // takes the live panel's range (the top pin's when it is empty)
    'viewer:pin-link': {
      title_zh: '联动 m/z',
      what_zh: '勾选时，当前谱和所有固定的谱图共用 m/z 范围：在任意一张上拖动缩放或双击复原（复原到它们共同的全部范围），其余同步，指针所在的 m/z 也在各图上同时标出。' +
        '取消勾选后各图单独缩放，各自保持当前范围；重新勾选时都取当前谱的范围（当前谱为空时取最上面一张固定谱图的）。只改变显示。',
      default_zh: '勾选（在本浏览器中记住）。',
      when_zh: '需要分别查看不同 m/z 区域时取消勾选。',
      doc: 'viewer#pins',
      type_zh: '复选框'
    },

    // viewer.js buildPinBar / renderPinBar (chips pin-show, pin-remove, Delete; focus kept;
    // pins-clear asks through shell.ask; pin-compact -> setCompact / pinH), pinSpec tools
    // pin-remove and pin-switch-eic (pinClick on the other polarity), pinMarks (RT plots: dashed
    // lines, bracketed bands, numbers never dropped), fetchPin (read again after processing;
    // found tests), store.js viewer_pins (draft, review file, same fingerprint only)
    'viewer:pins': {
      title_zh: '对比谱图',
      what_zh: [
        '固定的谱图按保留时间从上到下排列在当前谱下方，各有固定的编号和颜色（最多 8 张，存在期间颜色不重复使用），图标题前有同色的色块；栏中每张写明编号、极性（+ 或 −）和保留时间。' +
          '色谱上以同色虚线（单次扫描）或两端带竖线的色带（区间）并标上编号，表示它来自哪里；编号总会标出。',
        '取消勾选即隐藏一张（色谱上的标记也隐藏，编号保留）；× 、图上的「移除」或在栏中按 Delete 去掉一张，「全部清除」去掉全部（先询问）。在这些谱图上添加的标注保留。',
        '紧凑：固定的谱图一起放进窗口的高度（每张较矮；联动 m/z 时只在最下面一张标出 m/z 刻度），8 张也能同时看到。在宽屏上，「对比谱图」栏在向下滚动时停在顶部。',
        '在固定的谱图上单击峰与在当前谱上一样选中该峰并提取 EIC，页面不滚动，提示 EIC 在下方。另一极性的谱图只选中该峰并给出提示，该图的工具栏上出现「切换到…并提取 EIC」，点它即切换极性并提取。',
        '对比谱图随审阅保存（浏览器草稿和审阅文件，只记时间范围和极性，不含数据），再次打开同一数据文件时恢复；另一数据文件的审阅文件中的对比谱图不载入。' +
          '处理完成后，所有谱图从处理所用的数据重新读取；在其中找不到的（例如处理时截取了保留时间范围或指定了极性），图上注明原因。'
      ],
      default_zh: '无。',
      when_zh: '在同一运行中对比几个时间点或时间段的质谱时。',
      doc: 'viewer#pins',
      see: ['viewer#notes', 'review#drafts'],
      type_zh: '列表'
    },

    // viewer.js buildPinBar pins-export (plots.menuButton) -> exportStack -> plotexport.saveStack:
    // stackEntries (live unless a shown pin is the same spectrum, then shown pins with data);
    // SVG/PNG light theme, linked: one m/z axis; CSV long format with raw intensity
    'viewer:pins-export': {
      title_zh: '导出对比',
      what_zh: [
        '把当前谱和显示中的固定谱图按屏幕上的顺序合成一张图保存：SVG 矢量图或 PNG 图片（2 倍分辨率），按当前缩放和纵轴，白底浅色样式；联动 m/z 时只在最下面一张标出 m/z 轴标题。' +
          '当前谱与某张固定谱图相同时只出现一次。',
        '对比数据 CSV：每行一个数据点（谱图编号、谱图、极性、m/z、强度、视图 m/z 起、视图 m/z 止），只含各谱图当前 m/z 范围内的点（后两列写明这个范围），强度始终是原始强度，数值保留 12 位有效数字。'
      ],
      action: true,
      when_zh: '要把对比结果放进报告或用其他软件处理时。',
      doc: 'viewer#pins',
      see: ['viewer#save-plots'],
      type_zh: '菜单'
    },

    // ------------------------------------------------------------------ 手工计算 (manual.js, manual_core.js)

    // manual.js tool() 「选峰」 / renderPickRow 「选峰模式」 / keydown M (viewer and review tabs, no
    // modifier, not while typing) -> setPicking -> plot.setRangeMode (plain drag = box, Ctrl/⌘ +
    // drag zooms); click -> manual_core peakAt (highest point within 6 px, climbed to its apex
    // within 12 px, half-height centroid); box -> peaksIn (local maxima in the box; its intensity
    // band when drawn inside the plot), add / remove (also Alt) / invert; at most MAX_ROWS = 60;
    // compute -> isotopeCharge (smallest z whose step 1.00235 / z fits every spacing within
    // max(0.01, 20 ppm)) or chargeSeries (spread within max(1.5 x best, 100 ppm), fewest missing
    // charges, then the lowest); carriers: manual_core CARRIERS, the host's carrier first
    'manual:pick': {
      title_zh: '选峰计算',
      what_zh: [
        '在质谱上手工选几个峰，计算电荷和中性质量。点质谱工具栏的「选峰」或面板中的「选峰模式」，或按 M 键（光标不在输入框中时），打开或关闭选峰模式。' +
          '选峰模式下：单击峰 = 选中或取消（取指针附近最高的点，峰位取该峰半高以上部分的强度加权质心）；拖动画框 = 按「框选」方式处理框内的峰：加入、去掉或反选（已选的去掉、未选的加入），按住 Alt 拖动总是去掉。' +
          '框画在图内时只取框的强度范围内的峰，从图外拖过时不限强度。按住 Ctrl（Mac 上 ⌘）拖动仍是缩放。最多选 60 个峰；换一张谱图后先前选的峰清空。',
        '同位素分辨：所选峰是同一个离子的同位素峰。电荷取让各峰间距都是 1.00235 / z 整数倍的最小 z（容差取 0.01 与 20 ppm 中较大者）；' +
          '给出单同位素中性质量（默认第 1 个峰为单同位素峰，可在表中改选）、所选峰强度加权的平均中性质量（选全整个峰组时即平均质量）和最高峰的中性质量；跳过了同位素峰时也符合的较大电荷列在后面。',
        '不分辨（电荷系列）：所选峰是同一物种的不同电荷态（可以不相邻）。找让各峰算出的中性质量最一致的一组电荷，给出质量的平均值 ± 标准差、ppm 和中间缺几个电荷态；' +
          '几组电荷同样一致时（相差在 100 ppm 或最小偏差的 1.5 倍之内）取缺得最少、电荷最低的一组，其余列为「其它可能」。',
        '电荷载体决定 m/z 与中性质量的换算：M = z × (m/z − 载体的质量偏移)。正离子可选质子化（H+）、NH4+、Na+、K+、Li+，负离子可选去质子（H−）、Cl−、甲酸根、乙酸根；默认取当前物种（自由浏览页为本次结果中最常见）的电荷载体。',
        '「记录」把这次计算（谱图、所选峰、结果和备注）记为一条手工计算记录。只改变显示和审阅记录，不改变软件的结果。'
      ],
      default_zh: '选峰模式关；计算方式同位素分辨（上次所选保存在本机浏览器中）；电荷载体同当前物种或结果。',
      when_zh: '软件没有找出某个物种，或要核对软件给出的电荷和质量时。',
      doc: 'viewer#manual',
      see: ['viewer#manual-records'],
      type_zh: '按钮与表'
    },

    // manual.js runCheck: parseFloat mass, M.parseCharges ('5', '3-8', '3,5,7'; 1-200, at most 60)
    // -> mzFor(mass, z, carrier shift); recheck -> nearestPeak within max(50 ppm, 0.3 / z) (rel to
    // the spectrum's highest point); the range widened to show them; 跳到 -> jumpTo (± max(3 / z,
    // 200 ppm)); 找到 / 未找到 -> setStatus (click again clears) -> saveCheck (adds or updates the
    // record); 在图上标出 -> targets overlay (green found, red not found)
    'manual:check': {
      title_zh: '质量核对',
      what_zh: [
        '对给定的中性质量（Da）和电荷，计算各电荷态的 m/z（m/z = M / z + 载体的质量偏移，载体同「选峰计算」中所选），在质谱上用竖线标出，并列出每个 m/z 附近（50 ppm 与 0.3 / z 中较大的范围内）最高的峰：m/z、偏差 ppm 和相对强度。' +
          '电荷可写一个（5）、一段（3-8）或几个（3,5,7），1 到 200，最多 60 个。标出的 m/z 不在当前范围内时质谱自动放宽到能看见它们。',
        '「跳到」把质谱缩放到该 m/z 附近。「找到」「未找到」记下人工判断（再点一次取消），并立即保存为一条手工计算记录；不判断也可以点「记录」。备注写在每行的备注框中，随记录保存。' +
          '图上的竖线在判为找到时变绿、未找到时变红；取消勾选「在图上标出」可隐藏，「清除」去掉这些行（已保存的记录不受影响）。'
      ],
      default_zh: '无：输入质量和电荷后点「计算 m/z」或按 Enter。',
      when_zh: '要确认某个预期的物种（如某种杂质或加合物）在谱图上有没有信号时。',
      doc: 'viewer#manual-check',
      see: ['viewer#manual-records'],
      type_zh: '输入与表'
    },

    // store.js S.addManual / updateManual / removeManual / manual() (review.manual, saved in the
    // review file and the draft); manual.js renderRecords (newest first), showRecord, exportCsv
    // (<run>.manual.csv, UTF-8 with BOM); report/final.py manual_rows -> 报告「手工计算记录」,
    // Excel 标注 sheet
    'manual:records': {
      title_zh: '手工计算记录',
      what_zh: [
        '列出记下的全部手工计算（最新的在上面）：时间、所在谱图（扫描、区间平均或物种的谱图）、内容（所选峰和算出的电荷、质量，或核对的质量、电荷、m/z 和最近峰）、结论（质量核对的找到或未找到，可在此修改）和备注（可随时修改）。',
        '「显示」在本页质谱上重新标出该记录的峰或 m/z 并缩放到该处；「删除」移除该记录（先询问）。「导出 CSV」把全部记录存为 <运行名>.manual.csv（UTF-8，Excel 可直接打开）。',
        '记录属于审阅内容：随草稿和审阅文件保存，「自由浏览」和「审阅」两页共用同一份记录，并列入报告的「手工计算记录」一节和 Excel 的「标注」表。新建空白审阅时一并清除。'
      ],
      default_zh: '无记录。',
      when_zh: '要留下手工核对的依据，或把它们交给他人复核时。',
      doc: 'viewer#manual-records',
      see: ['export#review-file'],
      type_zh: '表'
    },

    // results.js markNote(): 「✎ 备注」 -> one-line box (Enter or leaving saves, Esc keeps the old
    // text; '' removes); S.setRunNote (run judgements on 结果), S.setJudgementNote (a species'
    // judgements), S.setChargeNote (a charge state's reading, 审阅); report/final.py mark_notes_text
    // -> 最终结果 column 标记备注, report and Excel 标注 sheet
    'mark-notes': {
      title_zh: '给软件的判别意见写备注',
      what_zh: [
        '每条判别意见（结果页的运行判别意见，审阅页的物种判别意见）和每个电荷态后面的「✎ 备注」打开一行输入框，写下对这条软件标记的说明，例如为什么不同意、已经核对过什么。' +
          'Enter 或离开输入框时保存，Esc 放弃修改；清空文字即删除备注。写好的备注显示在该标记旁边，再点「✎」可修改。',
        '备注随草稿和审阅文件保存：物种的判别意见和电荷态的备注进入最终结果的「标记备注」列，三种备注都列入报告和 Excel 的「标注」表。只记录审阅意见，不改变软件的结果。'
      ],
      default_zh: '无备注。',
      when_zh: '不同意或要补充说明软件的某条判别意见或某个电荷态的读数时。',
      doc: 'review#mark-notes',
      see: ['export#review-file'],
      type_zh: '文本'
    },

    // ------------------------------------------------------------------ 二维图 (heatmap.js)

    // heatmap.js E.kind -> setKind; S.kind 'mz' at start; KIND_ZH
    'heatmap:kind': {
      title_zh: '图类型',
      what_zh: [
        'm/z × 时间：原始数据，每个格子是落在该时间段和 m/z 段内的全部数据点的强度之和。',
        '中性质量 × 时间：显示辅助，按峰梳估计每个峰的电荷后画在其中性质量处；它不是解卷积结果，也不用于含量。两种图都只改变显示，不改变结果。'
      ],
      default_zh: 'm/z × 时间。',
      when_zh: '看原始离子分布和电荷态序列用 m/z 图；总览同一时间附近有哪些质量（截短物、加合物、二聚体）用中性质量图。',
      doc: 'heatmap#kinds',
      see: ['heatmap#artefacts'],
      type_zh: '选项'
    },

    // heatmap.js E.pol / syncControls (shown with two polarities), setPolarity; S.thr per
    // polarity; first polarity of the run at start
    'heatmap:polarity': {
      title_zh: '极性（二维图）',
      what_zh: '运行含两种极性时，选择二维图显示的极性；两种极性分别保留各自的显示阈值和饱和阈值。运行只有一种极性时不显示这一项。只改变显示。',
      default_zh: '运行中的第一种极性。',
      when_zh: '正、负离子交替采集的运行中查看另一种极性时。',
      doc: 'heatmap#controls',
      type_zh: '选项'
    },

    // heatmap.js seg('yscale') -> setYScale; S.yscale 'linear' at start
    'heatmap:yscale': {
      title_zh: '质量轴',
      what_zh: '二维图的质量轴（m/z 或中性质量）用线性或对数刻度。对数轴在 ln 坐标上等分格子，低质量和高质量处有相同的相对分辨率。只改变显示。',
      default_zh: '线性。',
      when_zh: '质量范围很宽、低质量处的离子挤在一起时用对数。',
      doc: 'heatmap#controls',
      type_zh: '选项'
    },

    // heatmap.js seg('iscale'); S.iscale 'log' at start
    'heatmap:iscale': {
      title_zh: '强度标度',
      what_zh: '二维图格子颜色随强度变化的标度：线性、对数或平方根。只改变显示。',
      default_zh: '对数。',
      when_zh: '对数适合总览（强、弱信号同时可见）；只看最强的信号时用线性，平方根介于两者之间。',
      doc: 'heatmap#controls',
      type_zh: '选项'
    },

    // heatmap.js seg('ramp') gray/blue/viridis/inferno; S.ramp 'gray' at start
    'heatmap:ramp': {
      title_zh: '色带',
      what_zh: '二维图强度的颜色。灰度、蓝为单一色相，强度越高颜色越深（深色模式下越亮），物种的颜色在其上最醒目；' +
        '蓝绿黄（viridis）、黑红黄（inferno）为多色相，亮度随强度升高，此时物种标注外侧加一圈背景色的描边。只改变显示；保存的图片注明所用的色带。',
      default_zh: '灰度。',
      when_zh: '要区分相近的强度时可改用多色相色带；以看清物种标注为主时用灰度或蓝。',
      doc: 'heatmap#controls',
      see: ['heatmap#species'],
      type_zh: '选项'
    },

    // heatmap.js check('marks'), check('labels'); both on at start; label placement in draw
    'heatmap:marks': {
      title_zh: '物种标注 / 标签',
      what_zh: '物种标注：在二维图上标出结果中的各物种，颜色与右侧物种列表相同。m/z 图上在物种的保留时间范围内框住各电荷态的离子（虚线为未确认，点线为仅拟合；电荷态挨得太近时只在两端画短线）；' +
        '中性质量图上框住物种的质量。标签：电荷数和物种名称等文字；放不下的标签不画，会压在其他物种框上的标签只为最强的物种和指针所指或选中的物种画出；' +
        'm/z 图上电荷态较多时只标出指针所指或选中物种的电荷。只改变显示。',
      default_zh: '两项都勾选。',
      when_zh: '想看清标注框下的数据时取消勾选。',
      doc: 'heatmap#species',
      type_zh: '开关'
    },

    // heatmap.js check('adducts'); shown on the neutral map where the result gives adduct
    // shifts (syncControls hasShifts); off at start
    'heatmap:adducts': {
      title_zh: '显示加合物形式',
      what_zh: '在中性质量图上以虚线框标出各物种的加合物形式所在的质量。只在中性质量图上、处理结果给出加合物质量差时显示这一项。只改变显示。',
      default_zh: '不勾选。',
      when_zh: '判断主线上方较弱的平行线是不是加合物形式时。',
      doc: 'heatmap#species',
      see: ['heatmap#artefacts'],
      type_zh: '开关'
    },

    // heatmap.js check('hide-excluded') -> S.hideExcluded -> requests carry exclude windows;
    // shown only where exclusions() gives windows (src(S.polarity): the shown polarity's); off
    // at start
    'heatmap:hide-excluded': {
      title_zh: '隐藏已排除的离子',
      what_zh: '设置「从 TIC 中排除的离子」（regions.tic_exclude）中有适用于当前显示极性的条目时才显示（换极性后可能消失）。勾选后，这些 m/z 窗口内的离子在两种二维图上都不画（中性质量图在分配电荷之前就去掉它们），' +
        '状态栏显示已隐藏的窗口数。只改变二维图的显示，不改变处理。',
      default_zh: '不勾选：显示全部离子，便于看清被排除的是哪些背景离子。',
      when_zh: '背景离子遮住了样品信号时勾选。',
      doc: 'heatmap#controls',
      see: ['tic_exclude#effects'],
      type_zh: '开关'
    },

    // heatmap.js E.zg (zmin, zmax clamped to 1..400, zChanged -> fullNeutral) and
    // check('single') (shown when zmin <= 1); methodCharges(): charge_range of the processed
    // method (S.bundle.method.yaml), else 1..60; before processing 1..60
    'heatmap:charge': {
      title_zh: '电荷 z 范围（二维图）',
      what_zh: [
        '中性质量图按峰梳给每个峰分配电荷时考虑的电荷范围（最小、最大）；修改后全图范围随之改变。只用于中性质量图，只改变显示，不改变处理。',
        '范围包含 1 时可勾选「无多电荷证据的峰按 z = 1」：找不到相邻电荷的峰按单电荷画出（质量 = m/z ∓ 质子质量），不勾选时这些峰不画。'
      ],
      default_zh: '处理前为 1–60；处理后为所处理方法的「电荷范围」（deconvolution.charge_range），方法中没有时为 1–60。不按 z = 1 画出无多电荷证据的峰。',
      when_zh: '分析物的电荷超出方法的电荷范围，或要看单电荷离子时。',
      doc: 'heatmap#kinds',
      see: ['settings#deconvolution'],
      type_zh: '整数（最小、最大）',
      range_zh: '1–400'
    },

    // heatmap.js save-image menu and export-csv (exportFile; CSV_MAX_CELLS = 4e6)
    'heatmap:export': {
      title_zh: '保存二维图 / 导出数据',
      what_zh: [
        '保存图片 ▾：SVG 矢量图（坐标轴、标注、色标和图例为矢量，强度图为内嵌位图）或 PNG 图片（2 倍分辨率），按当前缩放保存，始终为白底浅色样式；' +
          '标题下方记录极性、质量轴、强度标度、两个阈值和色带。',
        '导出数据：当前视图的格子矩阵（CSV，UTF-8）。开头以 # 开头的几行记录运行、图类型、极性和范围；随后一行为各时间格的中心（min），以后每行为一个 m/z 或质量格的中心及其各格的强度。' +
          '超过 400 万个格子时不能导出，请先放大到较小的范围。'
      ],
      action: true,
      when_zh: '要把二维图放进报告，或用其他软件处理格子数据时。',
      doc: 'heatmap#export'
    },

    // heatmap.js thrGroup('floor'): slider (log scale) + box (change); setThreshold keeps
    // floor < ceiling; autoThresholds (median; neutral map 90th percentile capped at max/1000)
    'heatmap:floor': {
      title_zh: '显示阈值',
      what_zh: '强度不高于此值的格子不画（显示为背景色），用于去掉噪声底。它是绝对强度（格内强度之和），缩放后保持不变；' +
        '可用滑块（对数刻度，从当前图中最弱到最强的非零格子）调节，或在数字框中输入后按 Enter。显示阈值须低于饱和阈值，否则自动调高饱和阈值并提示。只改变显示。',
      default_zh: '自动：m/z 图取非零格子强度的中位数；中性质量图取第 90 百分位，但不高于最强格子的千分之一。点「自动」按当前视图重算。',
      when_zh: '噪声点太密时调高；物种框里是空的、想看较弱的信号时调低。',
      doc: 'heatmap#thresholds',
      type_zh: '数值（绝对强度）'
    },

    // heatmap.js thrGroup('ceiling'); setThreshold refuses a ceiling <= 0 and lowers the
    // floor below it; autoThresholds (99.5th percentile)
    'heatmap:ceiling': {
      title_zh: '饱和阈值',
      what_zh: '强度不低于此值的格子画成色带中最深（深色模式下最亮）的颜色，用于看清弱信号。它是绝对强度（格内强度之和），缩放后保持不变；' +
        '可用滑块调节，或在数字框中输入后按 Enter。饱和阈值须大于 0 且高于显示阈值，否则自动调低显示阈值并提示。只改变显示。',
      default_zh: '自动：非零格子强度的第 99.5 百分位。点「自动」按当前视图重算。',
      when_zh: '弱信号看不清时调低；强信号连成一片、看不出层次时调高。',
      doc: 'heatmap#thresholds',
      type_zh: '数值（绝对强度）'
    },

    // heatmap.js bar3: t0, t1, y0, y1 -> applyRange (Enter or 应用; b > a, d > c, y0 > 0 on a
    // log axis); syncRange; back(), fullView()
    'heatmap:range': {
      title_zh: '时间 / 质量范围',
      what_zh: '输入时间（min）和 m/z（中性质量图为质量，Da）的起止，点「应用」或按 Enter 显示该范围；起点须小于终点，对数质量轴的起点须大于 0。' +
        '缩放后这些框显示当前范围。也可以在图上拖动框选放大；「后退」回到上一个缩放范围，「全图」（或双击图）显示全部。只改变显示。',
      default_zh: '全部范围。',
      when_zh: '要看一个已知的时间段或质量范围时。',
      doc: 'heatmap#controls',
      type_zh: '数值（起、止）',
      unit: 'min；m/z 或 Da'
    },

    // heatmap.js renderLegend / legendList: checkbox -> S.hidden; name click -> selectSpecies
    // (species:select); dblclick -> focus; below-floor tags; 未单独列出 heading
    'heatmap:legend': {
      title_zh: '物种列表（二维图）',
      what_zh: '列出结果中的各物种（名称、质量、含量），颜色与图上的标注相同。勾选框显示或隐藏一个物种的标注；单击名称选中该物种（「结果」和「审阅」页同步选中）；双击名称放大到该物种。' +
        '框内没有一个格子高于显示阈值的物种标有「低于显示阈值」。结果表不单独列出的物种列在「未单独列出」下。只改变显示。',
      default_zh: '全部物种都显示。',
      when_zh: '物种很多、标注相互遮挡时隐藏暂时不看的物种；要从二维图回到某个物种的审阅时单击它。',
      doc: 'heatmap#species',
      see: ['heatmap#thresholds']
    },

    // ------------------------------------------------------------------ 报告与导出 (export.js)

    // export.js #exp-title -> opts.title (OPT_KEY; the old stored default becomes '') ->
    // currentOptions title; report/document.py build_document: options title, else the
    // template's title, else DEFAULT_TITLE; template.fill replaces the placeholders
    'exp-title': {
      title_zh: '报告标题（Word / PDF）',
      what_zh: [
        'Word 和 PDF 报告的标题（报告的第一行）。可以写占位符，如「{运行} 去卷积报告」，导出时换成本次结果的值（见「报告模板」的说明）。',
        '留空时用所选报告模板的标题（框中灰色的文字）。只用于网页版生成的报告；方法设置中的「报告标题」（report.title）是另一项，目前不被任何报告读取。所填标题记在本机浏览器中。'
      ],
      default_zh: '空：用报告模板的标题；默认模板的标题是「LC-MS 去卷积结果与审阅报告」。',
      when_zh: '只为这一次导出改标题时填写；每份报告都要用的标题写在报告模板中。',
      doc: 'export#word-pdf',
      see: ['export#template-placeholders'],
      type_zh: '文本'
    },

    // export.js #exp-analyst -> S.setAnalyst (kept in the review) and the report options
    'exp-analyst': {
      title_zh: '分析人员',
      what_zh: '写入报告的审阅人，也作为审阅人记入审阅文件；改动随审阅自动保存为本机草稿。',
      default_zh: '空；载入的审阅文件中有审阅人时显示它。',
      when_zh: '导出报告或保存审阅文件之前填写。',
      doc: 'export#word-pdf',
      see: ['export#review-file'],
      type_zh: '文本'
    },

    // export.js #exp-species -> currentOptions species_pages; report/document.py
    // select_species ("default": verdict, needs_attention, top 20 by area_basis, species with
    // notes; at most 60)
    'exp-species': {
      title_zh: '逐物种页',
      what_zh: 'Word / PDF 报告中哪些物种各有一节详情（图与说明）：已审、需关注和含量前 20 的物种（默认，另含有图上标注的物种）；全部物种；只含已确认的物种；只含计入总量的物种；' +
        '不要逐物种页（只写汇总，报告更短）。每份报告最多 60 个物种有详情。所选记在本机浏览器中。',
      default_zh: '已审、需关注和含量前 20 的物种。',
      when_zh: '报告太长时减少；需要完整记录每个物种时选全部物种。',
      doc: 'export#word-pdf',
      type_zh: '选项',
      value_of: 'exp-species'
    },

    // export.js #exp-figures -> options figures; report/document.py: overview figure and the
    // species pages' figures only when figures is true
    'exp-figures': {
      title_zh: '在 Word / PDF 报告中包含图',
      what_zh: '打开时，报告包含色谱总览图和逐物种详情中的 EIC、质谱图；关闭时报告只有文字和表格。报告中的图按固定版式绘制，与网页上当前的缩放无关。所选记在本机浏览器中。',
      default_zh: '开。',
      when_zh: '只需要表格和文字时关闭。',
      doc: 'export#word-pdf',
      see: ['export#plots'],
      type_zh: '开关'
    },

    // reporttpl.js card(): #tpl-select (select -> st.current, localStorage
    // lcmsdeconv.web.report-templates), #tpl-edit / #tpl-new (openEditor), #tpl-dup, #tpl-del
    // (asks first), #tpl-import (T.normalize, a taken name gets a number), #tpl-export
    // (<name>.report-template.json); export.js currentOptions template -> report/template.py
    'exp-template': {
      title_zh: '报告模板',
      what_zh: [
        '报告模板决定 Word 和 PDF 报告的写法：标题、页眉页脚、标题区列出的项目和附加信息、开头和结尾的文字、包含哪些章节及其顺序、标题和编号、物种表的列、签名栏。不改变任何数值，也不影响 CSV、Excel 和 JSON 文件。',
        '在列表中选择导出报告所用的模板；「默认模板（内置）」与没有模板时的报告相同，不能修改。编辑…：修改所选模板（选默认模板时从它的内容新建）；新建…：从默认模板的内容新建；复制：复制所选模板；删除：删除所选模板（先询问）。',
        '模板保存在本机浏览器中。导出…把所选模板存为 <名称>.report-template.json，可在其他电脑上用导入…读入，或在 Python 中使用；读入时无法识别的内容不采用，并列出。'
      ],
      default_zh: '默认模板（内置）。',
      when_zh: '报告需要符合实验室或项目的固定格式时建立一个模板，之后每次导出时选择它。',
      doc: 'export#template',
      see: ['export#template-file', 'export#template-python'],
      value_of: 'tpl-select'
    },

    // export.js EXPORTS / exportKind -> LCMS.api.exportFile(kind, {review, options});
    // buttons disabled without a result
    'export-files': {
      title_zh: '导出文件',
      what_zh: [
        '每个按钮生成一种文件，由浏览器保存：最终结果 CSV（软件结果加审阅结论，UTF-8 带 BOM、中文表头）；Excel 表格（多个工作表）；Word 报告；PDF 报告（内容同 Word 报告）；' +
          '最终结果 JSON（供其他程序读取）；原始结果 results.json 和物种表 species.csv（与本机程序输出同格式，只含软件结果）。',
        '处理完成后才可用。最终结果、Excel 和报告按「含量基准」所选的基准和左侧的报告选项生成；未审的物种标为「未审」，不会隐藏。'
      ],
      action: true,
      when_zh: '审阅完成后导出；中途也可以导出。',
      doc: 'export#files',
      see: ['export#final-results', 'export#native-files']
    },

    // export.js reviewCard: saveReview (Ctrl+S), loadReviewFile (asks first), 新建空白审阅
    // (asks first, S.clearReview keeps the sample), drafts
    'review-file': {
      title_zh: '审阅文件',
      what_zh: [
        '保存审阅文件（Ctrl+S，任何页面）：把人工结论、电荷态结论、备注（含对判别意见和电荷态的备注）、计入总量、标注、手工计算记录、自由浏览的对比谱图（只记时间和极性）、样品信息和审阅人存为 <运行名>.review.json，不含原始数据和处理结果。',
        '载入审阅文件…：载入以前保存的审阅，替换当前的审阅内容（先询问）。另一数据文件的审阅文件中的对比谱图不载入。新建空白审阅：清除当前运行的全部结论、备注、标注、手工计算记录和对比谱图，样品信息保留（先询问）。',
        '审阅内容随时自动存为本机浏览器中的草稿；换电脑、清除浏览器数据或使用隐私窗口时草稿不可用，因此请保存审阅文件。'
      ],
      action: true,
      when_zh: '审阅告一段落时保存；之后要继续审阅或在另一台电脑上导出时载入。',
      doc: 'export#review-file',
      see: ['review#drafts', 'export#review-matching']
    },

    // ------------------------------------------------------------------ 报告模板编辑器 (reporttpl.js)

    // reporttpl.js editor(): takes the export page's place (export.js draw); #tpl-save
    // (save(): name required, not 默认模板, unique, at least one column; selects the template),
    // #tpl-cancel (asks when changed), #tpl-reset (asks; the default content, the name kept)
    'tpl-editor': {
      title_zh: '报告模板编辑器',
      what_zh: [
        '编辑报告模板时，编辑器占据「报告与导出」页。左侧是模板的各部分，右侧是占位符和预览：预览按模板列出报告的结构（标题、标题区、章节及其编号、物种表的列、签名栏），处理完成后占位符换成本次结果的值，之前显示占位符的名称。',
        '保存模板：保存并选为导出报告所用的模板；名称不能为空、不能与其他模板或「默认模板」相同，物种表至少要有一列。取消：不保存，有修改时先询问。恢复默认内容：把各部分恢复为默认模板的内容，名称不变（先询问）。'
      ],
      action: true,
      when_zh: '从「报告模板」中的「编辑…」或「新建…」打开。',
      doc: 'export#template-editor',
      see: ['export#template']
    },

    // reporttpl.js editor() #tpl-g-basic: #tpl-name, #tpl-title, #tpl-header, #tpl-footer;
    // report/template.py fill(); docx_writer _header / footer, pdf_writer page header / footer
    'tpl-basic': {
      title_zh: '名称、标题与页眉页脚',
      what_zh: [
        '模板名称：在列表中显示，也是导出文件名的一部分。报告标题：报告的第一行；「报告与导出」页的标题框不空时用那里的标题。',
        '页眉：每页顶部左侧的一行小字，留空则没有页眉。页脚：每页底部，后接「第 N 页」；留空则只有页码。默认页脚是「{运行} · lcmsdeconv 报告」。四项都可以写占位符。'
      ],
      default_zh: '标题「LC-MS 去卷积结果与审阅报告」，没有页眉，页脚「{运行} · lcmsdeconv 报告」。',
      when_zh: '报告需要固定的标题、文件编号或单位名称时。',
      doc: 'export#template-editor',
      see: ['export#template-placeholders'],
      type_zh: '文本'
    },

    // reporttpl.js editor() #tpl-g-titleblock: .tpl-field (title_fields, canonical order),
    // #tpl-info (info rows, at most 20); report/document.py title block KeyValue
    'tpl-titleblock': {
      title_zh: '标题区',
      what_zh: [
        '标题下的信息表。勾选要显示的项目：运行、文件、文件指纹 (SHA-256)、方法、软件、主要计量基准、审阅人、审阅状态、审阅更新时间、报告生成时间；按这一固定顺序列出。全不勾选且没有附加信息时没有信息表。',
        '附加信息：在这些项目之后再列的行，如批号、样品编号、委托单位；「内容」可以写占位符。最多 20 行；项目和内容都为空的行不写入。'
      ],
      default_zh: '全部项目，没有附加信息。',
      when_zh: '报告需要列出实验室自己的项目（批号、委托方等）或省去某些项目时。',
      doc: 'export#template-editor',
      type_zh: '勾选与表格'
    },

    // reporttpl.js editor() #tpl-g-text: #tpl-intro, #tpl-closing, #tpl-signatures (split on
    // 、,，;； and new lines); report/document.py intro after the title block, closing and the
    // signature table (职责 / 签名 / 日期) after the sections
    'tpl-text': {
      title_zh: '开头、结尾与签名栏',
      what_zh: [
        '开头文字写在标题区之后、第一节之前；结尾文字写在全部章节之后。空一行分段，单个换行在段内换行；可以写占位符。',
        '签名栏：职责的名称，用顿号或逗号分隔，如「编制、审核、批准」，最多 6 项。结尾文字之后是一张「职责｜签名｜日期」表，每个职责一行，签名和日期留空供手写；留空则没有签名栏。'
      ],
      default_zh: '没有开头和结尾文字，没有签名栏。',
      when_zh: '报告需要说明目的、结论声明或审批签名时。',
      doc: 'export#template-editor',
      type_zh: '文本'
    },

    // reporttpl.js sectionList(): .tpl-sec-on (include), .tpl-sec-head (heading, '' = the
    // default), ↑↓; #tpl-numbering chinese / arabic / none; report/template.py section_number
    'tpl-sections': {
      title_zh: '章节',
      what_zh: [
        '报告的九个章节：样品信息与理论值、结果概要、色谱图与峰表、物种结果（最终）、审阅结论与备注、软件判别意见（逐物种）、逐物种详情、人工标注、处理方法与版本。勾选的章节按列表的顺序写入；↑↓ 调整顺序。',
        '标题：留空时用默认标题，可以写占位符。编号：一、二、三、，1. 2. 3.，或不编号；按写入的章节依次编号。正文中提到审阅结论一节时，按它的实际编号和标题写出；省去这一节时不再提到它。',
        '勾选的章节总会写出：没有内容时写一句说明（如「未填写样品信息」）。「逐物种详情」的物种由「逐物种页」选择。不需要的章节取消勾选。'
      ],
      default_zh: '全部章节，按上述顺序，中文编号。',
      when_zh: '报告只需要部分内容，或章节需要按本单位的格式排列和命名时。',
      doc: 'export#template-editor',
      type_zh: '列表'
    },

    // reporttpl.js columnList(): .tpl-col-on, ↑↓ -> species_columns; report/document.py
    // _species_table builds the cells by column id (target only with a sample match)
    'tpl-columns': {
      title_zh: '物种表的列',
      what_zh: [
        '「物种结果（最终）」一节中物种表的列及其顺序：编号、物种、质量 (Da)、RT (min)、面积（表头注明计量基准）、软件 %、最终 %、电荷态、判别、审阅结论、计入总量、样品比对、备注。至少要有一列。',
        '「样品比对」只在填写了样品信息并比对过时显示。不显示「备注」时，表下的说明不再提到备注。只影响 Word 和 PDF 报告；CSV 和 Excel 的列不变。'
      ],
      default_zh: '全部列；没有样品比对时不显示「样品比对」。',
      when_zh: '表格太宽或只需要部分数值时。',
      doc: 'export#template-editor',
      type_zh: '列表'
    },

    // reporttpl.js editor() #tpl-ph: .tpl-ph buttons insert {名称} at the caret of the last
    // focused text field; report/template.py PLACEHOLDERS / fill / placeholder_values
    'tpl-placeholders': {
      title_zh: '占位符',
      what_zh: [
        '占位符是写在大括号中的名称，如 {运行}、{物种数}、{审阅人}，导出报告时换成本次结果的值。可以用于报告标题、页眉、页脚、附加信息的内容、开头和结尾文字。先单击要写入的文字框，再单击占位符按钮插入到光标处；鼠标停在按钮上显示它的含义。',
        '要写出大括号本身，写 {{ 或 }}。未知的名称按原文写出，编辑器和导出的报告都会提示。'
      ],
      action: true,
      when_zh: '标题、页眉页脚或文字需要随每次结果变化时。',
      doc: 'export#template-placeholders'
    },

    // ------------------------------------------------------------------ 结果对比 (compare.js)

    // compare.js addCurrent(): C.snapshot of S.bundle (species rows without adduct forms), name
    // defaultName(), key keyOf() (S.resultKey + the overrides); a result saved already or the
    // 12th set refused with a toast; also 「加入结果对比」 on the 结果 page (results.js drawSummary)
    'cmp-add': {
      title_zh: '加入结果对比',
      what_zh: [
        '把当前结果存为「结果对比」页的一组（A、B、C……），以便与用其他设置处理的结果对比。保存各物种的名称、质量、极性、保留时间、含量、电荷态、判别级别和人工结论，以及方法的全部设置和本次运行的选项；不保存谱图和原始数据。',
        '同一结果（同一数据文件、方法、改动的设置、运行选项和软件版本）只保存一次；最多 12 组。不切换页面，提示中说明是哪一组。'
      ],
      action: true,
      when_zh: '改动设置重新处理之前，先保存当前结果；每次处理后各加入一次，即可在「结果对比」页对比多组结果。',
      doc: 'compare#save',
      see: ['compare#settings', 'compare#table']
    },

    // compare.js setsCard(): .cmp-use (st.chosen), .cmp-name (change -> rename), .cmp-ref
    // (st.ref), .cmp-del (remove, no question); kept in localStorage lcmsdeconv.web.compare
    'cmp-sets': {
      title_zh: '保存的结果',
      what_zh: [
        '列出保存的各组结果。「对比」勾选的组参与对比（取消勾选只是暂不对比）；「名称」可直接修改；「参照」决定含量差和质量差相对于哪一组计算；「删除」从对比中删除这一组（不询问）。',
        '保存的结果存在本机浏览器中，关闭页面后仍保留；浏览器存储不可用时页面提示，请保存对比文件。只改变对比的显示，不改变任何结果和审阅。'
      ],
      default_zh: '新加入的组参与对比；第一组为参照。',
      when_zh: '只想对比其中几组时取消勾选其余各组；以某一组（例如方法原设置的结果）为基准看差异时把它设为参照。',
      doc: 'compare#save',
      see: ['compare#file', 'compare#table'],
      type_zh: '列表'
    },

    // compare.js saveFile() (<run>.compare.json, schema lcmsdeconv.web.compare/1), loadFile ->
    // importData (sets already here or beyond 12 skipped, said in the toast), 「全部删除」 (asks)
    'cmp-file': {
      title_zh: '对比文件',
      what_zh: [
        '保存对比文件：把保存的全部结果存为 <运行名>.compare.json（只含保存的物种数据和设置，不含原始数据）。',
        '载入对比文件…：把文件中的结果加入本页；已在本页的结果和超出 12 组的部分不载入，提示中说明。全部删除：清空本页保存的结果（先询问），已保存的对比文件不受影响。'
      ],
      action: true,
      when_zh: '要在另一台电脑或另一个浏览器中继续对比，或清除浏览器数据之前。',
      doc: 'compare#file',
      see: ['compare#save']
    },

    // compare.js settingsCard(): C.settingsDiff over the chosen sets (lcmsdeconv_version and
    // description left out); runs of other files said in #cmp-runs-note
    'cmp-settings': {
      title_zh: '设置差异',
      what_zh: '列出所选各组之间取值不同的设置：方法文件中的各项（按键，有中文名的同时给出）、处理前改动的项和本次运行的选项（键以 cli. 开头）。数值按值比较，3 与 3.0 视为相同；软件版本号和方法说明不列出。所选结果来自不同的数据文件时另有提示。只是显示，不改变设置。',
      default_zh: '列出全部不同的项。',
      when_zh: '查看各组结果分别用了什么设置，找出造成物种或含量差异的设置。',
      doc: 'compare#settings',
      see: ['settings'],
      type_zh: '表'
    },

    // compare.js overviewCard(): C.match res.sets {n, shared, only}, res.overlap (more than two sets)
    'cmp-overview': {
      title_zh: '概览',
      what_zh: '每组的物种数、在所选全部各组中都有的物种数和只有这一组有的物种数；选了三组以上时另有两两共有的物种数表（第 i 行第 j 列是第 i 组的物种中在第 j 组也有的个数）。按「物种对比」的对应容差计算。',
      default_zh: '按当前所选的组和对应容差计算。',
      when_zh: '先看各组物种的多少和重合程度，再到下面的物种对比中看具体是哪些物种。',
      doc: 'compare#overview',
      see: ['compare#matching'],
      type_zh: '表'
    },

    // compare.js speciesCard(): #cmp-ppm, #cmp-da, #cmp-rt -> st.opts -> C.match (polarity, a
    // mass of the same kind within max(da, ppm), apex within rt or inside the other's bounds
    // ± 0.02 min); kept in localStorage
    'cmp-tol': {
      title_zh: '对应容差',
      what_zh: '决定不同组中的两个物种是否视为同一物种：极性相同，同类型的质量（都有单同位素质量时比较单同位素质量，否则平均质量或同类型的主质量）相差不超过质量容差（ppm）与「至少」（Da）中较宽的一个，保留时间顶点相差不超过 RT 容差或一方的顶点落在另一方的保留时间范围内。只改变对比的显示，不改变结果。',
      default_zh: '30 ppm，至少 0.05 Da；RT 0.25 min（与审阅记录找回其物种的规则相同）。所填值记在本机浏览器中。',
      when_zh: '同一物种在两组中因质量或保留时间略有偏移而分成两行时放宽；不同物种被并成一行时收紧。',
      doc: 'compare#matching',
      see: ['export#review-matching'],
      type_zh: '数值',
      unit: 'ppm、Da、min'
    },

    // compare.js #cmp-view (all / diff / some), #cmp-dpct, #cmp-dppm -> flags(): .cmp-chg
    'cmp-view': {
      title_zh: '显示与差异阈值',
      what_zh: '「显示」选择物种对比表列出哪些物种：全部物种；只看有差异的（不在全部各组中，或某一组的含量差或质量差达到阈值）；只看不在全部结果中的。「含量差 ≥」（百分点）和「质量差 ≥」（ppm）是差异的阈值，达到阈值的差值在表中以红色粗体标出。只改变显示；「导出 CSV」导出当前显示的行。',
      default_zh: '全部物种；含量差 ≥ 1 个百分点，质量差 ≥ 10 ppm。所选记在本机浏览器中。',
      when_zh: '物种很多时只看有差异的物种；关心的变化更小或更大时调整阈值。',
      doc: 'compare#view',
      see: ['compare#table'],
      type_zh: '选项和数值',
      value_of: 'cmp-view'
    },

    // compare.js speciesCard() table: groups sorted by polarity and mass; a cell of the result
    // shown (keyOf) opens the species in 审阅 (species:select)
    'cmp-table': {
      title_zh: '物种对比',
      what_zh: [
        '每行一个物种（按质量和保留时间对应到各组），每组一列：该组中的含量 %，非参照组下方给出相对参照组的含量差（百分点）和质量差（ppm）；该组没有这个物种时为「—」，不在全部各组中的行以橙色显示。鼠标停在格子上显示该组中的物种编号、质量、保留时间、电荷态、判别级别和人工结论。',
        '当前显示的结果在表头标「当前」，它的含量可以单击，在「审阅」页打开该物种。'
      ],
      default_zh: '按极性和质量排序；质量、RT 和名称取参照组的值。',
      when_zh: '查看改动设置后哪些物种出现或消失，含量和质量变化了多少。',
      doc: 'compare#table',
      see: ['compare#matching', 'compare#view'],
      type_zh: '表'
    },

    // compare.js exportCsv(): the rows shown, C.csvRows, UTF-8 with BOM, 12 significant digits
    'cmp-csv': {
      title_zh: '导出 CSV',
      what_zh: '把物种对比表中当前显示的行导出为 <运行名>_结果对比.csv（UTF-8，Excel 可直接打开）：每行一个物种，各组依次给出物种编号、质量、质量差（ppm）、保留时间、含量 % 和含量差（百分点）；该组没有该物种时这几列为空。',
      action: true,
      when_zh: '要把对比结果放进报告或用其他软件处理时。',
      doc: 'compare#csv',
      see: ['compare#view']
    },

    // ------------------------------------------------------------------ 顶栏 (shell.js, theme.js)

    // shell.js buildThemePicker -> LCMS.ui.theme.set (theme.js: 'system' default, stored under
    // lcms.theme; print and exports light)
    'theme-select': {
      title_zh: '外观',
      what_zh: '页面的浅色或深色显示：跟随系统（随操作系统的浅色或深色设置切换，括号中为系统当前的设置）、浅色、深色。只改变屏幕显示；' +
        '保存的图片和导出的报告始终为白底浅色样式，打印页面时也按浅色。所选保存在本机浏览器中，下次打开时沿用。',
      default_zh: '跟随系统。',
      when_zh: '光线较暗时可选深色；截屏放进文档时可选浅色。',
      doc: 'faq#theme',
      type_zh: '选项',
      value_of: 'theme-select'
    }
  };
})();
