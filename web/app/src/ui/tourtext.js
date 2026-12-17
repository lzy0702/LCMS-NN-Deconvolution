/* lcmsdeconv web page: the texts of the operation guide overlay (操作说明), one entry per control
 * group or plot area that has a gesture. Data only: nothing here touches the page at load; the
 * overlay (ui/tour.js) resolves the anchors and draws the cards.
 *
 * Entry: {page (tab name or '*'), id ('<page>.<slug>'), order, anchor (selector list, list of
 * alternative selectors, or function(ctx)), all, within, up, pad, feature(ctx), shown_when(ctx),
 * pre_zh (the step that makes the target appear), title_zh, lines_zh (1-4 lines of plain text and
 * <kbd>…</kbd>), help (an id of LCMS.helpText, or 'setting:<key>'), doc ('page#anchor'), place,
 * mode ('callout' | 'badge'), priority (true: the main working area of its tab, whose card is
 * placed before the others)}. ctx = {tab, store, hasRun, hasBundle, selected, narrow, wide,
 * q(sel)}.
 *
 * Every line states what the code does; the comment above each entry names the code it was
 * checked against. The free viewer's hint line (.vw-hint) and the 2D map's hint lines (.hm-hint,
 * .hm-lhint) are repeated here word for word after each ' = ', so a change there needs the same
 * change here. */
(function () {
  'use strict';
  var LCMS = window.LCMS = window.LCMS || {};

  // prerequisites shared by many entries
  var R0 = '先在「处理」页打开数据文件';
  var B0 = '先在「处理」页完成处理';
  var SEL = '在左侧列表中选择一个物种';
  var LOADED = '页面载入完成后出现';
  var H = '#pane-heatmap ';

  /** True when the selector matches something on the page (the overlay's own query). */
  function has(ctx, sel) {
    return !!(ctx && typeof ctx.q === 'function' && ctx.q(sel));
  }
  /** Spectrum pins of the free viewer: present once the viewer offers addPin(), or once their
   *  controls are on the page. Until then the entries below that use it are left out. */
  function pinsFeature(sel) {
    return function (ctx) {
      var v = LCMS.ui && LCMS.ui.viewer;
      return !!(v && typeof v.addPin === 'function') || has(ctx, sel);
    };
  }
  /** The report template editor (ui/reporttpl.js) takes the export page's place while it is open:
   *  the page's own entries leave the overlay then, and the editor's come in. */
  function editingTemplate() {
    var t = LCMS.ui && LCMS.ui.reportTemplate;
    return !!(t && typeof t.editing === 'function' && t.editing());
  }
  function notEditingTemplate() { return !editingTemplate(); }
  var entries = [
    // ================================================================= every page (top bar)

    // shell.js buildTabs(): tab click -> show(); nav keydown ArrowLeft/ArrowRight; document
    // keydown Alt+Digit1..8 (no typing check, so it also works in text fields). 'nav#tabs': the
    // documentation's index page has a heading with the id tabs as well
    {page: '*', id: 'top.tabs', order: 900, anchor: 'nav#tabs', pad: 2, mode: 'badge',
     title_zh: '页签',
     lines_zh: ['单击页签 = 切换页面',
                '<kbd>Alt</kbd>+<kbd>1</kbd>…<kbd>8</kbd> = 直接切换（输入时也可用）',
                '焦点在页签上时 <kbd>←</kbd> / <kbd>→</kbd> = 切换'],
     doc: 'index#tabs'},
    // shell.js updateSaveState(): empty chip (hidden by .chip:empty) until a run is open; texts
    // 尚无审阅记录 / 审阅草稿（本机） / ● 审阅未保存到文件 / 审阅已保存 hh:mm; document keydown
    // Ctrl/Cmd+S -> exporter.saveReview() on every tab, also while typing
    {page: '*', id: 'top.save', order: 910, anchor: '#save-state', mode: 'badge',
     pre_zh: R0,
     title_zh: '保存状态',
     lines_zh: ['显示审阅是否已保存到文件（草稿自动存在本机浏览器）',
                '<kbd>Ctrl</kbd>+<kbd>S</kbd> = 保存审阅文件（任何页面）'],
     help: 'review-file'},
    // shell.js buildThemePicker(): label.theme-pick > #theme-select 跟随系统 / 浅色 / 深色;
    // theme.js: saved images and printing always use the light style
    {page: '*', id: 'top.theme', order: 930, anchor: '#theme-select', up: 'label', mode: 'badge',
     title_zh: '外观',
     lines_zh: ['跟随系统 / 浅色 / 深色',
                '保存的图片和打印总是浅色'],
     help: 'theme-select'},
    // ui/tour.js: #tour-open toggles; ? and F1 toggle; Esc, 「关闭」 or a click on the dimmed page
    // closes; Alt+1..8 switch tabs while it is open and the overlay follows
    {page: '*', id: 'top.tour', order: 920, anchor: '#tour-open', mode: 'badge',
     title_zh: '操作说明',
     lines_zh: ['单击或按 <kbd>?</kbd> / <kbd>F1</kbd> = 打开本页的操作说明',
                '再按一次、<kbd>Esc</kbd> 或单击暗处 = 关闭',
                '打开时 <kbd>Alt</kbd>+<kbd>1</kbd>…<kbd>7</kbd> = 查看其他页的说明'],
     doc: 'index#operation-guide'},

    // ================================================================= 处理 (process)

    // process.js drawInput(): #btn-choose-run 「选择 mzML / mzMLb 文件…」 / 「更换数据文件…」,
    // #dropzone drop -> setRunFile(); while busy both are disabled and a drop only shows a toast;
    // helptext 'file-run': once read in, 自由浏览 and 二维图 show the raw data
    {page: 'process', id: 'process.input', order: 10, anchor: '#dropzone', place: 'right',
     priority: true,
     pre_zh: LOADED,
     title_zh: '打开数据文件',
     lines_zh: ['单击「选择 mzML / mzMLb 文件…」或把文件拖入虚线框',
                '读入后即可在「自由浏览」「二维图」查看，不必先处理',
                '处理中不能更换（先「取消」）'],
     help: 'file-run'},
    // process.js drawRunInfo(): #run-info is empty until a file is chosen; then 正在读取… or the
    // kv card (扫描、保留时间、m/z 范围、色谱、估计内存) and, when the engine dropped the run,
    // #btn-run-reopen 「重新读入数据文件」
    {page: 'process', id: 'process.runinfo', order: 15, anchor: '#run-info', mode: 'badge',
     pre_zh: '打开数据文件后出现',
     title_zh: '数据概况',
     lines_zh: ['读入后显示扫描数、保留时间和 m/z 范围、色谱和估计内存',
                '数据需重新读入时：单击「重新读入数据文件」'],
     help: 'file-run'},
    // runchrom.js toolbar(): #rc-mode 查看 / 选择处理范围 / 配对 UV–TIC 峰 (pair mode needs a TIC
    // and a UV trace); #rc-polarity, #rc-uv-channel where the run has more than one; #rc-uv-time
    // 原始 / 对齐到 MS (enabled once a delay is known)
    {page: 'process', id: 'process.runchrom-bar', order: 16, anchor: '#runchrom-root .rc-toolbar', mode: 'badge',
     pre_zh: '打开数据文件后出现',
     title_zh: '色谱操作',
     lines_zh: ['查看 / 选择处理范围 / 配对 UV–TIC 峰 = 在图上拖动或单击的作用',
                'UV 时间：原始 / 对齐到 MS（已知 UV 与 MS 的时间差时）',
                '运行有两种极性或多条 UV 曲线时：选 TIC 极性、UV 通道'],
     help: 'runchrom', doc: 'input#run-chrom'},
    // runchrom.js makePlots(): TIC and UV share SYNC (zoom and cursor); onRangeSelect (range
    // mode: plain drag, setRangeMode; else Shift+drag) -> setWindow; onClick in pair mode ->
    // apex() near the click -> pending point / pair; plots.js toolbars (保存图片 ▾, 导出数据,
    // 添加标注, 后退缩放, 重置缩放)
    {page: 'process', id: 'process.runchrom', order: 17, anchor: '#runchrom-root .rc-plots',
     pre_zh: '打开数据文件后出现',
     title_zh: 'TIC 与 UV',
     lines_zh: ['拖动 = 放大（上下拖动 = 纵轴），双击 = 复原；两图一起缩放',
                '选择处理范围时：拖动（或任何时候 <kbd>Shift</kbd>+拖动）= 设定本次运行的处理范围',
                '配对时：单击 UV 峰、再单击 TIC 上同一物质的峰 = 一对（取点击处附近的峰顶）',
                '工具栏：保存图片、导出数据、添加标注、后退缩放、重置缩放'],
     help: 'runchrom', doc: 'input#run-chrom'},
    // runchrom.js paintRange(): #rc-win-start, #rc-win-end (change -> setWindow), #rc-win-clear
    // -> settings.reset('cli.rt_window'); paintPairs(): 删除 per row, #rc-apply-delay ->
    // saturation.uv_delay_min = mean, #rc-clear-pairs, #rc-pending-cancel
    {page: 'process', id: 'process.runchrom-pairs', order: 18, anchor: '#runchrom-root .rc-range, #runchrom-root .rc-pairs', all: true,
     mode: 'badge',
     pre_zh: '打开数据文件后出现',
     title_zh: '处理范围与峰配对',
     lines_zh: ['填写起点、终点 = 处理范围；「清除」= 改用方法的分析时间窗',
                '「应用为 UV 与 MS 的时间差」= 写入各对的平均值',
                '「删除」= 去掉一对；「清除配对」= 全部去掉'],
     help: 'runchrom-pairs', doc: 'input#run-chrom'},
    // process.js filePick() rows .file-pick: UV 数据（可选）, 名称别名（可选） (hint 「每行「原文字=
    // 显示文字」；只在本页使用，不保存」), 未标极性的扫描按 (#assume-polarity); 「选择…」/
    // 「更换…」, 「移除」; helptext 'file-uv': a two-column text file added as the UV trace
    {page: 'process', id: 'process.extras', order: 20, anchor: '#process-input .file-pick', all: true,
     pre_zh: LOADED,
     title_zh: '可选输入',
     lines_zh: ['UV 数据：另附一份 UV 色谱（两列文本）',
                '名称别名：每行「原文字=显示文字」，只在本页使用',
                '未标极性的扫描按：文件没有标出极性时选择'],
     help: 'file-uv'},
    // process.js drawBar(): #btn-process (title lists what is missing, joined by '；'), keydown
    // Ctrl/Cmd+Enter on the process tab -> start(); #btn-cancel title 「取消处理（处理引擎会重新
    // 启动）」; chips 引擎 / 数据 / 方法; after a failed engine start 「重试启动」 -> boot()
    {page: 'process', id: 'process.run', order: 30, anchor: '#process-bar', place: 'bottom',
     pre_zh: LOADED,
     title_zh: '开始处理',
     lines_zh: ['单击「开始处理」或按 <kbd>Ctrl</kbd>+<kbd>Enter</kbd>',
                '不可用时，指向按钮可看还缺什么',
                '「取消」= 停止处理（引擎会重新启动）',
                '引擎启动失败时：「重试启动」= 再启动一次'],
     doc: 'index#quick-start'},
    // process.js drawMethods(): before the engine lists methods #process-method holds only the hint
    // 「引擎启动后列出方法…」; #method-select change -> selectMethod() (the settings are filled
    // again from the method); drawMethodInfo(): details 「查看方法文件（YAML）」
    {page: 'process', id: 'process.method', order: 40, anchor: '#process-method',
     shown_when: function (ctx) { return has(ctx, '#method-select'); },
     pre_zh: '处理引擎就绪后出现',
     title_zh: '方法',
     lines_zh: ['选择方法 = 下方设置换成该方法的值',
                '「查看方法文件（YAML）」= 展开方法全文'],
     help: 'method-select'},
    // settings.js buildHead(): #set-search (label, key or help text; matching groups open),
    // #set-show-advanced 「显示高级设置」, .set-reset-all 「全部恢复为方法值」 -> settings.reset()
    {page: 'process', id: 'process.settings', order: 50, anchor: '#settings-root .settings-head',
     pre_zh: '选择方法后出现',
     title_zh: '查找与恢复设置',
     lines_zh: ['「查找设置…」= 按名称、键名或说明筛选',
                '「显示高级设置」= 同时列出高级设置',
                '「全部恢复为方法值」= 撤销全部改动'],
     help: 'set-show-advanced'},
    // settings.js draw(): details.set-group (first open), summary 「n 项」「已改 n」; labelEl() ●
    // for a changed row; metaEl() 「恢复」 -> settings.reset(key), "?" help, 「文档」 link to the
    // docs section
    {page: 'process', id: 'process.setrow', order: 60, anchor: '#settings-root details.set-group[open] .set-row',
     pre_zh: '展开任一设置分组后出现',
     title_zh: '单项设置',
     lines_zh: ['单击分组标题 = 展开或折叠',
                '改过的项标有 ●，「恢复」= 恢复为方法中的值',
                '「?」= 显示该项说明；「文档」= 打开说明页的对应一节'],
     doc: 'settings'},
    // settings.js tx row (regions.tic_exclude, group 区域): #tx-add 「+ 添加离子」, #tx-add-range
    // 「+ 添加 m/z 范围」, #tx-presets 「预设 ▾」, #tx-suggest 「背景离子建议」, #tx-json-btn
    // 「JSON」, #tx-clear 「清空」 (first click arms 「确认清空？」)
    {page: 'process', id: 'process.tx', order: 70, anchor: '#settings-root .set-row.tx-row',
     pre_zh: '展开设置中的「区域」分组后出现',
     title_zh: '从 TIC 中排除的离子',
     lines_zh: ['「+ 添加离子」「+ 添加 m/z 范围」= 新增一行',
                '「预设 ▾」常见添加剂和污染物；「背景离子建议」从数据中查找',
                '「JSON」= 以文本查看或粘贴整个列表',
                '「清空」= 删除全部（再单击「确认清空？」）'],
     help: 'setting:regions.tic_exclude'},
    // ---------------------------------------------------------------- 样品信息 (sample.js)
    // draw() builds the form of one kind (form.kind) into #sample-root: the first row, then that
    // kind's fields, 附加组成 and 文献质量 (not for 期望质量), 比对容差, and #sample-result. Every
    // control of the editor lies in one entry below; the "?" beside each opens its LCMS.helpText
    // entry (section 样品信息), which 「详细说明」 opens too.

    // draw(): row #sample-kind (KINDS: 分子式、核酸：序列、核酸：碱基组成、肽段：序列、肽段：氨基酸
    // 组成、期望质量; change -> draw() with that kind's fields), #sample-name, 「清除」 -> resetForm()
    // (the filled-in contents; type, backbone, 「* 的含义」, ends of peptides, mass kinds and the
    // tolerance stay); onEdit() -> compute() (once the engine is free); calc-note 「以上为计算值，
    // 仅供比对；样品信息不改变处理结果。」
    {page: 'process', id: 'process.sample', order: 80, anchor: '#sample-kind', up: '.row',
     pre_zh: LOADED,
     title_zh: '样品信息（可选）',
     lines_zh: ['「类型」= 换成该类型的栏目：分子式、序列、组成或期望质量',
                '「名称」可选，只作标识；「清除」= 清空所填内容',
                '填写后即算出理论值，仅供比对，不改变处理结果'],
     help: 'sample:kind'},
    // draw() kind formula: field 分子式 #sample-formula (hint 中性分子的元素组成); helptext
    // 'sample:formula' (case-sensitive symbols, () groups, + - ·)
    {page: 'process', id: 'process.sample-formula', order: 81, anchor: '#sample-formula', up: '.field', mode: 'badge',
     pre_zh: '类型选「分子式」后出现',
     title_zh: '分子式',
     lines_zh: ['中性分子的元素组成，例如 C10H13N5O4',
                '元素符号区分大小写；可用括号和 +、-、·'],
     help: 'sample:formula'},
    // draw() kind formula: row with checkbox #sample-transformations 「列出常见转化产物」 (form
    // .transformations; off sends "transformations": "none") and, while it is on, smGroupBox()
    // details#sample-smg 「保护或活化基团」 (a tick #sample-smg-<id> per lib.small_molecule_groups
    // entry -> form.sm_groups, sent as "groups"); helptext 'sample:transformations', 'sample:sm-groups'
    {page: 'process', id: 'process.sample-transform', order: 81.5,
     anchor: '#sample-root > .row:has(#sample-transformations), #sample-smg', all: true, mode: 'badge',
     pre_zh: '类型选「分子式」后出现',
     title_zh: '转化产物与基团',
     lines_zh: ['勾选 = 相关产物中列出常见转化产物（+O、−2H、+H2O、脱甲基、脱卤等）',
                '「保护或活化基团」= 目标分子带有的 Boc、TBS、Bpin 等，勾选后列出脱去或转化的产物'],
     help: 'sample:transformations'},
    // draw() isOligo: row 骨架 #sample-backbone (sequence: 自动（按序列）/ DNA / RNA; composition:
    // DNA / RNA), 5′ 端 #sample-5p and 3′ 端 #sample-3p (fillEndSelect: 羟基 OH, 磷酸 phosphate,
    // optgroups 库中端基 and 自定义端基), 「新建…」 #sample-5p-new / #sample-3p-new (endNewBtn:
    // addEndRow(Mod5 / Mod3, smiles), chosen for that end, focus in its value); a user end group
    // chosen for an end: .eg-bound 「5′ 端自定义端基」 with its egRow() right under the row
    {page: 'process', id: 'process.sample-oligo', order: 82,
     anchor: '#sample-root > .row:has(#sample-backbone), #sample-root > .eg-bound', all: true, mode: 'badge',
     pre_zh: '类型选「核酸：序列」或「核酸：碱基组成」后出现',
     title_zh: '骨架与末端',
     lines_zh: ['「骨架」= 普通字母按 DNA 还是 RNA 计算；序列可选「自动」',
                '「5′ 端」「3′ 端」= 羟基、磷酸、库中端基或自定义端基',
                '「新建…」= 新建自定义端基并选为该端，在该端下方定义'],
     help: 'sample:ends'},
    // draw() oligo_sequence: field 「* 的含义」 #sample-linkage (LINKAGE: * = 硫代（PS），未标出的为
    // 磷酸二酯（PO） / * = 磷酸二酯（PO），未标出的为硫代（PS）); helptext 'sample:linkage': a PS
    // linkage has one S for one O (about +16 Da per linkage)
    {page: 'process', id: 'process.sample-linkage', order: 83, anchor: '#sample-linkage', up: '.field', mode: 'badge',
     pre_zh: '类型选「核酸：序列」后出现',
     title_zh: '* 的含义',
     lines_zh: ['* 标出的是硫代（PS）还是磷酸二酯（PO）：按来源选择',
                '选错时每个连接相差约 16 Da'],
     help: 'sample:linkage'},
    // draw() oligo_sequence: field 「序列 5′→3′」 #sample-sequence, its [data-msg="sequence"] box
    // (renderMessages(): 「定义端基 '…'…」 .eg-define for an unknown word at an end -> defineEnd()),
    // #sample-seqhints (seqHints(): #sample-to-starpo 「改为 * = 磷酸二酯（PO）」), #sample-seqpreview
    // (renderPreview(): a chip per residue, the PS / PO / ? links, end chips, details 「记号对照」;
    // tokenLine(): an unknown word at an end is a button -> defineEnd(), a row in 端基定义),
    // field 「PS 连接数」 #sample-ps (hint 序列未用 * 标出硫代位置时填写) or #sample-ps-note under
    // * = PO, the hint with the link 「可用的记号」
    {page: 'process', id: 'process.sample-seq', order: 84,
     anchor: '#sample-root > .field:has(> #sample-sequence[aria-label="序列 5′→3′"]), ' +
             '#sample-root > .field:has(> #sample-sequence[aria-label="序列 5′→3′"]) + [data-msg="sequence"], ' +
             '#sample-seqhints, #sample-seqpreview, #sample-root > .field:has(> #sample-ps), #sample-ps-note, ' +
             '#sample-root > p.hint:has(> a[data-doc="sample#oligo-tokens"])',
     all: true,
     pre_zh: '类型选「核酸：序列」后出现',
     title_zh: '序列 5′→3′',
     lines_zh: ['输入单字母（A*C*G*T）或记号（dA dC、mA*fC、dMeC…）',
                '下方显示读法：每个残基一格，标出 PS / PO 连接和端基',
                '开头或末尾不认识的名称：单击 = 在「端基定义」中新建一行',
                '「PS 连接数」= 序列没有用 * 标出硫代时填写个数'],
     help: 'sample:sequence'},
    // draw() oligo_composition: field 碱基数 #sample-bases (compInput() per letter of the backbone,
    // empty = 0; label PS #sample-ps), field 其他残基 #sample-comp-other (placeholder 例如 dMeC 4,
    // mA 2)
    {page: 'process', id: 'process.sample-comp', order: 85,
     anchor: '#sample-root > .field:has(> #sample-bases), #sample-root > .field:has(> #sample-comp-other)', all: true,
     mode: 'badge',
     pre_zh: '类型选「核酸：碱基组成」后出现',
     title_zh: '碱基组成',
     lines_zh: ['四种普通核苷酸各自的个数和 PS 连接数（空格计为 0）',
                '「其他残基」= 修饰核苷酸等的记号和个数，如 dMeC 4'],
     help: 'sample:composition'},
    // draw(): field .eg-field 端基定义 (oligo_sequence, or a composition with definitions no end
    // has chosen): #sample-endgroups, an egRow() each (名称, 定义方式 END_TYPES SMILES / R 的分子式 /
    // 净增组成 / 库中端基 / 只给质量, 定义, 「删除」 -> removeRow()), #sample-eg-add 「添加端基定义」
    // -> addEndRow(); renderMessages(): under each row defText() (净增 …, 单同位素 / 平均) or its
    // errors
    {page: 'process', id: 'process.sample-endgroups', order: 86, anchor: '#sample-root > .eg-field', mode: 'badge',
     pre_zh: '类型选「核酸：序列」后出现',
     title_zh: '端基定义',
     lines_zh: ['为序列中写出的名称（如 GalNAc）给出结构、组成或质量',
                '定义方式：SMILES、R 的分子式、净增组成、库中端基或只给质量',
                '「添加端基定义」= 新增一行；「删除」= 删去这一行',
                '行下给出算出的净增组成和质量，或错误所在'],
     help: 'sample:endgroups'},
    // draw() oligo_sequence: .paste-head with pasteBox() details#sample-paste 「从论文表格粘贴（名称、
    // 序列、质量）」: #sample-paste-text, #sample-paste-parse 「读取表格行」 -> parsePaste(),
    // #sample-paste-convsel 「* 的含义」 and #sample-paste-kind 「表中质量」 (自动 or chosen; a change
    // reads again); renderPaste(): per row 表中质量, 计算值, 计算 − 表中 and 「使用此行」 -> useRow()
    // (名称, 序列, 文献质量, the ends back to OH, 「* 的含义」 when the table shows it; an undefined end
    // word gets a row in 端基定义 with 「采用表中推得的质量」)
    {page: 'process', id: 'process.sample-paste', order: 87, anchor: '#sample-root > .paste-head',
     pre_zh: '类型选「核酸：序列」后出现',
     title_zh: '从论文表格粘贴',
     lines_zh: ['单击标题展开，粘贴表格行（可连表头、表注），单击「读取表格行」',
                '「* 的含义」「表中质量」= 读法：自动判断或指定',
                '每行列出表中质量、计算值和两者之差',
                '「使用此行」= 填入名称、序列和文献质量；缺定义的端基另起一行'],
     help: 'sample:paste'},
    // draw() peptide kinds: row N 端 #sample-nterm (游离 H / 乙酰化 acetyl), C 端 #sample-cterm
    // (游离酸 OH / 酰胺 amide), 二硫键 #sample-ss; peptide_sequence: field 「序列 N→C」
    // #sample-sequence (hint: 单字母或三字母代码 … H-/Ac- 和 -OH/-NH2 会被识别);
    // peptide_composition: field 氨基酸个数 #sample-aa (compInput() per AA, title the
    // three-letter code)
    {page: 'process', id: 'process.sample-peptide', order: 88,
     anchor: '#sample-root > .row:has(#sample-nterm), #sample-root > .field:has(> #sample-sequence[aria-label="序列 N→C"]), ' +
             '#sample-root > .field:has(> #sample-aa)',
     all: true, mode: 'badge',
     pre_zh: '类型选「肽段：序列」或「肽段：氨基酸组成」后出现',
     title_zh: '肽段',
     lines_zh: ['N 端、C 端的形式和二硫键个数',
                '序列按 N→C 写单字母或三字母代码；H-、Ac-、-OH、-NH2 读作末端',
                '组成：20 种常见氨基酸各自的个数'],
     help: 'sample:peptide-sequence'},
    // draw() peptide kinds: row 合成工艺 #sample-synthesis (schemeOptions(): Fmoc/tBu（默认）、
    // Boc/Bzl、未知（由杂质推测）) with #sample-synthesis-hint, and pgBox() details#sample-pg
    // 「其它保护基」 (a tick #sample-pg-<id> per optional group -> form.protecting_groups);
    // helptext 'sample:synthesis', 'sample:protecting-groups'
    {page: 'process', id: 'process.sample-synthesis', order: 88.5,
     anchor: '#sample-root > .row:has(#sample-synthesis), #sample-pg', all: true, mode: 'badge',
     pre_zh: '类型选「肽段：序列」或「肽段：氨基酸组成」后出现',
     title_zh: '合成工艺与保护基',
     lines_zh: ['「合成工艺」= 保护基体系：Fmoc/tBu（默认）、Boc/Bzl，或未知时由杂质推测',
                '「其它保护基」= 正交保护等不在默认列表的基团，勾选后列出其未脱尽的产物'],
     help: 'sample:synthesis'},
    // draw() kind protein: .ch-field 链 with #sample-chains, a chainRow() each (名称, 份数,
    // 糖基化位点, 「删除」, the sequence box under them) and #sample-chain-add 「添加链」; row
    // 二硫键 #sample-ss, 糖基化 #sample-glycostate (糖基化（按主糖型计）/ PNGase F 脱糖（Asn→Asp）/
    // 无糖基), 主糖型 #sample-glycan (lib.glycans by class); glycanBox() details#sample-glycans
    // 「列出的糖型」 (a tick #sample-gl-<id> each -> form.glycans)
    {page: 'process', id: 'process.sample-protein', order: 88.6,
     anchor: '#sample-root > .ch-field, #sample-root > .row:has(#sample-glycostate), ' +
             '#sample-root > .paste-head:has(#sample-glycans)',
     all: true, mode: 'badge',
     pre_zh: '类型选「蛋白：多条链（单抗、ADC）」后出现',
     title_zh: '蛋白的链与糖型',
     lines_zh: ['每种链一行：序列、「份数」和「糖基化位点」个数',
                '完整 IgG：重链 2 份、每份 1 个位点，轻链 2 份',
                '「糖基化」「主糖型」= 位点上按哪种糖型计（或脱糖、无糖基）',
                '「列出的糖型」= 相关形式中列出哪些糖型的组合'],
     help: 'sample:chains'},
    // draw() kind protein: payloadBox() details#sample-payload 「载荷（抗体偶联药物，ADC）」:
    // #sample-payload-kind (分子式 / 质量 (Da) / 多肽序列 / 核酸序列), #sample-payload-value,
    // #sample-payload-masskind (a mass), #sample-payload-attach (lib.payload_attachments),
    // #sample-maxdar; the match then gives 载荷分布（DAR） and 糖型分布
    {page: 'process', id: 'process.sample-payload', order: 88.7,
     anchor: '#sample-root > .paste-head:has(#sample-payload)', mode: 'badge',
     pre_zh: '类型选「蛋白：多条链（单抗、ADC）」后出现',
     title_zh: '载荷（ADC）',
     lines_zh: ['一个载荷的分子式、质量，或它自身的序列',
                '「连接方式」= 成键对质量的影响（半胱氨酸 +H、赖氨酸 −H2O）',
                '目标分子为未偶联形式；相关形式列出 DAR 1…n',
                '比对后给出平均载荷数（DAR）与分布'],
     help: 'sample:payload'},
    // draw() kind mass: row 期望质量 #sample-mass (Da), 质量类型 #sample-masskind (平均质量 /
    // 单同位素质量); helptext 'sample:mass': only this mass is compared
    {page: 'process', id: 'process.sample-mass', order: 89, anchor: '#sample-root > .row:has(#sample-mass)', mode: 'badge',
     pre_zh: '类型选「期望质量」后出现',
     title_zh: '期望质量',
     lines_zh: ['中性分子的质量（Da）及其类型：平均或单同位素',
                '与结果比对时只用这一种质量'],
     help: 'sample:mass'},
    // draw() peptide and nucleic-acid kinds: field .cj-field 缀合物/连接臂 with #sample-conjugates,
    // a conjRow() each (库中的缀合物, ×个数, 「删除」) and #sample-cj-add 「添加缀合物/连接臂」 ->
    // addConjRow(); under each row its net formula, monoisotopic mass and note
    {page: 'process', id: 'process.sample-conjugates', order: 89.5, anchor: '#sample-root > .cj-field',
     mode: 'badge',
     pre_zh: '类型选核酸或肽段后出现',
     title_zh: '缀合物/连接臂',
     lines_zh: ['脂肪酸支链、AEEA/γGlu 间隔臂、马来酰亚胺连接臂、螯合剂、GalNAc 等',
                '每行选一个基团并给出个数，其组成计入目标分子',
                '相关形式中列出未偶联、少一个单元和该基团自身的常见杂质'],
     help: 'sample:conjugates'},
    // draw() k !== 'mass': field 附加组成 #sample-extra (hint 缀合物、保护基或序列写法表示不了的
    // 修饰，加到组成上（以 - 开头的部分减去）)
    {page: 'process', id: 'process.sample-extra', order: 90, anchor: '#sample-extra', up: '.field', mode: 'badge',
     pre_zh: '类型选「期望质量」以外的类型时出现',
     title_zh: '附加组成',
     lines_zh: ['缀合物、保护基等另加到组成上（以 - 开头的部分减去）'],
     help: 'sample:extra'},
    // draw() k !== 'mass': field 文献质量 #sample-refmass, #sample-refkind (平均质量 / 单同位素质量);
    // refCell(): 「计算 − 文献 = … Da（… ppm）」, 相符 or 超出容差
    {page: 'process', id: 'process.sample-ref', order: 91, anchor: '#sample-refmass', up: '.field', mode: 'badge',
     pre_zh: '类型选「期望质量」以外的类型时出现',
     title_zh: '文献质量',
     lines_zh: ['论文或合成单给出的质量及其类型（平均或单同位素）',
                '理论值中并列给出「计算 − 文献」之差和是否相符'],
     help: 'sample:refmass'},
    // draw(): field 比对容差 #sample-tol (placeholder 默认), #sample-tolunit Da / ppm; change ->
    // matchSoon() (once there is a result)
    {page: 'process', id: 'process.sample-tol', order: 92, anchor: '#sample-tol', up: '.field', mode: 'badge',
     pre_zh: LOADED,
     title_zh: '比对容差',
     lines_zh: ['与结果中物种质量比对的容差（Da 或 ppm）；留空用默认值',
                '处理完成后，改动即重新比对'],
     help: 'sample:tol'},
    // showResult(): #sample-result (hidden until a spec is filled in): .masses 单同位素 / 平均 /
    // 最高同位素峰 (+ refCell()), 分子式, patternSvg(), the errors and warnings no field takes,
    // details 「相关形式 n 个（计算值，仅供比对）」; showMessage(): 正在计算…, an error with
    // details 「详细信息」
    {page: 'process', id: 'process.sample-result', order: 93, anchor: '#sample-result > :not(#sample-matches, .calc-note)',
     all: true, mode: 'badge',
     pre_zh: '填写样品信息后出现',
     title_zh: '理论值',
     lines_zh: ['计算出的质量；有组成时另给分子式和同位素分布',
                '「相关形式」= 展开相关产物的质量（计算值，仅供比对）',
                '填写了文献质量时并列给出「计算 − 文献」之差'],
     doc: 'sample#theory'},
    // showResult(): #sample-matches inside the result (hint 「处理完成后，在此列出与理论值相符的
    // 物种。」 before processing); showMatches(): a link per match -> species:select and
    // shell.show('review')
    {page: 'process', id: 'process.sample-match', order: 94, anchor: '#sample-matches', mode: 'badge',
     pre_zh: '填写样品信息后出现',
     title_zh: '匹配的物种',
     lines_zh: ['处理完成后列出与理论值相符的物种',
                '单击物种 = 在「审阅」中打开'],
     doc: 'sample#compare'},

    // ================================================================= 结果 (results)

    // results.js drawSummary(): details#col-picker 「列」 with 「恢复默认」; #basis-switch
    // 基本形式 / 全部形式（合并） (only when the result has both; display only); #run-judgements
    // with 「说明」 links, plain ones folded in 「软件提示 n 条」; 「运行警告 n 条」
    {page: 'results', id: 'results.summary', order: 10, anchor: '#results-summary',
     pre_zh: B0,
     title_zh: '结果概览',
     lines_zh: ['「列」= 选择表中显示的列',
                '含量基准：基本形式 / 全部形式（合并）',
                '判别意见的「说明」= 打开解释；「软件提示」单击展开',
                '判别意见后的「✎ 备注」= 写审阅备注'],
     help: 'col-picker'},
    // filters.js draw(): #flt-text, 含量 ≥, RT, 质量, 极性 (both polarities only), 判别, 审阅,
    // 源内碎片 (only with candidates), switches 隐藏加合物形式行 / 只看与样品相符 / 隐藏已否决,
    // #flt-reset 「重置筛选」, #flt-batch 「批量判定…」; the review list follows the same filters
    {page: 'results', id: 'results.filters', order: 20, anchor: '#results-filters', place: 'bottom',
     pre_zh: B0,
     title_zh: '筛选',
     lines_zh: ['搜索 = 名称、质量、编号或备注；也作用于「审阅」列表',
                '按含量、RT、质量、判别、审阅状态和源内碎片候选筛选',
                '开关：隐藏加合物形式行、只看与样品相符、隐藏已否决',
                '「重置筛选」= 全部恢复；「批量判定…」= 一次设定结论（可撤销）'],
     help: 'flt-text'},
    // results.js drawTable(): th click sorts ascending -> descending -> off (not the columns
    // _include 计入总量 and _comment 审阅备注); row click / Enter ->
    // select + show review; ArrowUp/ArrowDown/Home/End move the row focus; .jmore 「+N」 title
    // lists every judgement
    {page: 'results', id: 'results.table', order: 30, anchor: '#species-table',
     priority: true,
     pre_zh: B0,
     title_zh: '物种表',
     lines_zh: ['单击列标题 = 升序 → 降序 → 取消排序（「计入总量」「审阅备注」除外）',
                '单击一行或按 <kbd>Enter</kbd> = 在「审阅」中打开',
                '<kbd>↑</kbd> / <kbd>↓</kbd> / <kbd>Home</kbd> / <kbd>End</kbd> = 在行间移动',
                '指向「+N」= 查看全部判别意见'],
     doc: 'review#results-page'},
    // results.js drawPeakTables(): 「色谱峰表」, one details per table (first open)
    {page: 'results', id: 'results.peaks', order: 40, anchor: '#peak-tables', mode: 'badge',
     pre_zh: B0,
     title_zh: '峰表',
     lines_zh: ['单击峰表标题 = 展开或折叠'],
     doc: 'review#results-page'},
    // results.js review-match notice (id results-review-match-unmatched): 「对应到 #id」 (with a
    // species selected; asks first) and 「删除」 (asks first)
    {page: 'results', id: 'results.unmatched', order: 50, anchor: '#pane-results .notice[id$="-unmatched"]',
     mode: 'badge',
     pre_zh: '载入的审阅记录对应不到物种时出现',
     title_zh: '未对应的审阅记录',
     lines_zh: ['「对应到 #…」= 交给当前选中的物种（先询问）',
                '「删除」= 移除这条记录（先询问）'],
     doc: 'export#review-file'},
    // results.js emptyNote(): .stale-note with S.stale.reason_zh and a button 「去「处理」页重新处理」
    // (「去「处理」页重新读入数据」 after run:closed) -> shell.show('process')
    {page: 'results', id: 'results.stale', order: 5, anchor: '#pane-results .stale-note', mode: 'badge',
     pre_zh: '处理结果被清除后出现',
     title_zh: '结果已清除',
     lines_zh: ['说明结果为何被清除；审阅记录保留，重新处理后对应回去',
                '「去「处理」页重新处理」或「…重新读入数据」= 转到「处理」页'],
     doc: 'faq#engine-notices'},

    // ================================================================= 审阅 (review)

    // results.js drawList(): item click -> select(); review keydown J/ArrowDown next, K/ArrowUp
    // previous; #rl-unreviewed 「只看未审」; the list follows the 结果 page's filters and order.
    // The aside is always on the page, so the entry waits for a result.
    {page: 'review', id: 'review.list', order: 10, anchor: '#review-list', place: 'right',
     priority: true,
     shown_when: function (ctx) { return !!(ctx && ctx.hasBundle); },
     pre_zh: B0,
     title_zh: '物种列表',
     lines_zh: ['单击物种 = 查看；<kbd>J</kbd> / <kbd>↓</kbd> 下一个，<kbd>K</kbd> / <kbd>↑</kbd> 上一个',
                '「只看未审」= 只列出未审阅的物种',
                '列表跟随「结果」页的筛选与排序'],
     help: 'rl-unreviewed'},
    // results.js drawList() and drawPanel(): without a result after results:cleared the list and the
    // panel each hold emptyNote('small')
    {page: 'review', id: 'review.stale', order: 5, anchor: '#pane-review .stale-note', all: true, mode: 'badge',
     pre_zh: '处理结果被清除后出现',
     title_zh: '结果已清除',
     lines_zh: ['结论、备注和标注都保留，重新处理后对应回去',
                '单击提示中的按钮 = 转到「处理」页'],
     doc: 'faq#engine-notices'},
    // results.js drawPanel(): div.prevnext #review-prev / #review-next (titles K 或 ↑ / J 或 ↓);
    // div.hm-goto #review-heatmap -> heatmap:show {species_id, kind} with #review-heatmap-kind
    {page: 'review', id: 'review.nav', order: 20, anchor: '#review-panel [data-tour="review-nav"]', all: true,
     pre_zh: SEL,
     title_zh: '切换与二维图',
     lines_zh: ['「← 上一个」「下一个 →」= 同 <kbd>K</kbd> / <kbd>J</kbd>',
                '「在二维图中查看」= 在所选的二维图中放大到该物种'],
     help: 'review-heatmap'},
    // results.js verdictButtons(): 1 确认, 2 否决, 3 存疑, 0 清除 (also review keydown digits);
    // #review-auto: after a verdict (not 清除) step to the next unreviewed species
    {page: 'review', id: 'review.verdict', order: 30, anchor: '#review-panel [data-tour="review-verdict"]',
     all: true, place: 'left', priority: true,
     pre_zh: SEL,
     title_zh: '人工结论',
     lines_zh: ['单击或按 <kbd>1</kbd> 确认、<kbd>2</kbd> 否决、<kbd>3</kbd> 存疑、<kbd>0</kbd> 清除',
                '打开下方开关 = 给出结论后跳到下一个未审物种'],
     help: 'review-verdict'},
    // results.js drawPanel(): seg 默认 / 计入 / 不计入 -> S.setInclude(); #include-effective
    // 当前：计入 / 当前：不计入; keydown T -> toggleInclude() (opposite of the effective value);
    // hint: 默认 = 否决的不计入，其余计入，只用于「按审阅结果重算」
    {page: 'review', id: 'review.include', order: 40, anchor: '#review-panel [data-tour="review-include"]',
     place: 'left',
     pre_zh: SEL,
     title_zh: '计入总量',
     lines_zh: ['默认 / 计入 / 不计入；<kbd>T</kbd> = 切换计入与否',
                '默认：否决的不计入，其余计入',
                '只影响「按审阅结果重算」的百分比'],
     help: 'review-include'},
    // results.js drawPanel(): .states-table when the species lists charge states; per z ✔ / ✘ / ?
    // -> S.setStateVerdict(), a second click on the pressed one clears it
    {page: 'review', id: 'review.states', order: 50, anchor: '#review-panel .states-table', place: 'left',
     pre_zh: '选择一个列出电荷态的物种后出现',
     title_zh: '电荷态结论',
     lines_zh: ['每个电荷态：✔ 确认、✘ 否决、? 存疑',
                '再单击已按下的一项 = 取消',
                '「✎ 备注」= 给该电荷态写备注'],
     help: 'review-charge-verdicts'},
    // results.js drawPanel(): ul#review-judgements 「软件判别意见」 (only when the species has
    // judgements), each with a 「说明」 link (a[data-doc]) that opens the 说明 tab at its section
    {page: 'review', id: 'review.judgements', order: 55, anchor: '#review-judgements', mode: 'badge',
     pre_zh: '选择一个有判别意见的物种后出现',
     title_zh: '软件判别意见',
     lines_zh: ['「说明」= 在「说明」页打开该条判别意见的解释',
                '「✎ 备注」= 给该条写备注（随审阅文件保存）'],
     help: 'mark-notes',
     doc: 'judgements'},
    // results.js commentSection(): review keydown Enter focuses #review-comment; Esc (not while
    // composing) saves, leaves and focuses the list; saves after a pause and on blur
    {page: 'review', id: 'review.comment', order: 60, anchor: '#review-comment', place: 'left',
     pre_zh: SEL,
     title_zh: '备注',
     lines_zh: ['<kbd>Enter</kbd> = 进入备注框，<kbd>Esc</kbd> = 回到列表',
                '停止输入或离开时自动保存，随审阅文件保存'],
     help: 'review-comment'},
    // results.js #review-add-note / keydown N -> note:new {scope: 'species'} -> review.js
    // onNoteNew -> plot.promptNote() on the review plot pointed at last (else the EIC) at the
    // pointer's last x (else the middle): the text box opens at once, Enter saves, Esc cancels
    // (helptext 'review-notes'; click / drag placement is the plot toolbar's own 「添加标注」);
    // list 「删除」 -> S.removeNote()
    {page: 'review', id: 'review.notes', order: 70, anchor: '#review-add-note', place: 'left',
     pre_zh: SEL,
     title_zh: '标注',
     lines_zh: ['「添加标注」或 <kbd>N</kbd> = 在最近指向的图上、指针所在处添加标注',
                '随后输入文字：<kbd>Enter</kbd> = 保存，<kbd>Esc</kbd> = 取消',
                '列表中「删除」= 移除'],
     help: 'review-notes'},
    // results.js keysHelp(): section.keys-help lists J/↓ K/↑ 1 2 3 0 N T Enter Ctrl+S
    {page: 'review', id: 'review.keys', order: 75, anchor: '#review-panel .keys-help', mode: 'badge',
     pre_zh: SEL,
     title_zh: '快捷键一览',
     lines_zh: ['列出本页的全部快捷键'],
     doc: 'review#keys'},
    // review.js render(): UV (synced when aligned), TIC and EIC share SYNC; plots.js: a drag mostly
    // across zooms x, mostly up or down the y axis (its top), a box both; dblclick resets, hover
    // tooltip (.lp-tip), legend .lp-ser click hides / shows; the spectrum zooms m/z the same way
    {page: 'review', id: 'review.plots', order: 80, anchor: '#review-plots .lp-plot[data-plot="tic"]',
     within: '.u-over', pad: 2,
     pre_zh: SEL,
     title_zh: '图',
     lines_zh: ['拖动 = 缩放（上下拖动 = 纵轴），双击 = 复原（TIC、EIC 与对齐后的 UV 时间轴联动）',
                '指向 = 显示数值；单击图例 = 隐藏或显示曲线',
                '质谱同样可拖动缩放 m/z'],
     help: 'plot:common'},
    // plots.js toolbar: 「保存图片 ▾」 SVG / PNG, 「导出数据」 CSV of the current range, 「添加标注」,
    // 「后退缩放」 (one zoom step back, x and y), 「重置缩放」; TIC modes tic-all / tic-excluded /
    // tic-both only with an exclusion list
    {page: 'review', id: 'review.tools', order: 90, anchor: '#review-plots .lp-plot[data-plot="tic"] .lp-tools',
     pre_zh: SEL,
     title_zh: '图工具栏',
     lines_zh: ['「保存图片 ▾」SVG / PNG；「导出数据」CSV',
                '「添加标注」；「后退缩放」= 上一步；「重置缩放」= 复原',
                '有排除列表时：全部离子 / 已排除背景离子 / 两者'],
     help: 'plot:common'},
    // review.js spectrumSpec tool 'pin-compare' 「加入对比」 -> LCMS.ui.viewer.addPin() with the
    // species' RT range; shown only when addPin exists
    {page: 'review', id: 'review.pin-compare', order: 92, anchor: '#review-plots [data-tool="pin-compare"]',
     mode: 'badge',
     feature: pinsFeature('#review-plots [data-tool="pin-compare"]'),
     pre_zh: SEL,
     title_zh: '加入对比',
     lines_zh: ['「加入对比」= 把该物种的时间范围加入「自由浏览」的对比谱图'],
     help: 'review:pin-compare'},
    // review.js uvSpec(): tools uv-aligned 「对齐」 / uv-raw 「原始」 only with a known delay
    {page: 'review', id: 'review.uv', order: 95, anchor: '#review-plots [data-tool^="uv-"]', all: true,
     mode: 'badge',
     pre_zh: '选择物种后出现（有 UV 数据且已知延迟时）',
     title_zh: 'UV 对齐',
     lines_zh: ['「对齐」= 按 UV→MS 延迟移到 MS 时间轴',
                '「原始」= 显示 UV 检测器的原始时间'],
     help: 'plot:uv-align'},
    // review.js eicSpec(): tool deconv-scale 「反卷积：已缩放 / 原值」 when the view has a
    // deconvolved EIC; click toggles st.deconvScaled
    {page: 'review', id: 'review.eic', order: 100, anchor: '#review-plots [data-tool="deconv-scale"]',
     mode: 'badge',
     pre_zh: '选择物种后出现（有反卷积 EIC 时）',
     title_zh: '反卷积 EIC 缩放',
     lines_zh: ['单击 = 反卷积 EIC 在「已缩放」与「原值」间切换'],
     help: 'plot:deconv-scale'},
    // review.js renderStates(): .rv-states 「电荷态（单击缩放质谱）：」 chips z=… -> selectState(z)
    // (spectrum zoomed to the state's window, its EIC bold), 「全谱」 -> full spectrum range
    {page: 'review', id: 'review.states-zoom', order: 110, anchor: '#review-plots .rv-states',
     pre_zh: SEL,
     title_zh: '电荷态缩放',
     lines_zh: ['单击电荷态 = 质谱缩放到该窗口，加粗其 EIC',
                '「全谱」= 质谱恢复到全范围'],
     help: 'review:states-zoom'},
    // review.js renderNoteList(): .rv-notes li click zooms to the note, 「删除」 removes it
    {page: 'review', id: 'review.plot-notes', order: 120, anchor: '#review-plots .rv-notes li', up: '.rv-notes',
     mode: 'badge',
     pre_zh: '添加标注后出现',
     title_zh: '图下的标注',
     lines_zh: ['单击 = 缩放到该标注',
                '「删除」= 移除该标注'],
     help: 'review-notes'},
    // manual.js mount(): details#manual-review 「手工计算」 (closed at first, its state remembered):
    // 选峰计算 (「选峰模式」, the spectrum's tool 「选峰」 or M; in pick mode a click on the spectrum
    // toggles a peak, a drag boxes peaks: 加入 / 去掉 / 反选, Alt+drag removes, Ctrl/⌘+drag zooms;
    // 同位素分辨 / 不分辨 (电荷系列)), 质量核对 (mass and charges -> the m/z marked, the nearest peak,
    // 找到 / 未找到), 手工计算记录 (结论, 备注, 显示, 删除, 导出 CSV; kept with the review)
    {page: 'review', id: 'review.manual', order: 125, anchor: '#manual-review', place: 'top',
     pre_zh: SEL,
     title_zh: '手工计算',
     lines_zh: ['「选峰」或 <kbd>M</kbd> = 选峰模式：单击峰 = 选中或取消，拖动 = 框选（<kbd>Alt</kbd>+拖动 = 去掉）',
                '同位素分辨 / 不分辨 = 由所选峰算电荷和中性质量',
                '质量核对 = 由中性质量和电荷标出 m/z，记下找到或未找到',
                '「记录」= 存入手工计算记录（可写备注，随审阅文件保存）'],
     help: 'manual:pick'},

    // ================================================================= 自由浏览 (viewer)

    // viewer.js buildDom(): .vw-bar 极性 (data-ctl polarity), 色谱 TIC / BPC / UV (show-tic …),
    // 「显示物种标记」 (species-overlay: RT windows on the chromatograms, the species' m/z on the
    // spectrum)
    {page: 'viewer', id: 'viewer.bar', order: 10, anchor: '#pane-viewer [data-ctl="show-tic"]', up: '.vw-bar',
     place: 'bottom',
     pre_zh: R0,
     title_zh: '显示内容',
     lines_zh: ['极性 = 选择显示哪种极性的扫描',
                '勾选 TIC / BPC / UV = 显示或隐藏该色谱',
                '「显示物种标记」= 在色谱和质谱上标出结果中的物种'],
     help: 'viewer:traces'},
    // viewer.js .vw-hint 「单击色谱 = 该时刻的单次扫描谱 · Shift + 拖动 = 区间平均谱（显示用） ·
    // P = 固定当前谱 · 拖动 = 缩放 · 双击 = 复原 · 单击质谱峰 = 提取 EIC」; chromatogram click -> showScan, Shift+drag
    // -> showRange; plots share SYNC (zoom and cursor; the pointer shows .lp-tip); shell.js keydown
    // N -> note:new on the plot pointed at last
    {page: 'viewer', id: 'viewer.chrom', order: 20,
     anchor: ['#pane-viewer .vw-body .lp-plot[data-plot="tic"]', '#pane-viewer .vw-body .lp-plot[data-plot="bpc"]'],
     within: '.u-over', pad: 2, priority: true,
     pre_zh: R0,
     title_zh: '色谱图',
     lines_zh: ['单击色谱 = 该时刻的单次扫描谱',
                '<kbd>Shift</kbd>+拖动 = 区间平均谱（显示用）',
                '拖动 = 缩放（上下拖动 = 纵轴），双击 = 复原；指向 = 显示数值（各色谱联动）',
                '<kbd>N</kbd> = 在最近指向的图上添加标注'],
     help: 'plot:common'},
    // plots.js toolbar of the viewer's TIC (or BPC): 「保存图片 ▾」, 「导出数据」, 「添加标注」,
    // 「重置缩放」; TIC modes only with an exclusion list
    {page: 'viewer', id: 'viewer.tools', order: 25,
     anchor: ['#pane-viewer .vw-body .lp-plot[data-plot="tic"] .lp-tools', '#pane-viewer .vw-body .lp-plot[data-plot="bpc"] .lp-tools'],
     mode: 'badge',
     pre_zh: R0,
     title_zh: '图工具栏',
     lines_zh: ['「保存图片 ▾」= SVG / PNG；「导出数据」= CSV',
                '「添加标注」= 单击放置或拖动标出范围',
                '「后退缩放」= 上一步；「重置缩放」= 复原',
                '有排除列表时：全部离子 / 已排除背景离子 / 两者'],
     help: 'plot:common'},
    // viewer.js spectrum click -> nearest peak: fills the EIC m/z box, setPick() and addEic();
    // plots.js drag zooms m/z (up or down: the y axis), dblclick resets; a zoomed m/z range is read
    // again at full resolution (spectrum_core.js)
    {page: 'viewer', id: 'viewer.spectrum', order: 30, anchor: '#pane-viewer .lp-plot[data-plot="spectrum"]',
     within: '.u-over', pad: 2,
     pre_zh: R0,
     title_zh: '质谱',
     lines_zh: ['单击质谱峰 = 提取 EIC，并在下方显示所选峰',
                '拖动 = 缩放 m/z（上下拖动 = 纵轴），双击 = 复原',
                '放大后自动读取该范围的全分辨率数据',
                '工具栏与色谱相同'],
     help: 'viewer:eic'},
    // viewer.js liveTools(): data-tool="pin" 「固定此谱（n/8）」 and key P (not while typing) ->
    // pinLive(), at most 8
    {page: 'viewer', id: 'viewer.pin', order: 32, anchor: '#pane-viewer .lp-plot[data-plot="spectrum"] [data-tool="pin"]',
     feature: pinsFeature('#pane-viewer [data-tool="pin"]'),
     pre_zh: R0,
     title_zh: '固定此谱',
     lines_zh: ['<kbd>P</kbd> = 固定当前谱（或单击「固定此谱」）',
                '固定的谱列在下方作对比，最多 8 张'],
     help: 'viewer:pin'},
    // viewer.js liveTools(): y-rel / y-abs / y-common 「相对强度 / 绝对强度 / 统一纵轴」 (default
    // 相对强度; also the pins bar's 「纵轴」 select); plots.js zoomGroup: a y zoom is taken by every
    // spectrum, the same per cent on a relative axis, the same intensity otherwise
    {page: 'viewer', id: 'viewer.spectrum-y', order: 34, anchor: '#pane-viewer .lp-plot[data-plot="spectrum"] [data-tool^="y-"]',
     all: true, mode: 'badge',
     feature: pinsFeature('#pane-viewer [data-tool^="y-"]'),
     pre_zh: R0,
     title_zh: '纵轴',
     lines_zh: ['相对强度 = 各谱以显示范围内最高点为 100 %',
                '绝对强度 = 各自的原始强度；统一纵轴 = 共用一个纵轴',
                '上下拖动放大纵轴时各谱一起：同一百分比或同一强度'],
     help: 'viewer:spectrum-y'},
    // viewer.js bgTools("live"): bg-pick 「扣背景」 (pressed while picking: a drag on the TIC / BPC
    // picks the background's time range, Esc cancels) and bg-clear 「取消扣背景」; the pinned
    // panels have their own (inside viewer.pinstack)
    {page: 'viewer', id: 'viewer.background', order: 33,
     anchor: '#pane-viewer .lp-plot[data-plot="spectrum"] [data-tool="bg-pick"], #pane-viewer .lp-plot[data-plot="spectrum"] [data-tool="bg-clear"]',
     all: true, mode: 'badge',
     pre_zh: R0,
     title_zh: '扣背景',
     lines_zh: ['「扣背景」→ 在 TIC / BPC 上拖动选出背景的时间范围（<kbd>Esc</kbd> 取消）',
                '该范围的平均谱从这张谱中扣除，换扫描后仍保留',
                '「取消扣背景」= 恢复原谱'],
     help: 'viewer:background'},
    // viewer.js liveTools(): peak-labels 「标峰」 (pressed when on): the m/z of the tallest peaks in
    // view on the live and the pinned spectra (in the images too)
    {page: 'viewer', id: 'viewer.peaklabels', order: 34.5,
     anchor: '#pane-viewer .lp-plot[data-plot="spectrum"] [data-tool="peak-labels"]', mode: 'badge',
     pre_zh: R0,
     title_zh: '标峰',
     lines_zh: ['「标峰」= 标出显示范围内最高几个峰的 m/z（当前谱和固定的谱，导出的图中也有）'],
     help: 'viewer:peak-labels'},
    // viewer.js chromatogram specs: tools uv-aligned / uv-raw 「对齐 / 原始」 only with a known delay
    {page: 'viewer', id: 'viewer.uv', order: 35, anchor: '#pane-viewer [data-tool^="uv-"]', all: true,
     mode: 'badge',
     pre_zh: '数据中有 UV 且已知延迟时出现',
     title_zh: 'UV 对齐',
     lines_zh: ['「对齐」= 按 UV→MS 延迟移到 MS 时间轴',
                '「原始」= 显示 UV 检测器的原始时间'],
     help: 'plot:uv-align'},
    // viewer.js .vw-pick[data-ctl=pick] (shown after a spectrum peak click): 「所选峰」 m/z and
    // 「从 TIC 中排除此离子」 -> excludePick() (m/z ± 0.05 Da, current polarity, 1 isotope) into the
    // setting regions.tic_exclude; helptext: used by the next processing
    {page: 'viewer', id: 'viewer.pick', order: 40, anchor: '#pane-viewer .vw-pick[data-ctl="pick"]',
     pre_zh: '单击质谱中的峰后出现',
     title_zh: '选中的峰',
     lines_zh: ['显示单击选中的峰的 m/z',
                '「从 TIC 中排除此离子」= 加入设置「从 TIC 中排除的离子」',
                '重新处理后生效；之前可在 TIC 图上切换查看'],
     help: 'viewer:tic-exclude-peak'},
    // viewer.js div.vw-bar.vw-pins[data-ctl=pins] 「对比谱图（n/8）」: chip checkbox pin-show,
    // × pin-remove, pin-link 「联动 m/z」, pin-ymode 「纵轴」, pin-compact 「紧凑」, pins-export
    // 「导出对比 ▾」, pins-clear 「全部清除」 (asks first)
    {page: 'viewer', id: 'viewer.pins', order: 45, anchor: '#pane-viewer [data-ctl="pins"]',
     feature: pinsFeature('#pane-viewer [data-ctl="pins"]'),
     pre_zh: '固定一张谱后出现',
     title_zh: '对比谱图',
     lines_zh: ['勾选 = 显示或隐藏该张；× = 移除',
                '「联动 m/z」= 各谱一起缩放；「紧凑」= 各张一起放进窗口高度',
                '「导出对比 ▾」= 合成一张图（SVG / PNG）或 CSV',
                '「全部清除」= 移除全部（先询问）'],
     help: 'viewer:pins'},
    // viewer.js .vw-pinstack panels: plots.js zoom / back / reset, a click on a peak extracts its
    // EIC (of the other polarity: tool pin-switch-eic), tools bg-pick / bg-clear and pin-remove 「移除」
    {page: 'viewer', id: 'viewer.pinstack', order: 47, anchor: '#pane-viewer .vw-pinstack', mode: 'badge',
     feature: pinsFeature('#pane-viewer .vw-pinstack'),
     pre_zh: '固定一张谱后出现',
     title_zh: '固定的谱',
     lines_zh: ['拖动 = 缩放，双击 = 复原；单击峰 = 提取 EIC',
                '「扣背景」/「取消扣背景」= 这一张单独扣除背景',
                '「移除」= 去掉这一张'],
     help: 'viewer:pins'},
    // viewer.js .vw-eicbar: m/z, ± tolerance, ppm / Da, 「提取 EIC」 (Enter in m/z or tolerance),
    // 「清除全部 EIC」; .vw-eics chips with × 「移除该 EIC」
    {page: 'viewer', id: 'viewer.eicbar', order: 50, anchor: '#pane-viewer .vw-eicbar, #pane-viewer .vw-eics',
     all: true,
     pre_zh: R0,
     title_zh: '提取 EIC',
     lines_zh: ['输入 m/z 和容差，按 <kbd>Enter</kbd> 或「提取 EIC」',
                '可叠加多条；条目上的 × = 移除该条',
                '「清除全部 EIC」= 移除全部'],
     help: 'viewer:eic'},
    // viewer.js EIC plot (with at least one EIC): chromHandlers('eic'), so the same SYNC, click and
    // Shift+drag (onRangeSelect) as the chromatograms
    {page: 'viewer', id: 'viewer.eic', order: 60, anchor: '#pane-viewer .lp-plot[data-plot="eic"]',
     within: '.u-over', mode: 'badge',
     pre_zh: '提取一条 EIC 后出现',
     title_zh: 'EIC 图',
     lines_zh: ['拖动 = 缩放，双击 = 复原（与色谱联动）',
                '单击 = 该时刻的单次扫描谱',
                '<kbd>Shift</kbd>+拖动 = 区间平均谱（显示用）'],
     help: 'plot:common'},
    // viewer.js renderNoteList(): .vw-notes 「自由浏览标注（n）」, li click or 「跳转」 zooms,
    // 「删除」 removes
    // manual.js mount(): details#manual-viewer 「手工计算」 (closed at first, its state remembered):
    // 选峰计算 (「选峰模式」, the spectrum's tool 「选峰」 or M; in pick mode a click on the spectrum
    // toggles a peak, a drag boxes peaks: 加入 / 去掉 / 反选, Alt+drag removes, Ctrl/⌘+drag zooms;
    // 同位素分辨 / 不分辨 (电荷系列)), 质量核对 (mass and charges -> the m/z marked, the nearest peak,
    // 找到 / 未找到), 手工计算记录 (结论, 备注, 显示, 删除, 导出 CSV; kept with the review)
    {page: 'viewer', id: 'viewer.manual', order: 65, anchor: '#manual-viewer', place: 'top',
     pre_zh: R0,
     title_zh: '手工计算',
     lines_zh: ['「选峰」或 <kbd>M</kbd> = 选峰模式：单击峰 = 选中或取消，拖动 = 框选（<kbd>Alt</kbd>+拖动 = 去掉）',
                '同位素分辨 / 不分辨 = 由所选峰算电荷和中性质量',
                '质量核对 = 由中性质量和电荷标出 m/z，记下找到或未找到',
                '「记录」= 存入手工计算记录（可写备注，随审阅文件保存）'],
     help: 'manual:pick'},
    {page: 'viewer', id: 'viewer.notes', order: 70, anchor: '#pane-viewer .vw-notes li', up: '.vw-notes',
     mode: 'badge',
     pre_zh: '添加标注后出现',
     title_zh: '标注列表',
     lines_zh: ['单击条目或「跳转」= 缩放到该标注',
                '「删除」= 移除该标注'],
     help: 'plot:common'},

    // ================================================================= 二维图 (heatmap)

    // heatmap.js mount() bar 1: kind (KIND_ZH), polarity (only with two polarities), yscale
    // 线性 / 对数, iscale 线性 / 对数 / 平方根, ramp 灰度 / 蓝 / 蓝绿黄 / 黑红黄
    {page: 'heatmap', id: 'heatmap.view', order: 10,
     anchor: H + '[data-ctl="kind"], ' + H + '[data-ctl="polarity"], ' + H + '[data-ctl="yscale"], ' +
             H + '[data-ctl="iscale"], ' + H + '[data-ctl="ramp"]',
     all: true,
     pre_zh: R0,
     title_zh: '图类型与坐标',
     lines_zh: ['图类型：m/z × 时间 / 中性质量 × 时间',
                '极性（有两种时）；质量轴：线性 / 对数',
                '强度：线性 / 对数 / 平方根；色带：选择配色'],
     help: 'heatmap:kind'},
    // heatmap.js checks marks 「物种标注」, labels 「标签」, adducts 「显示加合物形式」 (neutral map),
    // hide-excluded 「隐藏已排除的离子」 (with an exclusion list)
    {page: 'heatmap', id: 'heatmap.marks', order: 20,
     anchor: H + '[data-ctl="marks"], ' + H + '[data-ctl="labels"], ' + H + '[data-ctl="adducts"], ' +
             H + '[data-ctl="hide-excluded"]',
     all: true, up: 'label',
     pre_zh: R0,
     title_zh: '标注',
     lines_zh: ['「物种标注」「标签」= 在图上标出结果中的物种',
                '「显示加合物形式」= 中性质量图上的加合物位置',
                '「隐藏已排除的离子」= 不画从 TIC 中排除的离子'],
     help: 'heatmap:marks'},
    // heatmap.js .hm-g 电荷 z: zmin – zmax, single 「无多电荷证据的峰按 z = 1」 (neutral map only)
    {page: 'heatmap', id: 'heatmap.charge', order: 30,
     anchor: H + '[data-ctl="zmin"], ' + H + '[data-ctl="zmax"], ' + H + '[data-ctl="single"]',
     all: true, up: 'label', mode: 'badge',
     pre_zh: '图类型选「中性质量 × 时间」后出现',
     title_zh: '电荷范围',
     lines_zh: ['电荷 z 最小–最大 = 中性质量图使用的电荷',
                '「无多电荷证据的峰按 z = 1」（范围含 1 时）'],
     help: 'heatmap:charge'},
    // heatmap.js buttons back 「后退」 (回到上一个缩放范围) and reset 「全图」 (also dblclick)
    {page: 'heatmap', id: 'heatmap.zoom', order: 35, anchor: H + '[data-ctl="back"], ' + H + '[data-ctl="reset"]',
     all: true, mode: 'badge',
     pre_zh: R0,
     title_zh: '后退 / 全图',
     lines_zh: ['「后退」= 回到上一个缩放范围',
                '「全图」= 显示全部范围（也可双击图）'],
     help: 'heatmap:range'},
    // heatmap.js save-image 「保存图片 ▾」 (SVG / PNG), export-csv 「导出数据」 (current view's cells)
    {page: 'heatmap', id: 'heatmap.export', order: 40, anchor: H + '[data-ctl="save-image"], ' + H + '[data-ctl="export-csv"]',
     all: true, mode: 'badge',
     pre_zh: R0,
     title_zh: '保存',
     lines_zh: ['「保存图片 ▾」= SVG / PNG',
                '「导出数据」= 当前视图格子的 CSV'],
     help: 'heatmap:export'},
    // heatmap.js bar 2 thrGroup(): 显示阈值 (不高于此值的格子不画), 饱和阈值 (不低于此值的画成最深
    // 的颜色), slider + absolute-intensity box (change), 「自动」 recomputes on the current view
    {page: 'heatmap', id: 'heatmap.thresholds', order: 50, anchor: H + '[data-ctl="floor-slider"]', up: '.hm-bar',
     pre_zh: R0,
     title_zh: '阈值',
     lines_zh: ['显示阈值：不高于它的格子不画',
                '饱和阈值：不低于它的格子画成最深色',
                '拖动滑块或输入绝对强度；「自动」= 按当前视图重算'],
     help: 'heatmap:floor'},
    // heatmap.js bar 3: 时间 从…到 min, m/z (or mass) 从…到, 「应用」 -> applyRange(); Enter in a
    // box applies
    {page: 'heatmap', id: 'heatmap.range', order: 60, anchor: H + '[data-ctl="t0"]', up: '.hm-bar',
     pre_zh: R0,
     title_zh: '范围',
     lines_zh: ['输入时间与质量范围，按 <kbd>Enter</kbd> 或「应用」= 按该范围显示'],
     help: 'heatmap:range'},
    // heatmap.js HINT 「拖动框选 = 缩放 · 滚轮 = 时间轴缩放 · Shift + 滚轮 = 质量轴缩放 · 右键拖动或
    // 按住空格拖动 = 平移 · 双击 = 全图 · 单击 = 在「自由浏览」中查看该处」; a click on a species box
    // emits species:select, elsewhere viewer:goto; the pointer shows .hm-tip (time, mass, intensity);
    // onKey(): Esc during a drag cancels it
    {page: 'heatmap', id: 'heatmap.map', order: 70, anchor: H + '.hm-plot', pad: 2, priority: true,
     pre_zh: R0,
     title_zh: '二维图',
     lines_zh: ['拖动框选 = 缩放（拖动中 <kbd>Esc</kbd> = 取消）；双击 = 全图',
                '滚轮 = 时间轴缩放；<kbd>Shift</kbd>+滚轮 = 质量轴缩放',
                '右键拖动或按住 <kbd>Space</kbd> 拖动 = 平移；指向 = 该格的时间、质量和强度',
                '单击物种框 = 选中；单击别处 = 在「自由浏览」中查看该处'],
     help: 'heatmap:range'},
    // heatmap.js legend: .hm-lhint 「勾选 = 显示/隐藏；单击名称 = 选中；双击 = 放大到该物种」; a
    // name click emits species:select (结果 and 审阅 follow)
    {page: 'heatmap', id: 'heatmap.legend', order: 80, anchor: H + '[data-role="legend"]', place: 'left',
     pre_zh: R0,
     title_zh: '物种列表',
     lines_zh: ['勾选 = 显示/隐藏',
                '单击名称 = 选中；双击 = 放大到该物种',
                '选中的物种与「结果」「审阅」同步'],
     help: 'heatmap:legend'},

    // ================================================================= 报告与导出 (export)

    // export.js draw() card 报告选项: #exp-title, #exp-analyst, #exp-species 逐物种页 (选择),
    // #exp-figures 「在 Word / PDF 报告中包含图」
    {page: 'export', id: 'export.options', order: 10, feature: notEditingTemplate, anchor: '#exp-title', up: '.card',
     title_zh: '报告选项',
     lines_zh: ['填写报告标题和分析人员',
                '逐物种页 = 选择哪些物种单独成页',
                '开关：在 Word / PDF 报告中包含图'],
     help: 'exp-title'},
    // export.js #export-buttons: EXPORTS (最终结果 CSV, Excel, Word, PDF, JSON, results.json,
    // species.csv), disabled without a result; hint on the plots' own 「保存图片」「导出数据」
    {page: 'export', id: 'export.files', order: 20, feature: notEditingTemplate, anchor: '#export-buttons', priority: true,
     title_zh: '导出文件',
     lines_zh: ['单击按钮 = 导出该文件（处理完成后可用）',
                'Word、PDF 报告；CSV、Excel 表格；JSON 等',
                '单张图：在「审阅」「自由浏览」「二维图」中保存'],
     help: 'export-files'},
    // export.js reviewCard(): #btn-save-review (Ctrl+S), #btn-load-review (asks when there are
    // verdicts or notes), 「新建空白审阅」 (asks: 清除当前运行的全部结论和标注（样品信息保留）);
    // hint 本机草稿 n 份 with 「全部清除」 (asks; saved review files stay)
    {page: 'export', id: 'export.review', order: 30, feature: notEditingTemplate, anchor: '#btn-save-review', up: '.card',
     title_zh: '审阅文件',
     lines_zh: ['「保存审阅文件」或 <kbd>Ctrl</kbd>+<kbd>S</kbd> = 保存',
                '「载入审阅文件…」= 读回保存的审阅（已有结论时先询问）',
                '「新建空白审阅」= 清除全部结论和标注（先询问）',
                '本机草稿「全部清除」= 删除本浏览器中的全部审阅草稿（先询问）'],
     help: 'review-file'},
    // export.js preview card: #exp-refresh 「刷新预览」, hint 「软件数值不变；审阅结论、备注和
    // 「计入总量」随审阅更新。」
    {page: 'export', id: 'export.preview', order: 40, feature: notEditingTemplate, anchor: '#export-preview', up: '.card',
     title_zh: '最终结果预览',
     lines_zh: ['「刷新预览」= 按当前审阅更新',
                '软件数值不变；审阅结论、备注和「计入总量」随审阅更新'],
     doc: 'export#files'},
    // reporttpl.js card(): #tpl-select (select), #tpl-edit / #tpl-new (openEditor), #tpl-dup,
    // #tpl-del (asks first), #tpl-import (#file-template), #tpl-export
    {page: 'export', id: 'export.template', order: 25, anchor: '#tpl-card', feature: notEditingTemplate,
     title_zh: '报告模板',
     lines_zh: ['选择 Word / PDF 报告所用的模板',
                '「编辑…」「新建…」= 打开模板编辑器',
                '复制；删除（先询问）',
                '「导入…」「导出…」= 读入或保存模板文件'],
     help: 'exp-template'},

    // ---- the template editor (reporttpl.js editor(), drawn by export.js draw() in the page's place)

    // reporttpl.js editor(): #tpl-save (save(): checks the name and the columns, selects the
    // template), #tpl-cancel (asks when changed), #tpl-reset (asks)
    {page: 'export', id: 'export.tpl-actions', order: 50, anchor: '.tpl-actions', feature: editingTemplate,
     title_zh: '保存或取消',
     lines_zh: ['「保存模板」= 保存并选为报告所用的模板',
                '「取消」= 不保存（有修改时先询问）',
                '「恢复默认内容」= 恢复为默认模板的内容（先询问）'],
     help: 'tpl-editor'},
    // reporttpl.js editor() .tpl-form: text fields (textInput), .tpl-field checkboxes, #tpl-info
    // (#tpl-info-add, .tpl-info-del), #tpl-numbering, #tpl-sections and #tpl-columns (checkbox,
    // heading, .tpl-sec-up / -down, .tpl-col-up / -down)
    {page: 'export', id: 'export.tpl-form', order: 60, anchor: '.tpl-form', priority: true, feature: editingTemplate,
     title_zh: '模板的内容',
     lines_zh: ['勾选 = 写入报告（项目、章节）或显示（列）',
                '↑ / ↓ = 调整章节和列的顺序',
                '章节标题留空 = 用默认标题',
                '附加信息：「添加一行」「删除」'],
     help: 'tpl-sections'},
    // reporttpl.js editor() #tpl-ph: .tpl-ph mousedown keeps the focus, click ->
    // insertPlaceholder() at the caret of the last focused text field; title = what it holds
    {page: 'export', id: 'export.tpl-ph', order: 70, anchor: '#tpl-g-ph', feature: editingTemplate,
     title_zh: '占位符',
     lines_zh: ['先单击文字框，再单击占位符 = 插入到光标处',
                '鼠标停在占位符上 = 显示它的含义',
                '导出报告时换成本次结果的值'],
     help: 'tpl-placeholders'},
    // reporttpl.js drawPreview(): T.outline of the template being edited, redrawn 150 ms after a
    // change; before processing the values are 〔名称〕; #tpl-warn lists unknown placeholders
    {page: 'export', id: 'export.tpl-preview', order: 80, anchor: '#tpl-g-preview', feature: editingTemplate,
     title_zh: '预览',
     lines_zh: ['随修改更新：标题、标题区、章节及编号、物种表的列、签名栏',
                '处理之前显示占位符的名称',
                '未知的占位符在上方提示'],
     help: 'tpl-editor'},

    // ================================================================= 结果对比 (compare)

    // compare.js setsCard(): #cmp-add (disabled without a result), #cmp-save, #cmp-load
    // (#file-compare), #cmp-clear (asks); per set .cmp-use, .cmp-name (change), .cmp-ref, .cmp-del
    {page: 'compare', id: 'compare.sets', order: 10, anchor: '#cmp-add', up: '.card',
     pre_zh: LOADED,
     title_zh: '保存的结果',
     lines_zh: ['「加入当前结果」= 把当前结果存为一组（A、B、C……）',
                '勾选 = 参与对比；名称可直接改；「参照」= 差值相对于这一组',
                '「保存对比文件」「载入对比文件…」= 存到文件或读回'],
     help: 'cmp-sets'},
    // compare.js settingsCard(): #cmp-settings (the keys that differ) or #cmp-settings-same
    {page: 'compare', id: 'compare.settings', order: 20, anchor: ['#cmp-settings', '#cmp-settings-same'], up: '.card',
     pre_zh: '勾选至少两组保存的结果后出现',
     title_zh: '设置差异',
     lines_zh: ['列出所选各组取值不同的设置和运行选项',
                '数值按值比较：3 与 3.0 相同'],
     help: 'cmp-settings'},
    // compare.js overviewCard(): #cmp-overview, #cmp-overlap (three sets or more)
    {page: 'compare', id: 'compare.overview', order: 30, anchor: '#cmp-overview', up: '.card',
     pre_zh: '勾选至少两组保存的结果后出现',
     title_zh: '概览',
     lines_zh: ['各组物种数、各组共有、仅此组有',
                '三组以上：两两共有的物种数'],
     help: 'cmp-overview'},
    // compare.js speciesCard(): .cmp-controls #cmp-ppm #cmp-da #cmp-rt, #cmp-view, #cmp-dpct,
    // #cmp-dppm (change -> redraw), #cmp-csv (the rows shown)
    {page: 'compare', id: 'compare.controls', order: 40, anchor: '.cmp-controls',
     pre_zh: '勾选至少两组保存的结果后出现',
     title_zh: '对应与显示',
     lines_zh: ['对应容差 = 何时视为同一物种（ppm、Da、RT）',
                '显示 = 全部 / 只看有差异的 / 只看不在全部结果中的',
                '超过阈值的含量差、质量差以红色标出',
                '「导出 CSV」= 导出当前显示的行'],
     help: 'cmp-tol'},
    // compare.js speciesCard() #cmp-table: a cell of the result shown is a button
    // (species:select, then 审阅)
    {page: 'compare', id: 'compare.table', order: 50, anchor: '#cmp-table', priority: true, mode: 'badge',
     pre_zh: '勾选至少两组保存的结果后出现',
     title_zh: '物种对比',
     lines_zh: ['每行一个物种，每组一列：含量 % 及相对参照的差值',
                '「—」= 该组没有；鼠标停在格子上 = 该组中的详情',
                '单击「当前」结果的含量 = 在「审阅」中打开'],
     help: 'cmp-table'},

    // ================================================================= 说明 (docs)

    // docs.js init(): #docs-search (onText, 200 ms) -> drawSearch(); #docs-results links
    {page: 'docs', id: 'docs.search', order: 10, anchor: '#docs-search, #docs-results', all: true, priority: true,
     title_zh: '搜索',
     lines_zh: ['输入关键字 = 列出说明中含该词之处',
                '单击结果 = 打开该处'],
     doc: 'index'},
    // docs.js drawNav(): #docs-pages links; the current page lists its sections (#docs-toc)
    {page: 'docs', id: 'docs.toc', order: 20, anchor: '#docs-pages',
     title_zh: '目录',
     lines_zh: ['单击页名 = 打开该页',
                '当前页下列出小节，单击 = 跳到该节']},
    // docs.js render(): links to other pages and sections open here; outside links are not
    // followed (offline)
    {page: 'docs', id: 'docs.article', order: 30, anchor: '#docs-article', mode: 'badge',
     title_zh: '正文',
     lines_zh: ['文中链接 = 在本页打开另一节或另一页',
                '外部链接离线时不能打开']}
  ];

  var byIdMap = {};
  entries.forEach(function (e) { byIdMap[e.id] = e; });

  LCMS.tourText = {
    version: 1,
    entries: entries,
    /** Entries of one tab and those of every tab, by order (then id). */
    forPage: function (tab) {
      return entries.filter(function (e) { return e.page === tab || e.page === '*'; })
        .sort(function (a, b) { return (a.order - b.order) || (a.id < b.id ? -1 : a.id > b.id ? 1 : 0); });
    },
    byId: function (id) {
      return Object.prototype.hasOwnProperty.call(byIdMap, id) ? byIdMap[id] : null;
    }
  };
})();
