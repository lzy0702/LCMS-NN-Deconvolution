/* Documentation stand-in for ?mock=1 (development only). Written by make_mock_data.py. */
window.LCMS_DOCS = {
 "pages": [
  {
   "headings": [
    {
     "id": "使用说明",
     "level": 1,
     "title": "使用说明"
    },
    {
     "id": "quick-start",
     "level": 2,
     "title": "快速上手"
    },
    {
     "id": "tabs",
     "level": 2,
     "title": "页面"
    },
    {
     "id": "offline",
     "level": 2,
     "title": "数据不离开本机"
    },
    {
     "id": "limits",
     "level": 2,
     "title": "网页版的限制"
    },
    {
     "id": "pages",
     "level": 2,
     "title": "本说明的各页"
    }
   ],
   "html": "<h1 id=\"使用说明\">使用说明</h1>\n<p>本网页版在浏览器中处理 LC-MS 数据：读取一个 mzML 或 mzMLb 运行，反卷积出各物种（中性质量）、关联电荷态与加合物形式、积分色谱并计算含量；处理后可逐个物种审阅、在原始数据中自由浏览，并导出 Excel、Word、PDF 报告。处理所用的 Python 代码与本机程序 lcmsdeconv 相同（见<a href=\"#doc:native\" data-doc=\"native\" data-anchor=\"\">与本机程序的关系</a>）。</p>\n<h2 id=\"quick-start\">快速上手</h2>\n<ol><li>双击解压后文件夹中的 <code>index.html</code>，用 Chrome 或 Edge（较新版本）打开。第一次打开时处理引擎需要几十秒启动，页面上方显示“引擎就绪”后即可使用。</li><li>在“处理”页选择数据文件（mzML 或 mzMLb，可直接拖放到页面上）。文件读入后即可在“自由浏览”中查看色谱和质谱。</li><li>选择方法（例如负离子离子对反相寡核苷酸方法）。设置表列出方法的全部设置，一般无需改动；改动只用于本次处理（见<a href=\"#doc:settings\" data-doc=\"settings\" data-anchor=\"\">设置</a>）。</li><li>点“开始处理”（或按 Ctrl+Enter）。处理在本机浏览器中进行，大文件需要几分钟；处理期间可以继续浏览数据，也可以“取消”。</li><li>在“结果”页查看物种表和软件的判别意见（见<a href=\"#doc:judgements\" data-doc=\"judgements\" data-anchor=\"\">判别意见</a>）；在“审阅”页逐个物种给出结论（见<a href=\"#doc:review\" data-doc=\"review\" data-anchor=\"\">审阅</a>）。</li><li>在“报告与导出”页保存审阅文件，导出最终结果、Excel 表格、Word 或 PDF 报告（见<a href=\"#doc:export\" data-doc=\"export\" data-anchor=\"\">报告与导出</a>）。</li></ol>\n<p>可选：在“处理”页填写样品信息（期望的分子式、序列或质量），结果中会标出与理论值相符的物种（见<a href=\"#doc:sample\" data-doc=\"sample\" data-anchor=\"\">样品信息</a>）。</p>\n<h2 id=\"tabs\">页面</h2>\n<p>页面顶部有六个标签页，Alt+1 到 Alt+6 依次切换：</p>\n<table>\n<thead><tr><th>标签页</th><th>快捷键</th><th>用途</th></tr></thead>\n<tbody>\n<tr><td>处理</td><td>Alt+1</td><td>选择数据文件、UV 数据、名称别名、方法和设置，开始处理；填写样品信息</td></tr>\n<tr><td>结果</td><td>Alt+2</td><td>物种表、运行层面的判别意见、峰表；筛选与排序</td></tr>\n<tr><td>审阅</td><td>Alt+3</td><td>逐个物种查看 UV、TIC、各电荷态 EIC 和质谱，给出结论、写备注、加标注</td></tr>\n<tr><td>自由浏览</td><td>Alt+4</td><td>在整个运行中查看任意时间的质谱、任意 m/z 的 EIC</td></tr>\n<tr><td>报告与导出</td><td>Alt+5</td><td>保存或载入审阅文件，导出最终结果和报告</td></tr>\n<tr><td>说明</td><td>Alt+6</td><td>本说明（可搜索）</td></tr>\n</tbody></table>\n<p>Ctrl+S 在任何页面都保存审阅文件。</p>\n<h2 id=\"offline\">数据不离开本机</h2>\n<p>网页版完全离线运行：程序、处理引擎和本说明都在解压后的文件夹中，不连接网络，不上传数据。数据文件只在浏览器内存中读取；审阅草稿自动保存在本机浏览器的存储中（只在本机，见<a href=\"#doc:review#drafts\" data-doc=\"review\" data-anchor=\"drafts\">审阅草稿</a>）。</p>\n<h2 id=\"limits\">网页版的限制</h2>\n<ul><li>只读取 mzML 和 mzMLb。Thermo、Waters、Agilent 的原始文件需先用 msconvert 转换（见<a href=\"#doc:input#msconvert\" data-doc=\"input\" data-anchor=\"msconvert\">输入数据</a>）。</li><li>电荷判断只用峰梳估计器（comb），不用电荷网络，只在 CPU 上运行。</li><li>浏览器单个处理引擎约有 3 GB 内存上限；很大的运行可用“分析时间窗”只处理一部分（见<a href=\"#doc:settings#rt-window\" data-doc=\"settings\" data-anchor=\"rt-window\">设置：分析时间窗</a>）。</li><li>结果数值与本机程序相同的代码算出，最后几位小数可能因数学库不同而略有差别（见<a href=\"#doc:native#differences\" data-doc=\"native\" data-anchor=\"differences\">与本机程序的关系</a>）。</li></ul>\n<h2 id=\"pages\">本说明的各页</h2>\n<ul><li><a href=\"#doc:input\" data-doc=\"input\" data-anchor=\"\">输入数据</a>：文件格式、转换、UV 数据、名称别名、极性</li><li><a href=\"#doc:settings\" data-doc=\"settings\" data-anchor=\"\">设置</a>：每一项设置的含义</li><li><a href=\"#doc:judgements\" data-doc=\"judgements\" data-anchor=\"\">判别意见</a>：软件对每个物种和整个运行给出的意见</li><li><a href=\"#doc:sample\" data-doc=\"sample\" data-anchor=\"\">样品信息</a>：理论质量、同位素分布与比对</li><li><a href=\"#doc:review\" data-doc=\"review\" data-anchor=\"\">审阅</a>：结果表、筛选、逐物种审阅、快捷键</li><li><a href=\"#doc:viewer\" data-doc=\"viewer\" data-anchor=\"\">自由浏览</a>：色谱、质谱、EIC、标注、保存图片</li><li><a href=\"#doc:export\" data-doc=\"export\" data-anchor=\"\">报告与导出</a>：审阅文件、最终结果、Excel、Word、PDF、图片</li><li><a href=\"#doc:native\" data-doc=\"native\" data-anchor=\"\">与本机程序的关系</a></li><li><a href=\"#doc:faq\" data-doc=\"faq\" data-anchor=\"\">常见问题</a></li><li><a href=\"#doc:troubleshooting\" data-doc=\"troubleshooting\" data-anchor=\"\">错误代码与处理</a></li><li><a href=\"#doc:isotope_offset_guards\" data-doc=\"isotope_offset_guards\" data-anchor=\"\">同位素偏移防护</a>：一项反卷积规则的详细说明</li></ul>",
   "id": "index",
   "source": "web/app/docs/index.md",
   "title": "使用说明"
  },
  {
   "headings": [
    {
     "id": "报告与导出",
     "level": 1,
     "title": "报告与导出"
    },
    {
     "id": "review-file",
     "level": 2,
     "title": "审阅文件"
    },
    {
     "id": "final-results",
     "level": 2,
     "title": "最终结果"
    },
    {
     "id": "files",
     "level": 2,
     "title": "导出文件"
    },
    {
     "id": "xlsx",
     "level": 3,
     "title": "Excel 表格"
    },
    {
     "id": "word-pdf",
     "level": 3,
     "title": "Word 与 PDF 报告"
    },
    {
     "id": "plots",
     "level": 2,
     "title": "图片与图中数据"
    },
    {
     "id": "native-files",
     "level": 2,
     "title": "与本机程序同格式的文件"
    }
   ],
   "html": "<h1 id=\"报告与导出\">报告与导出</h1>\n<p>“报告与导出”页保存审阅文件，导出最终结果、Excel 表格、Word 和 PDF 报告，以及与本机程序相同格式的结果文件。所有文件都在本机生成，由浏览器保存到下载文件夹（或浏览器询问的位置）。</p>\n<h2 id=\"review-file\">审阅文件</h2>\n<p>审阅文件（<code>&lt;运行名&gt;.review.json</code>）记录：每个物种的人工结论、电荷态结论、备注、计入总量，图上的标注，样品信息，审阅人，以及数据文件的指纹（用于确认审阅属于哪个运行）。它不含原始数据和处理结果，文件很小。</p>\n<ul><li><strong>保存审阅文件</strong>（Ctrl+S，任何页面）：保存当前审阅。</li><li><strong>载入审阅文件…</strong>：载入以前保存的审阅，继续审阅或重新导出。会替换当前的审阅内容（先询问）。</li><li><strong>新建空白审阅</strong>：清除当前运行的全部结论和标注（先询问）。</li></ul>\n<p>载入时若审阅文件的数据指纹与当前打开的运行不同，仍按物种编号载入，并提示“审阅文件的数据指纹与当前打开的运行不同……已按物种编号载入，请核对每条结论。”。同一个数据文件用同一方法处理，物种编号相同；换了方法或设置后编号可能不同，请逐条核对。审阅文件中有、当前结果中没有的物种编号会列出，并保留在审阅文件中。</p>\n<p>本机浏览器中的审阅草稿见<a href=\"#doc:review#drafts\" data-doc=\"review\" data-anchor=\"drafts\">审阅草稿</a>；页面可列出并删除本浏览器中保存的全部草稿。</p>\n<h2 id=\"final-results\">最终结果</h2>\n<p>最终结果 = 软件的原始数值 + 审阅结论。每个物种一行，软件的质量、面积、含量等原值不变，另加：</p>\n<ul><li>审阅结论（确认 / 否决 / 存疑 / 未审）、备注；</li><li>是否计入总量；</li><li><strong>最终 %（按审阅结果重算）</strong>。</li></ul>\n<p>“最终 %（按审阅结果重算）”= 该物种在主要计量基准上的面积 ÷ 计入总量的各物种面积之和 × 100。主要计量基准是各物种基础形式的面积；加合物形式合并时是全部形式的面积。默认否决的物种不计入，其余物种（确认、存疑、未审）计入；审阅中明确设定的“计入总量”优先。不计入的物种没有最终 %（空）。软件给出的原始 % 不变，列在旁边。</p>\n<p>页面上方可预览最终结果（“刷新预览”）：各结论的个数、未审的个数（报告中把它们标为“未审”，不会隐藏）。</p>\n<h2 id=\"files\">导出文件</h2>\n<table>\n<thead><tr><th>导出</th><th>文件</th><th>内容</th></tr></thead>\n<tbody>\n<tr><td>最终结果 CSV</td><td><code>.csv</code></td><td>最终结果表；UTF-8 带 BOM、中文列名，Excel 直接打开不乱码</td></tr>\n<tr><td>Excel 表格</td><td><code>.xlsx</code></td><td>多个工作表，见下</td></tr>\n<tr><td>Word 报告</td><td><code>.docx</code></td><td>完整报告，见下</td></tr>\n<tr><td>PDF 报告</td><td><code>.pdf</code></td><td>内容同 Word 报告</td></tr>\n<tr><td>最终结果 JSON</td><td><code>.json</code></td><td>最终结果，供其他程序读取</td></tr>\n<tr><td>原始结果 results.json</td><td><code>_results.json</code></td><td>与本机程序输出同格式的软件结果</td></tr>\n<tr><td>物种表 CSV</td><td><code>.csv</code></td><td>与本机程序输出同格式的物种表（species.csv）</td></tr>\n</tbody></table>\n<h3 id=\"xlsx\">Excel 表格</h3>\n<table>\n<thead><tr><th>工作表</th><th>内容</th></tr></thead>\n<tbody>\n<tr><td>物种结果</td><td>最终结果：软件数值、审阅结论、备注、计入总量、最终 %</td></tr>\n<tr><td>软件原始结果</td><td>软件写出的物种表，含判别意见</td></tr>\n<tr><td>电荷态</td><td>每个物种每个电荷态一行：m/z、软件状态、参照电荷态、同位素峰检验与原因（原文）、EIC 最大强度、审阅结论</td></tr>\n<tr><td>峰表</td><td>UV、TIC 的积分峰表（每个一张表）</td></tr>\n<tr><td>样品信息与理论值</td><td>样品信息、理论质量、相关形式、比对结果、理论同位素分布</td></tr>\n<tr><td>标注</td><td>审阅结论与备注、图上标注</td></tr>\n<tr><td>设置与版本</td><td>运行、方法、软件版本、全部处理设置、软件警告（中文与英文原文）、运行判别意见</td></tr>\n</tbody></table>\n<p>每张表首行冻结、带筛选、数字格式与列宽已设好。</p>\n<h3 id=\"word-pdf\">Word 与 PDF 报告</h3>\n<p>报告的章节：</p>\n<ol><li>样品信息与理论值</li><li>结果概要</li><li>色谱图与峰表</li><li>物种结果（最终）</li><li>审阅结论与备注</li><li>软件判别意见（逐物种）</li><li>逐物种详情（图与说明）</li><li>人工标注</li><li>处理方法与版本</li></ol>\n<p>报告选项：</p>\n<ul><li><strong>报告标题</strong>、<strong>分析人员</strong>；</li><li><strong>物种范围</strong>：已审、需关注和含量前 20 的物种（默认）/ 全部物种 / 只含已确认的物种 / 只含计入总量的物种；</li><li><strong>不要逐物种页</strong>：只写汇总，报告更短；</li><li><strong>在 Word / PDF 报告中包含图</strong>。</li></ul>\n<p>报告中的图由报告生成器按固定版式绘制，与网页上当前的缩放无关。需要某个缩放范围的图时，在网页上保存图片（见下）。</p>\n<h2 id=\"plots\">图片与图中数据</h2>\n<p>“审阅”和“自由浏览”中的每一张图都有：</p>\n<ul><li><strong>保存图片 ▾</strong>：SVG 矢量图，或 PNG 图片（2 倍分辨率）；</li><li><strong>导出数据</strong>：图中各曲线的数据（CSV）。</li></ul>\n<p>都按当前缩放保存。详见<a href=\"#doc:viewer#save-plots\" data-doc=\"viewer\" data-anchor=\"save-plots\">保存图片和导出数据</a>。</p>\n<h2 id=\"native-files\">与本机程序同格式的文件</h2>\n<p>“原始结果 results.json”和“物种表 CSV”与本机程序 <code>lcmsdeconv process</code> 写出的 <code>results.json</code>、<code>species.csv</code> 格式相同，可以用本机程序的工具读取或比较（见<a href=\"#doc:native\" data-doc=\"native\" data-anchor=\"\">与本机程序的关系</a>）。它们只含软件结果，不含审阅。</p>",
   "id": "export",
   "source": "web/app/docs/export.md",
   "title": "报告与导出"
  },
  {
   "headings": [
    {
     "id": "常见问题",
     "level": 1,
     "title": "常见问题"
    },
    {
     "id": "install",
     "level": 2,
     "title": "需要安装什么吗？"
    },
    {
     "id": "upload",
     "level": 2,
     "title": "数据会上传吗？"
    },
    {
     "id": "speed",
     "level": 2,
     "title": "处理需要多久？"
    },
    {
     "id": "different-results",
     "level": 2,
     "title": "为什么网页版和本机程序的结果不完全一样？"
    },
    {
     "id": "raw-files",
     "level": 2,
     "title": "能打开 Thermo、Waters 或 Agilent 的原始文件吗？"
    },
    {
     "id": "percent",
     "level": 2,
     "title": "物种表中的百分比是怎么算的？"
    },
    {
     "id": "reject-effect",
     "level": 2,
     "title": "否决一个物种会改变其他物种的含量吗？"
    },
    {
     "id": "second-charge",
     "level": 2,
     "title": "“无第二电荷态”是什么意思？"
    },
    {
     "id": "judgements",
     "level": 2,
     "title": "软件的判别意见可信吗？"
    },
    {
     "id": "resume",
     "level": 2,
     "title": "审阅做到一半关了页面怎么办？"
    },
    {
     "id": "save-image",
     "level": 2,
     "title": "能把谱图保存为图片吗？"
    },
    {
     "id": "fonts",
     "level": 2,
     "title": "报告中的中文显示为方框怎么办？"
    },
    {
     "id": "large-files",
     "level": 2,
     "title": "文件很大，处理时页面停止响应或报内存不足"
    }
   ],
   "html": "<h1 id=\"常见问题\">常见问题</h1>\n<h2 id=\"install\">需要安装什么吗？</h2>\n<p>不需要。解压文件夹，双击 <code>index.html</code> 即可，用 Chrome 或 Edge（较新版本）打开；其他浏览器（如 Firefox）未经测试。程序完全离线运行，不需要网络，也不需要 Python。</p>\n<h2 id=\"upload\">数据会上传吗？</h2>\n<p>不会。数据文件只在浏览器内存中读取和处理，不发送到任何地方。审阅草稿只保存在本机浏览器中。见<a href=\"#doc:native#privacy\" data-doc=\"native\" data-anchor=\"privacy\">离线与数据安全</a>。</p>\n<h2 id=\"speed\">处理需要多久？</h2>\n<p>取决于文件大小和方法：几十 MB 的运行通常几分钟。第一次打开页面时处理引擎需要几十秒启动。处理期间可以在“自由浏览”中查看数据。</p>\n<h2 id=\"different-results\">为什么网页版和本机程序的结果不完全一样？</h2>\n<p>网页版只用峰梳估计器判断电荷；本机程序默认用电荷网络。两者用同样的峰梳估计器时，结果相同，最后几位小数可能因数学库不同略有差别。见<a href=\"#doc:native#differences\" data-doc=\"native\" data-anchor=\"differences\">与本机程序的差别</a>。</p>\n<h2 id=\"raw-files\">能打开 Thermo、Waters 或 Agilent 的原始文件吗？</h2>\n<p>不能直接打开。请先用 msconvert 转换为 mzML 或 mzMLb（见<a href=\"#doc:input#msconvert\" data-doc=\"input\" data-anchor=\"msconvert\">用 msconvert 转换</a>）。</p>\n<h2 id=\"percent\">物种表中的百分比是怎么算的？</h2>\n<p>软件的百分比是各物种基础形式（或合并加合物形式后全部形式）的面积占比，见<a href=\"#doc:review#basis\" data-doc=\"review\" data-anchor=\"basis\">含量基准</a>。审阅后的“最终 %（按审阅结果重算）”只在计入总量的物种之间重新归一化，见<a href=\"#doc:export#final-results\" data-doc=\"export\" data-anchor=\"final-results\">最终结果</a>。</p>\n<h2 id=\"reject-effect\">否决一个物种会改变其他物种的含量吗？</h2>\n<p>软件的原始百分比不变。“最终 %（按审阅结果重算）”中，否决的物种默认不计入总量，其余物种的最终 % 相应变大。可以用“计入总量”逐个改变这一默认。</p>\n<h2 id=\"second-charge\">“无第二电荷态”是什么意思？</h2>\n<p>多电荷分析物（寡核苷酸、肽段、蛋白）通常同时出现几个电荷态。只确认了一个电荷态的物种被标出，提醒您核对：它可能是另一物种的同位素峰、加合物或噪声，也可能是真实的低丰度物种。见<a href=\"#doc:judgements#no-second-charge-state\" data-doc=\"judgements\" data-anchor=\"no-second-charge-state\">判别意见：无第二电荷态</a>。</p>\n<h2 id=\"judgements\">软件的判别意见可信吗？</h2>\n<p>判别意见是软件根据它掌握的数据给出的提示，不是结论。每条意见说明依据（数值、规则）并保留英文原文；最终由审阅人判断。见<a href=\"#doc:judgements\" data-doc=\"judgements\" data-anchor=\"\">判别意见</a>。</p>\n<h2 id=\"resume\">审阅做到一半关了页面怎么办？</h2>\n<p>审阅内容自动保存在本机浏览器中。重新打开同一个数据文件并用同一方法处理后，草稿自动恢复。为保险起见，请随时按 Ctrl+S 保存审阅文件；之后可在“报告与导出”中载入它。见<a href=\"#doc:review#drafts\" data-doc=\"review\" data-anchor=\"drafts\">审阅草稿</a>。</p>\n<h2 id=\"save-image\">能把谱图保存为图片吗？</h2>\n<p>能。每张图上方的“保存图片 ▾”可保存为 SVG 矢量图或 PNG 图片（2 倍分辨率），“导出数据”把图中曲线存为 CSV。都按当前缩放保存。见<a href=\"#doc:viewer#save-plots\" data-doc=\"viewer\" data-anchor=\"save-plots\">保存图片和导出数据</a>。</p>\n<h2 id=\"fonts\">报告中的中文显示为方框怎么办？</h2>\n<p>PDF 报告内嵌了中文字体，PNG 图片是位图，二者在任何电脑上显示相同。SVG 图片按名称引用字体，由打开它的电脑提供。Word 报告不内嵌字体：正文的中文指定为宋体，由打开它的电脑提供；中文版 Windows 和 Office 都带宋体。在没有中文字体的电脑上，请改用 PDF 报告。</p>\n<h2 id=\"large-files\">文件很大，处理时页面停止响应或报内存不足</h2>\n<p>关闭其他标签页，或用“分析时间窗”只处理感兴趣的时间段，或用本机程序处理。见<a href=\"#doc:troubleshooting#e_mem\" data-doc=\"troubleshooting\" data-anchor=\"e_mem\">E_MEM：内存不足</a>。</p>",
   "id": "faq",
   "source": "web/app/docs/faq.md",
   "title": "常见问题"
  },
  {
   "headings": [
    {
     "id": "输入数据",
     "level": 1,
     "title": "输入数据"
    },
    {
     "id": "formats",
     "level": 2,
     "title": "数据文件格式"
    },
    {
     "id": "msconvert",
     "level": 2,
     "title": "用 msconvert 转换原始文件"
    },
    {
     "id": "uv-csv",
     "level": 2,
     "title": "UV 数据（可选）"
    },
    {
     "id": "aliases",
     "level": 2,
     "title": "名称别名（可选）"
    },
    {
     "id": "polarity",
     "level": 2,
     "title": "极性"
    },
    {
     "id": "memory",
     "level": 2,
     "title": "文件大小与内存"
    }
   ],
   "html": "<h1 id=\"输入数据\">输入数据</h1>\n<h2 id=\"formats\">数据文件格式</h2>\n<p>网页版读取两种格式：</p>\n<table>\n<thead><tr><th>格式</th><th>扩展名</th><th>说明</th></tr></thead>\n<tbody>\n<tr><td>mzML</td><td><code>.mzML</code>、<code>.xml</code></td><td>开放的标准格式（文本 + base64 数组）</td></tr>\n<tr><td>mzMLb</td><td><code>.mzMLb</code>、<code>.h5</code></td><td>mzML 存入 HDF5，数组可压缩（gzip），文件小、读取快</td></tr>\n</tbody></table>\n<p>mzMLb 的数组须不压缩或用 gzip（zlib）压缩；用其他压缩过滤器（如 Blosc）写的 mzMLb 网页版读不了（错误代码 E_INPUT），请用 msconvert 重新转换或转为 mzML。</p>\n<p>谱图可以是轮廓（profile）或质心（centroid）数据。文件中的 UV 色谱（如 PDA 或 VWD 通道）会一并读入；没有 UV 时也可另给 UV 文件（见下）。</p>\n<p>读入文件后，页面显示扫描数、保留时间范围、m/z 范围、极性和估计内存。原始数据读入后就可以在“自由浏览”中查看，不必等处理完成。</p>\n<h2 id=\"msconvert\">用 msconvert 转换原始文件</h2>\n<p>仪器厂商的原始文件（Thermo <code>.raw</code>、Waters <code>.raw</code> 文件夹、Agilent <code>.d</code> 文件夹）需要先用 ProteoWizard 的 msconvert 转换。建议：</p>\n<pre><code>msconvert run.raw --mzMLb -o out/\nmsconvert run.raw --mzML --zlib -o out/</code></pre>\n<p>第一行写 mzMLb，第二行写压缩数组的 mzML；在 msconvert 的图形界面中选择相应的输出格式也可以。注意：</p>\n<ul><li>无需峰拾取（peakPicking）或其他滤波器：轮廓数据可直接处理。</li><li>Waters 数据通常含锁定喷雾（lockspray）功能。本机程序默认读取 MS1 扫描最多的功能；需要锁定质量校正时在方法中设定锁定质量（见<a href=\"#doc:settings#lock-mass\" data-doc=\"settings\" data-anchor=\"lock-mass\">设置：锁定质量</a>）。</li><li>有些转换器不写扫描极性。这时处理前需要说明极性（见下文“极性”）。</li></ul>\n<p>本机程序（lcmsdeconv）还能直接读取 Thermo <code>.raw</code>；网页版不能。</p>\n<h2 id=\"uv-csv\">UV 数据（可选）</h2>\n<p>当 UV 色谱不在 mzML/mzMLb 中时，可在“处理”页的“UV 数据（可选）”中给一个两列文本文件：</p>\n<ul><li>第一列保留时间（分钟），第二列吸光度（AU）。</li><li>第一行是列名（例如 <code>time_min,absorbance</code>）；以 <code>#</code> 开头的行是注释。</li><li><code>.csv</code> 文件用逗号分隔；<code>.txt</code> 文件用制表符分隔。</li></ul>\n<p>示例：</p>\n<pre><code>time_min,absorbance\n0.000,0.00012\n0.005,0.00013\n0.010,0.00011</code></pre>\n<p>UV 与 MS 之间有时间差（检测池到离子源的管路），软件会估计或按设置计算这个时间差（见<a href=\"#doc:settings#uv-delay\" data-doc=\"settings\" data-anchor=\"uv-delay\">设置：UV 与 MS 的时间差</a>）。</p>\n<h2 id=\"aliases\">名称别名（可选）</h2>\n<p>别名用于在页面、结果和导出文件中把运行名称、通道名称中的某段文字换成另一段，例如把内部编号换成“样品A”。在“处理”页的“名称别名（可选）”中选一个 UTF-8 文本文件（<code>.txt</code>、<code>.tsv</code> 或 <code>.csv</code>），每行一对：</p>\n<pre><code># 注释行以 # 开头\nXYZ-0001=样品A\nXYZ-0002=样品B</code></pre>\n<p>规则：每行在第一个 <code>=</code> 处分开，左边是原文字，右边是显示的文字，两边的空格忽略；空行和 <code>#</code> 开头的行跳过。别名只在本页使用，不保存到浏览器。与本机程序的 <code>--alias OLD=NEW</code>、<code>--alias-file</code> 相同。</p>\n<h2 id=\"polarity\">极性</h2>\n<p>方法规定处理哪种极性（自动、正离子、负离子或两种）。文件中的每张扫描通常标明极性。</p>\n<p>有些转换器不写扫描极性。含这类扫描的运行需要说明它们的极性才会处理：在“处理”页的“未标极性的扫描按”中选择正离子、负离子或“按极性切换周期”。所说明的极性与文件中已标的扫描矛盾时拒绝处理（错误代码 E_POLARITY，见<a href=\"#doc:troubleshooting#e_polarity\" data-doc=\"troubleshooting\" data-anchor=\"e_polarity\">错误代码</a>）。也可在方法中设定（见<a href=\"#doc:settings#assume-polarity\" data-doc=\"settings\" data-anchor=\"assume-polarity\">设置：未标极性的扫描</a>）。</p>\n<h2 id=\"memory\">文件大小与内存</h2>\n<p>浏览器中单个处理引擎约有 3 GB 内存上限。读入文件后页面显示估计内存；超过上限时会提示。处理很大的运行时：</p>\n<ul><li>关闭其他占内存的标签页；</li><li>用“分析时间窗”只处理运行的一部分（见<a href=\"#doc:settings#rt-window\" data-doc=\"settings\" data-anchor=\"rt-window\">设置：分析时间窗</a>）；</li><li>或在本机程序中处理（见<a href=\"#doc:native#run-natively\" data-doc=\"native\" data-anchor=\"run-natively\">与本机程序的关系</a>）。</li></ul>\n<p>内存不足时处理会停止，错误代码 E_MEM（见<a href=\"#doc:troubleshooting#e_mem\" data-doc=\"troubleshooting\" data-anchor=\"e_mem\">错误代码</a>）。</p>",
   "id": "input",
   "source": "web/app/docs/input.md",
   "title": "输入数据"
  },
  {
   "headings": [
    {
     "id": "同位素偏移守卫",
     "level": 1,
     "title": "同位素偏移守卫"
    },
    {
     "id": "问题所在-一组峰梳-两个包络",
     "level": 2,
     "title": "问题所在：一组峰梳，两个包络"
    },
    {
     "id": "游走守卫-isotope_offset_walk",
     "level": 2,
     "title": "游走守卫（isotopeoffsetwalk）"
    },
    {
     "id": "加合物游走做什么",
     "level": 3,
     "title": "加合物游走做什么"
    },
    {
     "id": "守卫增加了什么",
     "level": 3,
     "title": "守卫增加了什么"
    },
    {
     "id": "为什么是-0-8-个间距",
     "level": 3,
     "title": "为什么是 0.8 个间距"
    },
    {
     "id": "游走守卫带来的变化",
     "level": 3,
     "title": "游走守卫带来的变化"
    },
    {
     "id": "局限",
     "level": 3,
     "title": "局限"
    },
    {
     "id": "共享守卫-isotope_offset_shared",
     "level": 2,
     "title": "共享守卫（isotopeoffsetshared）"
    },
    {
     "id": "共享证据规则",
     "level": 3,
     "title": "共享证据规则"
    },
    {
     "id": "守卫增加了什么-2",
     "level": 3,
     "title": "守卫增加了什么"
    },
    {
     "id": "共享守卫带来的变化",
     "level": 3,
     "title": "共享守卫带来的变化"
    },
    {
     "id": "为什么默认关闭",
     "level": 3,
     "title": "为什么默认关闭"
    },
    {
     "id": "同位素何时算已分辨",
     "level": 2,
     "title": "同位素何时算已分辨"
    },
    {
     "id": "设置",
     "level": 2,
     "title": "设置"
    },
    {
     "id": "追踪记录",
     "level": 2,
     "title": "追踪记录"
    },
    {
     "id": "相关设置",
     "level": 2,
     "title": "相关设置"
    }
   ],
   "html": "<h1 id=\"同位素偏移守卫\">同位素偏移守卫</h1>\n<p><a href=\"#doc:isotope_offset_guards\" data-doc=\"isotope_offset_guards\" data-anchor=\"\">English</a></p>\n<p>方法文件 <code>deconvolution</code> 段中有两项设置，针对这样一种情况：一个弱物种与某个较强物种的某一加合物形式相差约一个同位素间距（1.0034 Da）。两项设置防止把这个弱物种读成那个加合物形式：</p>\n<table>\n<thead><tr><th>设置</th><th>守卫的步骤</th><th>默认值</th></tr></thead>\n<tbody>\n<tr><td><code>isotope_offset_walk</code></td><td>加合物游走：把候选质量沿加合物阶梯向下移到一个较轻的物种上</td><td>所有方法中均<strong>开启</strong></td></tr>\n<tr><td><code>isotope_offset_shared</code></td><td>共享证据规则：一个组分的包络若已由较强组分的列解释，就舍去该组分</td><td>所有方法中均关闭</td></tr>\n</tbody></table>\n<p>两者都只在仪器能分辨同位素的地方起作用（见<a href=\"#同位素何时算已分辨\" data-anchor=\"同位素何时算已分辨\">同位素何时算已分辨</a>）；在同位素峰未分辨的谱图上，两者都不起任何作用。默认值所依据的测量结果见<a href=\"#游走守卫带来的变化\" data-anchor=\"游走守卫带来的变化\">游走守卫带来的变化</a>和<a href=\"#共享守卫带来的变化\" data-anchor=\"共享守卫带来的变化\">共享守卫带来的变化</a>；变更条目见 <a href=\"changes.md\">changes.md</a>（英文），完整记录见 <a href=\"../dev/next-version/detection_plan.md\">dev/next-version/detection_plan.md</a>（英文）。</p>\n<h2 id=\"问题所在-一组峰梳-两个包络\">问题所在：一组峰梳，两个包络</h2>\n<p>同位素已分辨时，一个包络就是一排同位素峰，在中性质量上相隔 1.0034 Da（在 m/z 上为 1.0034/z），形如梳子（下称“峰梳”）。另一个包络若整体偏移一个间距，它的每个峰都会落在第一个包络的某个峰上。这时两者只在峰梳各峰的高度上有差别，能区分它们的只有各自包络的中心位置。</p>\n<p>!<a href=\"figures/isotope_offset_guards_zh.png\">较强物种的 +DIPEA 加合物形式与比它低一个同位素的弱物种共用每一个同位素峰；向下游走一个 DIPEA 后，弱物种落在离较强物种基础包络中心一个同位素处</a></p>\n<p><em>(a) 同位素已分辨时，较强物种的 +DIPEA 加合物形式（6980.6 Da）与比它低一个同位素的弱物种：弱物种的每个峰都落在该加合物形式的某个峰上；两者的包络中心相差 1.0034 Da。(b) 加合物游走把弱物种向下移一个 DIPEA，落点位于较强物种基础包络中心下方 1.0034 Da 处：在游走自身的窗口之内，但超出游走守卫允许的距离。此例仿照在公开的 IP-RPLC GalNAc 偶联物运行中追踪到的一个案例（6979.72 Da 游走到 6851.36 Da，落点偏 0.90 Da）；图由 <code>scripts/plot_isotope_offset_guards.py --zh</code> 绘制。</em></p>\n<p>区域解码中有两个步骤在比较质量时使用的窗口比一个间距更宽：</p>\n<ul><li><strong>加合物游走</strong>接受的落点，最远可距较轻包络的实测中心半个包络 σ（包络 σ 即同位素包络的标准差；6.8 kDa 处半个包络 σ 为 1.3 Da）；</li><li><strong>共享证据规则</strong>只要较强组分的某一列落在一个组分的包络两侧两个包络 σ 以内（6.5 kDa 处约 5 Da），就把该包络算作已由这一列解释。</li></ul>\n<p>因此，一个与较强物种某一加合物形式相差一个间距的弱物种，在这两步中都会被读成那个加合物形式：游走把它移到较强物种上（随后拟合把它的离子当作那个加合物形式），共享证据规则把它的证据交给那个物种的加合物形式列，并将它舍去。两种情况都不会在报告中留下任何痕迹：这个物种只是没有被列出。</p>\n<h2 id=\"游走守卫-isotope_offset_walk\">游走守卫（<code>isotope_offset_walk</code>）</h2>\n<h3 id=\"加合物游走做什么\">加合物游走做什么</h3>\n<p>解码器给出候选质量。若一个候选的包络是某个物种的加合物形式（+Na、+K、+TEA、+DIPEA ……），它的中心就落在那个加合物形式上；而加合物只会增加质量，拟合从这里无法表示较轻的基础形式（即不带加合物的形式）。对每个用完整加合物模型拟合的候选（其解释量至少为该区域迄今最强拟合的 0.1 %），拟合会尝试把它的中心向下游走：</p>\n<ol><li>读取候选自己的电荷态（解码器门控测得的那些），最多取其中最低的 12 个。</li><li>对方法加合物库中的每一种加合物质量位移（取平均质量；IP-RPLC 列表中为 TEA 101.19、DIPEA 129.24、HFIP 168.04、Na 21.98、K 38.09 Da），在这些电荷态上寻找较轻形式的包络。若在候选于该处显示的电荷态中，至少有 60 %（四舍五入取整，且不少于两个）的电荷态上这些包络高出噪声三个 σ，且高度至少为当前包络的一半，这一步就可行；取其中最高的一步，然后继续游走，最多三步。</li><li>较轻形式必须是一个独立的包络，中心就在游走的落点处：包络中心从原始谱图测得（每个电荷态做一次均值漂移，再取各电荷态的中位数），且必须在落点的半个包络 σ（至少 0.5 Da）以内。</li><li>在落点处重新拟合候选；若重新拟合所解释的谱图强度比在候选自身质量处的拟合至少多 1 %（相对值，即至少为后者的 1.01 倍），就采纳这次游走。</li></ol>\n<p>落点等于候选质量减去各步的加合物质量位移，而候选质量是解码器的读数：在四个公开 Orbitrap 运行中，被采纳的 18 次游走，落点距较轻包络中心 0.02 至 0.72 Da（中位数 0.38 Da）。</p>\n<h3 id=\"守卫增加了什么\">守卫增加了什么</h3>\n<p>在第 4 步之后、游走即将被采纳时：若落点距较轻包络的实测中心达到 0.8 个间距（0.80 Da）或更远，并且仪器在游走所读电荷态中的一半或更多上能分辨同位素，就拒绝这次游走。候选改在自身质量处拟合，此后的每条规则（包括共享证据规则）都按这一质量判定它。</p>\n<p>在图中的例子里，弱物种位于较强物种 +DIPEA 加合物形式下方 1.0034 Da 处；它向下游走一个 DIPEA 后，落点位于较强物种基础包络中心下方 1.0034 Da 处。它的同位素峰就是较强物种 +DIPEA 加合物形式的同位素峰，因此在落点处重新拟合会把这些峰解释为那个加合物形式，解释量增加；没有守卫时，游走被采纳，弱物种就消失了。</p>\n<h3 id=\"为什么是-0-8-个间距\">为什么是 0.8 个间距</h3>\n<p>游走到一个相差一个同位素的较轻物种上时，落点距其中心约一个间距；在方法的加合物中加入三丁胺后，在公开的 IP-RPLC GalNAc 偶联物运行中追踪到的两例（6979.72 Da 游走到 6851.36 Da，一步 DIPEA；6673.05 Da 游走到 6448.71 Da），落点都偏 0.90 Da。内置方法在四个公开运行中采纳的每次游走，落点都在 0.72 Da 以内（最远的一次：6870.89 Da 游走到 6793.99 Da，即 IP-HILIC 偶联物运行的主物种，两步钾，落点 6794.71 Da，偏 0.718 个间距）。0.8 个间距介于两者之间；它比已采纳的最远一次游走只高出 0.08 个间距。该阈值是代码中的常量（<code>refine.ISOTOPE_WALK_OFFSET</code>），不是方法设置。</p>\n<h3 id=\"游走守卫带来的变化\">游走守卫带来的变化</h3>\n<p>每组数据都在守卫开、关两种情况下各处理一次，其余设置均与内置方法相同：</p>\n<table>\n<thead><tr><th>数据</th><th>开启守卫后的变化</th></tr></thead>\n<tbody>\n<tr><td>合成寡核苷酸：<code>oligo_iprp</code>、<code>oligo_iprp_centroid</code>、<code>oligo_rda</code>、<code>oligo_orbitrap</code>、<code>oligo_orbitrap_lowres</code>，各 6 次运行</td><td>假阳性少 8 个（2、0、0、5、1），没有增加；每个真实物种都与之前一样被找到，各丰度档的召回率不变</td></tr>\n<tr><td>合成 <code>protein_tof</code>、<code>peptide_qtof</code>、<code>polymer</code>，各 6 次运行</td><td>物种相同；一次 polymer 运行中有一次游走被拒绝（见下文）</td></tr>\n<tr><td>四个公开 Orbitrap 寡核苷酸运行</td><td>物种逐一相同</td></tr>\n<tr><td>基于其中三个运行的 63 个加标文件</td><td>找到 81 个加标物，关闭守卫时为 79 个（一个 0.05 % 的 6488.0 Da 加标物在另外两个文件中也被找到）；一个 6979.8 Da 的弱物种（0.013 %）在其所属运行的加标文件中，被列为物种的文件多了 3 个；另有三个条目各多出现一次，两个条目各少出现一次</td></tr>\n<tr><td>37 个公开多肽 Q-TOF 文件</td><td>物种逐一相同</td></tr>\n<tr><td>保密项目1（11 次 Waters RDa 运行，92 个已复核行）</td><td>找到的已复核行相同，报告与 F1 相同；一个物种在其运行中的占比从 0.079 % 变为 0.082 %</td></tr>\n</tbody></table>\n<p>在 IP-RPLC 加合物中加入三丁胺后（<code>deconvolution.adducts.include: [TBA]</code>，内置列表中没有三丁胺），守卫在公开的 IP-RPLC GalNAc 偶联物运行中找回了 6979.8 Da（作为 6777.31 Da 的 +2TEA 加合物形式），并在该运行 21 个加标文件中的 18 个中找回（15 个作为物种，3 个作为那个加合物形式），比只加三丁胺时多 16 个。</p>\n<h3 id=\"局限\">局限</h3>\n<ul><li><strong>若候选自身的质量读数就与其加合物形式相差约一个同位素，它的游走同样会被拒绝。</strong> 在上面那次 polymer 运行中（<code>polymer</code> seed 1002），一个 7829.61 Da 的候选（它是主物种 +2K 加合物形式的读数，偏轻 0.85 Da）游走两步钾到 7753.43 Da，比主物种的中心（7754.26 Da）低 0.83 Da。守卫拒绝了这次游走；候选在自身质量处拟合，随后被共享证据规则舍去，主物种仍与之前一样被找到（质量变动 0.0008 Da）。如果没有别的候选找到主物种，主物种就会被漏掉：守卫检验的是落点与中心的距离，而不是候选读数与其加合物形式的距离。</li><li><strong>余量很小。</strong> 公开运行中已采纳的最远一次游走，落点偏 0.72 Da；若某次运行的解码器读数更分散，一次正确的游走也可能落在 0.8 Da 之外而被拒绝。追踪记录会记下每一次拒绝（见下文），因此这类情况可以找出来。</li><li><strong>游走守卫不覆盖共享证据规则。</strong> 被游走守卫保留在自身质量处的弱物种，仍可能被认为已由较强物种的加合物形式列解释而被舍去；那一步由共享守卫负责。</li></ul>\n<h2 id=\"共享守卫-isotope_offset_shared\">共享守卫（<code>isotope_offset_shared</code>）</h2>\n<h3 id=\"共享证据规则\">共享证据规则</h3>\n<p>区域拟合之后，按强度从强到弱逐个处理组分。一个组分的某一列（其基础形式或某个加合物形式的一个电荷态）若满足以下条件就算作共享：某个较强组分有一列与它相距不超过两个包络 σ（按 m/z 计；若一个峰宽更宽，则取一个峰宽），且系数至少一样大（下文称这一列“占住”了它）。若一个组分拟合强度的 80 % 或更多是共享的，它就作为较强物种的一种读数被舍去，除非 <code>shared_evidence_own_columns</code> 凭它自己的基础列保留它，或者 <code>shared_evidence_elution</code>（默认开启）发现共享列的离子与每一个较强组分都分开洗脱（见 <a href=\"usage.md\">usage.md</a> 中“Finding more of what is there”一节）。</p>\n<h3 id=\"守卫增加了什么-2\">守卫增加了什么</h3>\n<p>对于包络中心就在其自身质量处的组分，较强物种中与它相差约一个同位素的加合物列不再占住它的基础包络：</p>\n<ol><li>取该组分已测得且已分辨的基础电荷态：它在该电荷态上有基础列，解码器门控测得了该电荷态，并且同位素间距至少为两个峰宽。</li><li>测量它在这些电荷态上的包络中心，从加和谱测得，方法与游走相同。若一个中心也测不到，或中心距该组分的质量超过半个间距，守卫就不作判断：若该组分其实是对较强物种某一加合物形式的读数，它的包络中心就在那个加合物形式上，因此仍会被舍去。</li><li>在上述某个电荷态上的基础列，不再被同一电荷态上这样的较强物种加合物列占住：该加合物形式按其平均质量放置后，距上述中心 0.5 至 1.5 个间距（取最近的整数，即偏离一个同位素）。其他任何占住它的较强列仍然占住它。</li></ol>\n<p>守卫不改变以下各列的处理：较强物种的基础列（它们的位置由该物种自己实测的包络决定）、其他电荷态上的列（对应电荷误读）以及该组分自己的加合物列。守卫在洗脱检验之前运行，因此也能释放这样一种列：其离子虽然分开洗脱，洗脱检验却仍让它被占住（较强物种在该列窗口中的信号多出许多倍时）；若守卫使共享占比降到 80 % 以下，洗脱检验就不再运行。</p>\n<h3 id=\"共享守卫带来的变化\">共享守卫带来的变化</h3>\n<p>在游走守卫开启的情况下，分别开、关共享守卫测得：</p>\n<table>\n<thead><tr><th>数据</th><th>开启共享守卫后的变化</th></tr></thead>\n<tbody>\n<tr><td>合成寡核苷酸预设（同上）</td><td>假阳性多 6 个（2、2、0、1、1）；各丰度档的召回率不变。其中五个与合成数据中某个较强物种的加合物形式相距 0.5 至 1.8 Da；第六个比合成数据中某个较强物种的一个加合物形式高 2.8 Da（其包络中心高 2.6 Da）；若按解码器对该物种偏重 1.38 Da 的读数（这个读数本身也是假阳性）来放置该加合物形式，它与该加合物形式约相差一个同位素</td></tr>\n<tr><td>四个公开 Orbitrap 运行</td><td>IP-RPLC GalNAc 偶联物运行中多出一个弱物种（3749.72 Da，15.2 min，0.003-0.004 %，只有一个电荷态，因此单独列出；其提取离子流图在该处出峰，文献中未列出）；其余三个运行没有变化</td></tr>\n<tr><td>63 个加标文件</td><td>3749.72 Da 出现在该运行全部 21 个文件中；在一个文件中，6488.0 Da 加标物的 +Na 加合物形式被报告为一个独立物种，在另一个文件中它被关联到该加标物；在第三个文件中，6432.55 Da 的 +TBAO 加合物形式被单独列出，而只开游走守卫时它计入该物种</td></tr>\n<tr><td>37 个公开多肽 Q-TOF 文件</td><td>在一个文件中，两个相差 1.28 Da 的共洗脱物种之一（2868.10 Da，为最强物种的 1.45 %）不再被报告</td></tr>\n<tr><td>保密项目1</td><td>没有变化</td></tr>\n<tr><td>合成 <code>protein_tof</code>、<code>peptide_qtof</code>、<code>polymer</code></td><td>未测量</td></tr>\n</tbody></table>\n<p>加入三丁胺后，共享守卫还在该公开运行中找回了 6673.03 Da（0.023 %，未经提取离子流图确认：它与 6448.71 Da 的 +2TEA+Na 加合物形式相差 0.04 Da，可能就是那个加合物形式），并在 21 个加标文件中的 2 个中找回。</p>\n<h3 id=\"为什么默认关闭\">为什么默认关闭</h3>\n<p>共享守卫释放出来的，可能是一个独立物种，但同样常见的是较强物种的加合物形式或几种加合物形式的混合：在每个质量都已知的合成运行中，它增加的全是假阳性；在真实运行中，它增加了一个文献未列出、只有一个电荷态的弱物种，把一个加标物的加合物形式拆成了独立物种，并丢失了两个共洗脱多肽物种中的一个。若预期某个弱物种与一个共洗脱相邻物种的加合物形式相差一个同位素，可以对该样品开启它，并检查它增加了什么（追踪记录会记下它保留的每个组分）。</p>\n<h2 id=\"同位素何时算已分辨\">同位素何时算已分辨</h2>\n<p>两个守卫都把这样的电荷态算作已分辨：在其 m/z 处，同位素间距（1.0034/z m/z）至少为两个峰宽（FWHM）。这一条件在两个守卫中都是固定的，与 <code>deconvolution.mono_min_spacing_fwhm</code> 的取值无关（RDa 方法为读取单同位素质量把后者设为 1.5）。游走守卫要求游走所读电荷态（最多为候选最低的 12 个）中一半或更多满足这一条件；共享守卫逐个电荷态判断。</p>\n<p>在飞行时间仪器上，分辨率在整个 m/z 范围内恒定，峰宽随 m/z 增大，因此无论电荷多少，这一条件都是一个质量上限：约为分辨率乘以 0.5 Da。在 Orbitrap 上，分辨率与 m/z 的平方根成反比；当质量乘以其 m/z 的平方根小于某个常数时，该电荷态算作已分辨。</p>\n<table>\n<thead><tr><th>内置方法</th><th>仪器</th><th>同位素已分辨的范围</th></tr></thead>\n<tbody>\n<tr><td><code>rda_iprp_neg_oligo</code></td><td>飞行时间，15 000</td><td>约 7.5 kDa 以下</td></tr>\n<tr><td><code>sec_native</code></td><td>飞行时间，20 000</td><td>约 10 kDa 以下</td></tr>\n<tr><td><code>iprp_neg_oligo</code>、<code>rplc_pos_protein</code>、<code>polymer_pos</code>、<code>hilic_glycan</code>、<code>small_molecule_switching</code></td><td>飞行时间，30 000</td><td>约 15 kDa 以下</td></tr>\n<tr><td><code>qtof_rplc_pos_peptide</code></td><td>飞行时间，45 000</td><td>约 22.5 kDa 以下</td></tr>\n<tr><td><code>orbitrap_iprp_neg_oligo</code></td><td>Orbitrap，m/z 200 处 140 000</td><td>质量 x sqrt(m/z) 小于约 993 000：m/z 1000 处至 31 kDa，m/z 2500 处至 20 kDa，m/z 4000 处至 16 kDa</td></tr>\n<tr><td><code>orbitrap_topdown</code></td><td>Orbitrap，m/z 200 处 120 000</td><td>质量 x sqrt(m/z) 小于约 851 000：m/z 1000 处至 27 kDa，m/z 2500 处至 17 kDa，m/z 4000 处至 13.5 kDa</td></tr>\n</tbody></table>\n<p>使用 <code>orbitrap_iprp_neg_oligo</code> 且扫描到 m/z 2500 时，约 20 kDa 以下每个电荷态都已分辨（扫描到 m/z 4000 时为 16 kDa），再往上只有较高的电荷态已分辨；游走守卫读取最低的 12 个电荷态，在其中不到一半已分辨时不再起作用：约从 26 kDa 起（扫描到 m/z 4000 时为 23 kDa），此处假定扫描范围内的每个电荷态都可见。这些上限来自方法的 <code>instrument</code> 段：方法描述的分辨率不同，上限也随之移动。</p>\n<h2 id=\"设置\">设置</h2>\n<p>在方法文件中：</p>\n<pre><code class=\"lang-yaml\">deconvolution:\n  isotope_offset_walk: true      # 默认值；false 恢复原来的游走\n  isotope_offset_shared: false   # 默认值；true 释放弱物种的基础包络</code></pre>\n<p>方法文件中没有写出的设置取其默认值，且不给出警告：每个内置方法，以及 0.1.3 或更早版本保存的每个方法文件副本（当时这两项设置都不存在），都会开启游走守卫。<code>Method.to_yaml</code> 会写出每一项设置，因此只有在这两项设置出现之后、默认值切换之前（两者都在 2026-12-15）由开发版保存的副本会写着 <code>isotope_offset_walk: false</code>，从而保持守卫关闭；如需在这类副本中启用守卫，把该值改为 <code>true</code>。<code>results.json</code> 在 <code>software.settings</code> 下列出这两项设置及本次运行使用的值。</p>\n<p>在 Python 中：</p>\n<pre><code class=\"lang-python\">from lcmsdeconv.core.method import Method\nfrom lcmsdeconv.process import process_run\n\nm = Method.load(\"orbitrap_iprp_neg_oligo\")\nm.deconvolution.isotope_offset_walk = False   # 原来的游走\nm.deconvolution.isotope_offset_shared = True  # 开启共享守卫\nresult = process_run(run, m)</code></pre>\n<p><code>lcmsdeconv.deconv.pipeline.DeconvParams</code>（较底层的 <code>deconvolve_spectrum</code> 的参数）把两者都保持为 <code>False</code>；<code>process_run</code> 按方法设置它们。</p>\n<h2 id=\"追踪记录\">追踪记录</h2>\n<p><code>process_run(run, method, trace=[])</code> 会为每个区域向列表填入一条记录，其 <code>stages</code> 保存解码的各个步骤。两个守卫增加的记录：</p>\n<ul><li>游走守卫：它拒绝的、而重新拟合本会采纳的每一次游走，各一条记录：<code>stage</code> 为 <code>walk</code>，<code>outcome</code> 为 <code>isotope_offset</code>，<code>candidate</code>（解码器给出的质量），<code>mass</code>（被拒绝的落点），<code>centre</code>（较轻包络的实测中心）；</li><li>共享守卫：结果被它改变的每个组分，各一条记录：<code>stage</code> 为 <code>fit</code>，<code>outcome</code> 为 <code>isotope_offset</code>，<code>mass</code>；<code>kept</code>（规则对它的处理：<code>whole</code>，或者 <code>flagged</code>，即 <code>shared_evidence_own_columns</code> 保留了它、但不含被占住的加合物列）；<code>otherwise</code>（若被释放的列仍被占住，规则会如何处理它：<code>flagged</code> 或 <code>dropped</code>；洗脱检验沿用实际得出的结果，不对被释放的列重新运行）；<code>centre</code>；<code>columns</code>（每个被释放的列：电荷、标签、系数）；<code>holders</code>（守卫不再让其占住被释放列的每个较强物种加合物列各一项：电荷、较强物种的质量、其加合物形式，以及该加合物形式相对中心的偏移，以间距计；一个被释放的列可对应多项）。</li></ul>\n<h2 id=\"相关设置\">相关设置</h2>\n<ul><li><code>linking.identify_read_off</code>（默认关闭）在拟合之后、对已报告的物种起作用：一个单独报告的物种与一个共洗脱母体物种的质量差，若加上或减去一个同位素步长后与某个加合物状态相符，就把该物种认定为母体的一种形式。两个守卫作用得更早，方向也相反：它们从一开始就防止弱物种被当作某种形式。</li><li><code>shared_evidence_elution</code>（默认开启）和 <code>shared_evidence_own_columns</code>（默认关闭）是保留被较强组分占住的组分的另外两条途径；共享守卫在两者之前运行（见 <a href=\"usage.md\">usage.md</a> 中“Finding more of what is there”一节）。</li><li><code>mono_min_spacing_fwhm</code> 规定在什么条件下从已分辨的同位素读取单同位素质量；它不改变守卫起作用的范围。</li></ul>",
   "id": "isotope_offset_guards",
   "source": "docs/isotope_offset_guards.zh.md",
   "title": "同位素偏移守卫"
  },
  {
   "headings": [
    {
     "id": "判别意见",
     "level": 1,
     "title": "判别意见"
    },
    {
     "id": "identity",
     "level": 2,
     "title": "物种是什么"
    },
    {
     "id": "main-component",
     "level": 3,
     "title": "主成分"
    },
    {
     "id": "delta-named",
     "level": 3,
     "title": "已知质量差"
    },
    {
     "id": "delta-unknown",
     "level": 3,
     "title": "未知质量差"
    },
    {
     "id": "dimer-of-main",
     "level": 3,
     "title": "主成分二聚体"
    },
    {
     "id": "adduct-form-of",
     "level": 3,
     "title": "加合物形式"
    },
    {
     "id": "charge-states",
     "level": 2,
     "title": "电荷态"
    },
    {
     "id": "charges-confirmed",
     "level": 3,
     "title": "电荷态已检验"
    },
    {
     "id": "charge-unconfirmed",
     "level": 3,
     "title": "有未确认电荷态"
    },
    {
     "id": "charge-untested",
     "level": 3,
     "title": "有未检验电荷态"
    },
    {
     "id": "charge-check-not-made",
     "level": 3,
     "title": "未做电荷态检验"
    },
    {
     "id": "atypical-envelope",
     "level": 3,
     "title": "非典型包络"
    },
    {
     "id": "no-second-charge-state",
     "level": 3,
     "title": "无第二电荷态"
    },
    {
     "id": "one-state-isotope-charge",
     "level": 3,
     "title": "单电荷态（同位素定电荷）"
    },
    {
     "id": "mass-spread",
     "level": 3,
     "title": "电荷态质量偏差"
    },
    {
     "id": "adduct-forms",
     "level": 2,
     "title": "加合物形式"
    },
    {
     "id": "forms-folded",
     "level": 3,
     "title": "并入的加合物形式"
    },
    {
     "id": "forms-read-off",
     "level": 3,
     "title": "错一个同位素的加合物形式"
    },
    {
     "id": "forms-listed",
     "level": 3,
     "title": "单列的加合物形式"
    },
    {
     "id": "forms-kept-out",
     "level": 3,
     "title": "未计入合并量的形式"
    },
    {
     "id": "forms-not-merged",
     "level": 3,
     "title": "加合物形式未合并"
    },
    {
     "id": "form-read-off",
     "level": 3,
     "title": "形式错一个同位素"
    },
    {
     "id": "form-ambiguous",
     "level": 3,
     "title": "形式或杂质（不确定）"
    },
    {
     "id": "form-too-strong",
     "level": 3,
     "title": "过强，不作加合物形式"
    },
    {
     "id": "shared-adducts-out",
     "level": 3,
     "title": "共享加合物列已剔除"
    },
    {
     "id": "adduct-bound",
     "level": 3,
     "title": "加合物列超限"
    },
    {
     "id": "adduct-bound-received",
     "level": 3,
     "title": "来自超限加合物列"
    },
    {
     "id": "adduct-near-modification",
     "level": 3,
     "title": "加合物与修饰质量相近"
    },
    {
     "id": "unattributed-adduct",
     "level": 3,
     "title": "未归属的加合物信号"
    },
    {
     "id": "isobaric-species",
     "level": 2,
     "title": "与加合物形式同量的物种"
    },
    {
     "id": "isobaric-split",
     "level": 3,
     "title": "从同量加合物形式中分出"
    },
    {
     "id": "form-split",
     "level": 3,
     "title": "加合物形式已分出物种"
    },
    {
     "id": "form-explained",
     "level": 3,
     "title": "形式含其他物种离子"
    },
    {
     "id": "form-of-unlisted",
     "level": 3,
     "title": "形式列含未报告物种"
    },
    {
     "id": "isobaric-candidate",
     "level": 3,
     "title": "可能的同量物种"
    },
    {
     "id": "form-trimmed",
     "level": 3,
     "title": "形式读数部分剔除"
    },
    {
     "id": "other-species-notes",
     "level": 2,
     "title": "其他物种说明"
    },
    {
     "id": "mass-trace-only",
     "level": 3,
     "title": "仅由质量迹线发现"
    },
    {
     "id": "later-elution",
     "level": 3,
     "title": "后段再次洗脱"
    },
    {
     "id": "other-polarity",
     "level": 3,
     "title": "另一极性也可见"
    },
    {
     "id": "mono-not-read",
     "level": 3,
     "title": "未读出单同位素质量"
    },
    {
     "id": "mono-pieces",
     "level": 3,
     "title": "单同位素读数不一致"
    },
    {
     "id": "class-auto",
     "level": 3,
     "title": "自动选择化合物类别"
    },
    {
     "id": "possible-harmonic",
     "level": 3,
     "title": "可能是谐波读数"
    },
    {
     "id": "saturation",
     "level": 3,
     "title": "饱和"
    },
    {
     "id": "uv-peak-not-counted",
     "level": 3,
     "title": "UV 峰未计入纯度"
    },
    {
     "id": "region-edge",
     "level": 3,
     "title": "位于区域边缘"
    },
    {
     "id": "window-edge",
     "level": 3,
     "title": "位于分析时间窗边缘"
    },
    {
     "id": "low-abundance",
     "level": 3,
     "title": "含量很低"
    },
    {
     "id": "below-floor",
     "level": 3,
     "title": "低于杂质表下限"
    },
    {
     "id": "run-notes",
     "level": 2,
     "title": "整个运行"
    },
    {
     "id": "run-no-species",
     "level": 3,
     "title": "未发现物种"
    },
    {
     "id": "run-charge-check",
     "level": 3,
     "title": "电荷态检验汇总"
    },
    {
     "id": "run-no-second",
     "level": 3,
     "title": "无第二电荷态汇总"
    },
    {
     "id": "run-forms-listed",
     "level": 3,
     "title": "加合物形式单列"
    },
    {
     "id": "run-forms-merged",
     "level": 3,
     "title": "加合物形式已合并"
    },
    {
     "id": "run-identify-only",
     "level": 3,
     "title": "仅识别用的加合物态"
    },
    {
     "id": "run-mass-trace-only",
     "level": 3,
     "title": "仅由质量迹线发现的物种"
    },
    {
     "id": "run-saturation",
     "level": 3,
     "title": "饱和汇总"
    },
    {
     "id": "run-unattributed",
     "level": 3,
     "title": "未归属加合物信号汇总"
    },
    {
     "id": "run-lock-mass",
     "level": 3,
     "title": "锁定质量校正"
    },
    {
     "id": "run-uv-delay",
     "level": 3,
     "title": "UV 与 MS 的时间差"
    },
    {
     "id": "run-uv-scope",
     "level": 3,
     "title": "UV 纯度计入范围"
    },
    {
     "id": "run-purity",
     "level": 3,
     "title": "纯度"
    },
    {
     "id": "run-potency",
     "level": 3,
     "title": "含量"
    },
    {
     "id": "run-isobaric-split",
     "level": 3,
     "title": "同量物种拆分"
    },
    {
     "id": "run-form-trim",
     "level": 3,
     "title": "加合物列修剪"
    },
    {
     "id": "run-window",
     "level": 3,
     "title": "分析时间窗"
    },
    {
     "id": "run-uv-blank",
     "level": 3,
     "title": "UV 空白扣除"
    },
    {
     "id": "run-polarity",
     "level": 3,
     "title": "未标极性的扫描"
    },
    {
     "id": "peak-notes",
     "level": 2,
     "title": "色谱峰"
    },
    {
     "id": "peak-solvent",
     "level": 3,
     "title": "溶剂峰"
    },
    {
     "id": "peak-split",
     "level": 3,
     "title": "分割峰"
    },
    {
     "id": "peak-skim-rear",
     "level": 3,
     "title": "切线撇峰（后）"
    },
    {
     "id": "peak-skim-front",
     "level": 3,
     "title": "切线撇峰（前）"
    },
    {
     "id": "peak-sum-slice",
     "level": 3,
     "title": "峰加和切片"
    },
    {
     "id": "peak-manual",
     "level": 3,
     "title": "手动积分"
    },
    {
     "id": "peak-shoulder",
     "level": 3,
     "title": "肩峰"
    },
    {
     "id": "uv-peak-class-check",
     "level": 3,
     "title": "有离子但无该类别物种"
    },
    {
     "id": "saturation-flat-top",
     "level": 3,
     "title": "TIC 平顶"
    },
    {
     "id": "saturation-esi-drop",
     "level": 3,
     "title": "ESI 饱和"
    },
    {
     "id": "untranslated",
     "level": 2,
     "title": "未归类的软件标记"
    },
    {
     "id": "flag",
     "level": 3,
     "title": "软件标记（未翻译）"
    }
   ],
   "html": "<h1 id=\"判别意见\">判别意见</h1>\n<p>软件对每个物种、每个色谱峰和整个运行给出的说明，都按代码列在这里。每条说明有一个级别：</p>\n<table>\n<thead><tr><th>级别</th><th>含义</th></tr></thead>\n<tbody>\n<tr><td>问题</td><td>该物种或运行的某个数量很可能有偏差，使用前须查看</td></tr>\n<tr><td>需核查</td><td>一个读数需要在图中核对</td></tr>\n<tr><td>说明</td><td>软件是如何决定的；除非图与之矛盾，无须处理</td></tr>\n</tbody></table>\n<p>说明只依据处理结果中已有的内容（物种的标记、注释、电荷态检验记录、杂质表与运行的各项记录），不重新做任何化学判断。每条说明都保留英文原文（界面中悬停或第二行显示）；本页没有归类的英文说明显示为“软件标记（未翻译）”。说明不改变任何数值：是否采信、是否计入总量，由审阅决定（见<a href=\"#doc:review\" data-doc=\"review\" data-anchor=\"\">审阅与标注</a>）。</p>\n<h2 id=\"identity\">物种是什么</h2>\n<h3 id=\"main-component\">主成分</h3>\n<p>代码 <code>MAIN_COMPONENT</code> · 级别：说明</p>\n<p>该物种是本次运行的主成分（默认为最强的物种）。其他物种的“与主成分之差”都以它的主质量为基准。</p>\n<p><strong>在图中查看：</strong>核对主成分的质量是否与样品信息的理论值相符（在“样品信息”中填写后，表格中会显示比对结果）。</p>\n<p>示例：主成分：其他物种的质量差都以它为基准。</p>\n<p>英文原文示例：<code>main component</code></p>\n<h3 id=\"delta-named\">已知质量差</h3>\n<p>代码 <code>DELTA_NAMED</code> · 级别：说明</p>\n<p>该物种与主成分的质量差符合方法所设化合物类别的某种已知修饰或杂质类型（如 n-1、氧化、脱酰胺、PS -&gt; PO）。名称是按质量差推断的，不是结构鉴定；同一质量差可对应多个名称时以“或”连接。</p>\n<p><strong>在图中查看：</strong>在质谱图中看其电荷态是否完整、同位素峰（如已分开）是否与主成分一致；在提取离子色谱图中看其洗脱位置是否合理（例如 n-1 通常在主峰前洗脱）。</p>\n<p>示例：与主成分相差 -304.210 Da，与以下类型相符：n-1（缺一个 dT）。</p>\n<p>英文原文示例：<code>-304.210 Da vs main: n-1 (dT)</code></p>\n<h3 id=\"delta-unknown\">未知质量差</h3>\n<p>代码 <code>DELTA_UNKNOWN</code> · 级别：说明</p>\n<p>该物种与主成分的质量差不对应方法列出的任何修饰或杂质类型。可能是工艺杂质、降解产物、另一个分子，或者是电荷读错、加合物未被识别的读数。</p>\n<p><strong>在图中查看：</strong>先看它的电荷态检验结果和质谱图：电荷态是否已确认、各电荷态质量是否一致；再看它是否与某个强物种共洗脱且质量差接近某种加合物（未被识别的加合物形式）。</p>\n<p>示例：与主成分相差 +57.300 Da，不对应方法所列的任何修饰或杂质类型。</p>\n<p>英文原文示例：<code>+57.300 Da vs main</code></p>\n<h3 id=\"dimer-of-main\">主成分二聚体</h3>\n<p>代码 <code>DIMER_OF_MAIN</code> · 级别：说明</p>\n<p>该物种的质量约为主成分的两倍，可能是主成分的非共价二聚体（源内形成）或共价二聚体。</p>\n<p><strong>在图中查看：</strong>看其电荷态：源内二聚体的电荷态常与主成分的某些电荷态 m/z 重合（偶数倍电荷）；看其洗脱是否与主成分完全同步（同步多为源内二聚）。</p>\n<p>示例：与主成分相差 +6812.400 Da：质量约为主成分的两倍，可能是主成分的二聚体。</p>\n<p>英文原文示例：<code>dimer of main</code></p>\n<h3 id=\"adduct-form-of\">加合物形式</h3>\n<p>代码 <code>ADDUCT_FORM_OF</code> · 级别：说明</p>\n<p>该行是另一物种的加合物形式（同一分子带加合离子，如 +Na、+K、+TEA），不是独立物种。是否计入母体由“合并加合物形式”决定。</p>\n<p><strong>在图中查看：</strong>在质谱图中看它的各电荷态是否与母体同样的电荷态成对出现、洗脱曲线是否与母体同步。</p>\n<p>示例：是物种 main（6812.40 Da）的加合物形式：+Na。</p>\n<p>英文原文示例：<code>adduct form of main (6812.40 Da): +Na</code></p>\n<h2 id=\"charge-states\">电荷态</h2>\n<h3 id=\"charges-confirmed\">电荷态已检验</h3>\n<p>代码 <code>CHARGES_CONFIRMED</code> · 级别：说明</p>\n<p>电荷态检验的结果：参照态（该物种最强的电荷态）以及已被确认属于该物种的其他电荷态。“同位素峰比对”要求其他电荷态在预测位置出现同样的同位素峰、峰高相似、色谱曲线一致；同位素未分开时改用“包络比对”。“定向搜索”找到的电荷态单独注明。</p>\n<p><strong>在图中查看：</strong>在质谱图上打开峰梳，看参照态与已确认电荷态的同位素峰（或包络）是否落在梳齿上。</p>\n<p>示例：电荷态检验（同位素峰比对）：参照态 z = 4；已确认 z = 3、5。</p>\n<p>英文原文示例：<code>charge states confirmed by isotope peaks: reference z = 4, confirmed 3, 5</code></p>\n<h3 id=\"charge-unconfirmed\">有未确认电荷态</h3>\n<p>代码 <code>CHARGE_UNCONFIRMED</code> · 级别：说明、需核查、问题</p>\n<p>该物种所列的电荷态中有些未被确认属于它：同位素峰缺失、峰高分布不同、色谱曲线不一致等（逐个列出原因及其占该物种拟合量的份额）。检验只决定列表与标记，不改变含量、质量或物种。份额 ≥ 5 % 为“需核查”，≥ 25 % 为“问题”：此时该物种的含量有相当部分来自未确认的电荷态。</p>\n<p><strong>在图中查看：</strong>在质谱图中逐个查看未确认的电荷态：信号是否其实属于共洗脱的其他物种（峰梳对不上、同位素间距不同），提取离子色谱图是否与参照态同步。可在审阅中对单个电荷态给出结论。</p>\n<p>示例：有 1 个电荷态未确认为该物种自身（z = 6），共占其拟合量的 2.9 %：z = 6：强同位素峰中不到 60 % 处有信号（占拟合量 2.9 %）。这些电荷态在表中单独列出；检验只决定列表与标记，不改变含量、质量或物种。</p>\n<p>英文原文示例：<code>charge states not confirmed: z=6 (signal at fewer than 60 % of the strong isotope peaks, 2.9 % of the fit); 2.9 % of the fitted amount</code></p>\n<h3 id=\"charge-untested\">有未检验电荷态</h3>\n<p>代码 <code>CHARGE_UNTESTED</code> · 级别：说明</p>\n<p>这些电荷态没有被检验（例如超出扫描的 m/z 范围、信号太弱无法比对包络），所以既未确认也未否定。</p>\n<p><strong>在图中查看：</strong>通常无须处理；若该电荷态承担了较大份额，在质谱图中看其信号。</p>\n<p>示例：以下电荷态未检验：z = 9（超出扫描的 m/z 范围）。</p>\n<p>英文原文示例：<code>charge states not tested: z=9 (outside the scan range)</code></p>\n<h3 id=\"charge-check-not-made\">未做电荷态检验</h3>\n<p>代码 <code>CHARGE_CHECK_NOT_MADE</code> · 级别：说明</p>\n<p>没有对该物种做电荷态检验（例如质心数据、只有一个电荷态、没有可作参照的电荷态），所列电荷态按解码器的结果计。</p>\n<p><strong>在图中查看：</strong>原因是“只有一个电荷态”时，看是否还有“无第二电荷态”标记；质心数据无法做同位素比对，审阅时以质谱图为准。</p>\n<p>示例：未做电荷态检验：扫描为质心数据（无峰形，无法比对）。所列电荷态按解码器的结果计。</p>\n<p>英文原文示例：<code>not tested: centroided scans</code></p>\n<h3 id=\"atypical-envelope\">非典型包络</h3>\n<p>代码 <code>ATYPICAL_ENVELOPE</code> · 级别：需核查</p>\n<p>参照态的包络不典型：有两个或更多峰顶、有不在其同位素峰梳上的峰、峰高与该类别的理论分布不符，或包络形状与理论包络不符。常见原因：另一物种与之重叠，或电荷读错。原英文标记为 atypical_envelope。</p>\n<p><strong>在图中查看：</strong>在质谱图中放大参照态：打开峰梳，看是否有第二组峰梳（重叠物种）或梳齿间有峰；若已填写样品信息，可叠加理论同位素包络比较。</p>\n<p>示例：非典型包络：参照态的包络有 2 个峰顶。请在质谱图中查看参照态的包络，并核对电荷态是否读对、是否有其他物种重叠。</p>\n<p>英文原文示例：<code>atypical_envelope</code></p>\n<h3 id=\"no-second-charge-state\">无第二电荷态</h3>\n<p>代码 <code>NO_SECOND_CHARGE_STATE</code> · 级别：需核查</p>\n<p>除参照态外没有确认第二个电荷态。多电荷分析物（寡核苷酸、多肽、蛋白）通常以多个电荷态出现，只有一个确认电荷态的物种可能是噪声、碎片或读错的信号。软件不删除它、不改变含量，只是单独列出供审阅决定。质量低于下限（默认 2000 Da；多肽方法设为 0，即不设下限）的物种和小分子类别不作此标记。原英文标记为 no_second_charge_state。</p>\n<p><strong>在图中查看：</strong>在质谱图中看其它电荷态位置是否真的没有信号；在提取离子色谱图中看信号是否有色谱峰形。决定是否“计入总量”。</p>\n<p>示例：未确认第二个电荷态（被确认为其自身的电荷态只有 1 个）：多电荷的分析物通常不会只以一个电荷态出现，该物种是否计入结果宜由审阅决定；软件不删除物种、不改变含量。质量低于 2000 Da 的物种和小分子类别不作此标记。</p>\n<p>英文原文示例：<code>no_second_charge_state</code></p>\n<h3 id=\"one-state-isotope-charge\">单电荷态（同位素定电荷）</h3>\n<p>代码 <code>ONE_STATE_ISOTOPE_CHARGE</code> · 级别：说明</p>\n<p>该物种只在一个电荷态出现，电荷由分开的同位素峰的间距（1.00336/z）读出（方法开启了“接受只有一个电荷态的物种”）。</p>\n<p><strong>在图中查看：</strong>放大该电荷态，确认同位素峰间距与所读电荷一致。</p>\n<p>示例：只有一个电荷态：电荷由同位素峰间距读出。</p>\n<p>英文原文示例：<code>one charge state: charge read from isotope spacing</code></p>\n<h3 id=\"mass-spread\">电荷态质量偏差</h3>\n<p>代码 <code>MASS_SPREAD</code> · 级别：说明、需核查</p>\n<p>各电荷态读出的质量相差较大（≥ 20 ppm 说明，≥ 40 ppm 需核查）。可能有电荷态属于其他物种，或谱图有质量偏差。</p>\n<p><strong>在图中查看：</strong>在质谱图中比较各电荷态的峰位；看偏差是否集中在某几个电荷态（这些电荷态可能有重叠）。</p>\n<p>示例：各电荷态读出的质量相差 24.6 ppm。</p>\n<p>英文原文示例：<code>its charge states' masses spread 24.6 ppm</code></p>\n<h2 id=\"adduct-forms\">加合物形式</h2>\n<h3 id=\"forms-folded\">并入的加合物形式</h3>\n<p>代码 <code>FORMS_FOLDED</code> · 级别：说明</p>\n<p>另行报告为物种、但随后被识别为本物种加合物形式的读数，已计入本物种。</p>\n<p><strong>在图中查看：</strong>看这些形式的洗脱是否与本物种同步。</p>\n<p>示例：另行报告的加合物形式已计入该物种：+Na（6834.38 Da）。</p>\n<p>英文原文示例：<code>adduct forms reported apart counted with it: +Na (6834.38 Da)</code></p>\n<h3 id=\"forms-read-off\">错一个同位素的加合物形式</h3>\n<p>代码 <code>FORMS_READ_OFF</code> · 级别：需核查</p>\n<p>这些加合物形式的质量与加合物态相差一个同位素（弱形式的包络与邻近包络混在一起，质量读偏约 1 Da），按方法设置仍识别为本物种的加合物形式。</p>\n<p><strong>在图中查看：</strong>放大该形式，看其同位素峰位置是否确实只偏一个同位素，而不是另一个杂质。</p>\n<p>示例：以下加合物形式按错一个同位素的质量识别并计入该物种：+K（6849.50 Da，+1.00 Da）。请在质谱图中核对它们的同位素峰位置。</p>\n<p>英文原文示例：<code>adduct forms identified one isotope off their state: +K (6849.50 Da, +1.00 Da)</code></p>\n<h3 id=\"forms-listed\">单列的加合物形式</h3>\n<p>代码 <code>FORMS_LISTED</code> · 级别：说明</p>\n<p>单独列出的加合物形式，计入本物种的“全部形式”含量（基础形式含量不含它们）。</p>\n<p><strong>在图中查看：</strong>无须处理；需要时在表中切换“合并加合物形式”。</p>\n<p>示例：单独列出的加合物形式，计入其“全部形式”含量：+2Na（6856.37 Da）。</p>\n<p>英文原文示例：<code>adduct forms listed apart, counted in its all-forms amount: +2Na (6856.37 Da)</code></p>\n<h3 id=\"forms-kept-out\">未计入合并量的形式</h3>\n<p>代码 <code>FORMS_KEPT_OUT</code> · 级别：需核查</p>\n<p>这些加合物形式计入本物种的“全部形式”含量，但不计入合并含量（表中的“面积（合并）”，“含量 %（全部形式）”按它计算），原因逐个列出，共三类：</p>\n<ul><li><strong>超出自身加合物阶梯</strong>（有争议）：按本物种各单加合物形式（如 +Na、+TEA）相对基础形式的比例，假定各加合物独立结合，可推算多加合物形式（如 +2Na、+TEA+Na）应有的量；实测超过预测的 3 倍以上（括号中为实测与预测之比），或缺少推算所需的单加合物形式列，该形式的信号可能另有来源（其他物种、杂质或拟合时的信号交换）。</li><li><strong>位于更强共洗脱物种的包络上</strong>（有争议）：该形式的质量落在一个更强、峰顶相距 0.1 min 以内的共洗脱物种基础形式的同位素包络内（3 个包络标准差以内），其信号可能是那个物种的同位素峰。括号中为该物种的编号、质量和相距的包络标准差数。</li><li><strong>不确定</strong>：该形式与母体的质量差也符合该化合物类别的一种修饰（直接或错一个同位素），它也可能是杂质而不是加合物形式。</li></ul>\n<p>只有英文标记、没有处理结果的记录时（例如只读了物种本身），显示为“有争议（超出该物种单加合物形式所预测的阶梯，或位于更强共洗脱物种的包络上）”。</p>\n<p><strong>在图中查看：</strong>超出阶梯：在质谱图中打开峰梳，看该形式位置的峰是否与本物种的同位素峰形一致、是否同时洗脱；倍数很大通常表示该位置的信号属于别的物种。位于包络上：放大该位置，比较它与所列强物种的包络。不确定：看该质量是否另有一个按杂质读出的物种。</p>\n<p>示例：以下加合物形式不计入其合并含量：超出该物种自身加合物阶梯的预测（按其单加合物形式的比例、各加合物独立结合推算，该形式的量应低得多，信号可能另有来源）：+2Na（实测为按 +Na 预测量的 32.9 倍）；位于更强的共洗脱物种的基础形式包络上（可能含该物种的同位素信号）：+Na（物种 #4，25427.85 Da，相距 2.5 个包络标准差）。</p>\n<p>英文原文示例：<code>adduct forms not counted in its merged amount: +2Na (contested), +Na (contested)</code></p>\n<h3 id=\"forms-not-merged\">加合物形式未合并</h3>\n<p>代码 <code>FORMS_NOT_MERGED</code> · 级别：说明</p>\n<p>本物种有加合物形式列在其旁、未合并：表格的主百分比是基础形式的份额，全部形式的份额也一并给出。</p>\n<p><strong>在图中查看：</strong>需要按全部形式报告时，在“运行开关”或结果页切换“合并加合物形式”。</p>\n<p>示例：有 2 个加合物形式列在其旁，未合并：基础形式 3.720 %，全部形式 5.090 %。</p>\n<p>英文原文示例：<code>2 adduct forms listed beside it, not merged: base form 3.720 %, all forms 5.090 %</code></p>\n<h3 id=\"form-read-off\">形式错一个同位素</h3>\n<p>代码 <code>FORM_READ_OFF</code> · 级别：需核查</p>\n<p>该加合物形式的质量按错一个同位素读出（与加合物态相差约 ±1 Da）。</p>\n<p><strong>在图中查看：</strong>放大该形式，核对其同位素峰位置。</p>\n<p>示例：该加合物形式的质量按错一个同位素读出（+1.00 Da）：请核对其同位素峰位置。</p>\n<p>英文原文示例：<code>form read one isotope off (+1.00 Da)</code></p>\n<h3 id=\"form-ambiguous\">形式或杂质（不确定）</h3>\n<p>代码 <code>FORM_AMBIGUOUS</code> · 级别：需核查</p>\n<p>该物种既可能是某物种的加合物形式，也可能是其某种修饰杂质（两者质量相同或相差一个同位素）。软件不作决定，按物种列出。</p>\n<p><strong>在图中查看：</strong>看它的洗脱：加合物形式与母体完全同步，杂质通常稍有分离；必要时参考其他运行。</p>\n<p>示例：不确定：可能是 7392.80 Da 物种的 +NH4 加合物形式（读错一个同位素），也可能是其氧化杂质。请审阅决定。</p>\n<p>英文原文示例：<code>ambiguous: +NH4 form of 7392.80 Da read one isotope off, or its oxidation impurity</code></p>\n<h3 id=\"form-too-strong\">过强，不作加合物形式</h3>\n<p>代码 <code>FORM_TOO_STRONG</code> · 级别：说明</p>\n<p>该物种位于另一物种的某加合物位置，但强度相对其基础形式太大，不像加合物形式，因此按独立物种报告。</p>\n<p><strong>在图中查看：</strong>看其洗脱是否与“母体”分离，以及是否有自己完整的电荷态序列。</p>\n<p>示例：位于 7092.40 Da 物种的 +177.16 位置，但强度为其基础形式的 0.81 倍：作为加合物形式过强，按独立物种报告。</p>\n<p>英文原文示例：<code>at the +177.16 position of 7092.40 Da (0.81 of its base form): too strong for an adduct form</code></p>\n<h3 id=\"shared-adducts-out\">共享加合物列已剔除</h3>\n<p>代码 <code>SHARED_ADDUCTS_OUT</code> · 级别：说明</p>\n<p>本物种落在更强物种包络上的加合物列已被剔除（这些位置的信号属于更强物种）。</p>\n<p><strong>在图中查看：</strong>通常无须处理。</p>\n<p>示例：落在更强物种包络上的加合物列已从该物种中剔除。</p>\n<p>英文原文示例：<code>adduct columns on a stronger species' envelopes left out</code></p>\n<h3 id=\"adduct-bound\">加合物列超限</h3>\n<p>代码 <code>ADDUCT_BOUND</code> · 级别：说明</p>\n<p>方法设置了加合物列比例上限：本物种加合物列中超出上限的部分已按独立物种计。</p>\n<p><strong>在图中查看：</strong>看被分出的物种是否真实存在。</p>\n<p>示例：超过区域加合物比例上限的加合物列部分，按独立物种计。</p>\n<p>英文原文示例：<code>adduct columns above the region's adduct ratio counted as a species</code></p>\n<h3 id=\"adduct-bound-received\">来自超限加合物列</h3>\n<p>代码 <code>ADDUCT_BOUND_RECEIVED</code> · 级别：说明</p>\n<p>本物种来自另一物种加合物列中超出比例上限的部分。</p>\n<p><strong>在图中查看：</strong>看其洗脱和电荷态，确认它不是该加合物形式本身。</p>\n<p>示例：来自超过区域加合物比例上限的加合物列：6812.40 Da 物种的 +K 列超出上限的部分按本物种计。</p>\n<p>英文原文示例：<code>adduct columns above the region's adduct ratio counted as a species: +K of 6812.40 Da</code></p>\n<h3 id=\"adduct-near-modification\">加合物与修饰质量相近</h3>\n<p>代码 <code>ADDUCT_NEAR_MODIFICATION</code> · 级别：需核查</p>\n<p>某加合物与某种修饰的质量差很接近（在容差内），两者难以单凭质量区分。</p>\n<p><strong>在图中查看：</strong>看洗脱：加合物形式与母体同步，修饰杂质常有分离。</p>\n<p>示例：加合物 +K 与 +HexNAc 的质量差在 0.05 Da 以内：两者难以区分，请核对。</p>\n<p>英文原文示例：<code>adduct +K within 0.05 Da of +HexNAc</code></p>\n<h3 id=\"unattributed-adduct\">未归属的加合物信号</h3>\n<p>代码 <code>UNATTRIBUTED_ADDUCT</code> · 级别：说明</p>\n<p>在本物种的电荷态上有与之共洗脱的加合物信号，没有被任何物种或加合物形式解释（方法开启了“列出未归属的加合物信号”）。只是列表，不改变含量。</p>\n<p><strong>在图中查看：</strong>在质谱图中看这些位置，判断是否漏掉了加合物形式或杂质。</p>\n<p>示例：在其电荷态（z = 4、5）上有与之共洗脱的 +Na 信号，未归属于任何物种或加合物形式（为基础信号的 0.042）。仅供参考，不改变含量。</p>\n<p>英文原文示例：<code>unattributed +Na signal at z 4, 5 (0.042 of the base signal)</code></p>\n<h2 id=\"isobaric-species\">与加合物形式同量的物种</h2>\n<h3 id=\"isobaric-split\">从同量加合物形式中分出</h3>\n<p>代码 <code>ISOBARIC_SPLIT</code> · 级别：需核查</p>\n<p>本物种与另一物种的某个加合物形式质量相同（同量），软件按洗脱曲线把它从该形式中分出为独立物种：该形式占母体的份额在一侧峰翼明显上升，且离子出现在三个或更多电荷态上。</p>\n<p><strong>在图中查看：</strong>在提取离子色谱图中比较该物种与母体的洗脱曲线：二者峰顶时间不同，说明是独立物种。</p>\n<p>示例：与 6812.40 Da 物种的 +TPAO 加合物形式质量相同（同量），按洗脱曲线从该形式中分出为独立物种：z = 3.4，峰顶 12.95 min（母体 12.83 min），占该形式的 41 %，是母体份额所预测的 2.3 倍；模板质量 6933.60 Da。请在提取离子色谱图中核对其与母体的洗脱是否不同。</p>\n<p>英文原文示例：<code>isobaric with the +TPAO form of 6812.40 Da: split from it by its elution profile</code></p>\n<h3 id=\"form-split\">加合物形式已分出物种</h3>\n<p>代码 <code>FORM_SPLIT</code> · 级别：说明</p>\n<p>本物种的某个加合物形式中有一部分按洗脱曲线分出为独立物种。</p>\n<p><strong>在图中查看：</strong>看分出的物种。</p>\n<p>示例：该加合物形式中有一部分按洗脱曲线分出为独立物种：+TPAO -&gt; 6933.60 Da，12.95 min。</p>\n<p>英文原文示例：<code>adduct form split by elution profile: +TPAO -&gt; 6933.60 Da at 12.95 min</code></p>\n<h3 id=\"form-explained\">形式含其他物种离子</h3>\n<p>代码 <code>FORM_EXPLAINED</code> · 级别：说明</p>\n<p>本物种的某个加合物形式中含有按其他物种洗脱曲线变化的离子（该形式列被其他物种的离子占用）。</p>\n<p><strong>在图中查看：</strong>看该形式的提取离子色谱图是否与本物种同步。</p>\n<p>示例：其 +Na 加合物形式中含有按其他物种洗脱曲线变化的离子：6798.20 Da（12.70 min）。</p>\n<p>英文原文示例：<code>adduct form holds ions following another species' profile: +Na</code></p>\n<h3 id=\"form-of-unlisted\">形式列含未报告物种</h3>\n<p>代码 <code>FORM_OF_UNLISTED</code> · 级别：需核查</p>\n<p>本物种的某个加合物列中含有一个未报告物种的加合物形式。</p>\n<p><strong>在图中查看：</strong>在质谱图中看该位置，判断是否漏掉了一个物种。</p>\n<p>示例：其 +2K 加合物列中含有一个未报告物种的 +K 形式：6835.10 Da，12.90 min，高 1.8 倍。</p>\n<p>英文原文示例：<code>adduct form column: +2K holds the +K form of a species at 6835.10 Da, not reported</code></p>\n<h3 id=\"isobaric-candidate\">可能的同量物种</h3>\n<p>代码 <code>ISOBARIC_CANDIDATE</code> · 级别：需核查</p>\n<p>可能有一个与本物种某加合物形式同量的物种，但证据不足以拆分（份额低于下限，或离子高于形式的电荷态太少），仍计入该加合物形式。</p>\n<p><strong>在图中查看：</strong>在提取离子色谱图中看该形式的洗脱是否与本物种不同；若明显不同，可在方法中调低拆分下限后重新处理。</p>\n<p>示例：可能有一个与其 +TPAO 加合物形式同量的物种：6933.60 Da，12.95 min（候选：占运行 0.21 %，占该形式 6 %，z = 2.1），未拆分的原因：低于该形式的 10 %；低于运行的 0.5 %。仍计入该加合物形式；请在提取离子色谱图中核对。</p>\n<p>英文原文示例：<code>possible species isobaric with its +TPAO form at 6933.60 Da</code></p>\n<h3 id=\"form-trimmed\">形式读数部分剔除</h3>\n<p>代码 <code>FORM_TRIMMED</code> · 级别：说明</p>\n<p>本物种某加合物形式中不随其洗脱的读数已剔除（例如附近更强物种的同位素拖尾），剔除的部分不归属任何物种。</p>\n<p><strong>在图中查看：</strong>通常无须处理。</p>\n<p>示例：其 +Na 加合物形式中不随该物种洗脱的读数（占该形式的 35 %，12.60-12.70 min）已剔除，不归属任何物种。</p>\n<p>英文原文示例：<code>adduct form reading not following this species' elution, left out: +Na, 35 % of it</code></p>\n<h2 id=\"other-species-notes\">其他物种说明</h2>\n<h3 id=\"mass-trace-only\">仅由质量迹线发现</h3>\n<p>代码 <code>MASS_TRACE_ONLY</code> · 级别：需核查</p>\n<p>该物种只由质量迹线发现：所在区域的 TIC 上没有峰（高背景下，自身质量通道上升很多的物种也可能不在 TIC 上成峰）。是否计入总量由分析人员决定。</p>\n<p><strong>在图中查看：</strong>看它的提取离子色谱图是否有清楚的峰形，质谱图中电荷态是否完整。</p>\n<p>示例：仅由质量迹线发现：所在区域的 TIC 上没有峰。是否计入总量由分析人员决定。</p>\n<p>英文原文示例：<code>found from mass traces only, where the region trace (TIC) shows no peak: whether it counts toward the total is for the analyst to decide</code></p>\n<h3 id=\"later-elution\">后段再次洗脱</h3>\n<p>代码 <code>LATER_ELUTION</code> · 级别：说明</p>\n<p>同一分子在运行后段再次出现（谱带后的拖尾，或柱冲洗时再洗脱），这些读数写在主物种的说明中，不作为物种报告。</p>\n<p><strong>在图中查看：</strong>在色谱图中看所列时间处是否为冲洗峰；若是晚洗脱的异构体，应在方法中关闭该设置。</p>\n<p>示例：同一分子在运行后段再次出现（其谱带后的拖尾或柱冲洗时再洗脱），未单独报告：6812.60 Da（25.40 min，1.3 %）。</p>\n<p>英文原文示例：<code>the same molecule found later in the run: 6812.60 Da at 25.40 min</code></p>\n<h3 id=\"other-polarity\">另一极性也可见</h3>\n<p>代码 <code>OTHER_POLARITY</code> · 级别：说明</p>\n<p>同一物种在另一极性下也被找到（极性切换运行）。</p>\n<p><strong>在图中查看：</strong>无须处理。</p>\n<p>示例：在正离子模式下也可见。</p>\n<p>英文原文示例：<code>also seen in positive mode</code></p>\n<h3 id=\"mono-not-read\">未读出单同位素质量</h3>\n<p>代码 <code>MONO_NOT_READ</code> · 级别：说明</p>\n<p>没有读出单同位素质量，报告平均质量，并说明原因（例如同位素未分开、单同位素峰太弱、分布与该类别不符）。</p>\n<p><strong>在图中查看：</strong>需要单同位素质量时，放大谱图看同位素峰是否分开；若整个运行都读不出，检查仪器分辨率设置。</p>\n<p>示例：未读出单同位素质量，报告平均质量：其各电荷态的同位素峰未分开。</p>\n<p>英文原文示例：<code>monoisotopic mass not read, average mass reported: the isotopes are not resolved at its charge states</code></p>\n<h3 id=\"mono-pieces\">单同位素读数不一致</h3>\n<p>代码 <code>MONO_PIECES</code> · 级别：需核查</p>\n<p>本物种的各部分（各电荷态或各段）读出的单同位素峰位置不一致。</p>\n<p><strong>在图中查看：</strong>放大各电荷态，核对单同位素峰。</p>\n<p>示例：其各部分读出的单同位素峰相差 14 ppm：请核对单同位素质量。</p>\n<p>英文原文示例：<code>its pieces read the monoisotopic peak 14 ppm apart</code></p>\n<h3 id=\"class-auto\">自动选择化合物类别</h3>\n<p>代码 <code>CLASS_AUTO</code> · 级别：说明</p>\n<p>化合物类别由软件从候选类别中自动选择（方法的化合物类别为“自动”）。</p>\n<p><strong>在图中查看：</strong>核对所选类别是否与样品一致；不一致时在设置中指定类别。</p>\n<p>示例：化合物类别由软件自动选择：多肽/蛋白。</p>\n<p>英文原文示例：<code>compound class peptide chosen automatically</code></p>\n<h3 id=\"possible-harmonic\">可能是谐波读数</h3>\n<p>代码 <code>POSSIBLE_HARMONIC</code> · 级别：需核查</p>\n<p>该组分可能是谐波读数：另一物种的离子按其他电荷读出（例如把 z = 4 的信号读成 z = 8 的二倍质量）。</p>\n<p><strong>在图中查看：</strong>看其电荷态是否都与另一物种的电荷态 m/z 重合；同位素分开时看间距。</p>\n<p>示例：可能是谐波读数（另一物种的离子按其他电荷读出），请核对其电荷态与同位素间距。</p>\n<p>英文原文示例：<code>possible_harmonic</code></p>\n<h3 id=\"saturation\">饱和</h3>\n<p>代码 <code>SATURATION</code> · 级别：问题</p>\n<p>该物种位于被标记为饱和的 TIC 峰内（TIC 平顶，或相对 UV 的 MS 响应在峰顶下降）。饱和时 MS 面积偏低，该物种及同峰物种的 MS 含量不可靠。</p>\n<p><strong>在图中查看：</strong>以 UV 定量，或稀释后重新进样；在色谱图中看 TIC 峰顶是否平。</p>\n<p>示例：位于饱和的 TIC 峰 #2（12.60-13.10 min）内：TIC 在峰的 30 % 范围内呈平顶。该峰的 MS 面积偏低，宜以 UV 定量，或稀释后重新进样。</p>\n<p>英文原文示例：<code>in saturated TIC peak 2 (12.60-13.10 min): flat-topped TIC over 30 % of the peak</code></p>\n<h3 id=\"uv-peak-not-counted\">UV 峰未计入纯度</h3>\n<p>代码 <code>UV_PEAK_NOT_COUNTED</code> · 级别：说明</p>\n<p>本物种所在的 UV 峰不计入 UV 纯度的主读数（例如在样品洗脱范围之外、宽鼓包、峰范围内无离子）。</p>\n<p><strong>在图中查看：</strong>在 UV 色谱图中看该峰；若它其实属于样品，调整“UV 纯度计入范围”或分析时间窗。</p>\n<p>示例：其所在的 UV 峰 #5（21.40 min）不计入 UV 纯度的“样品峰”读数：在样品洗脱范围之外（死体积、冲洗或系统峰）。</p>\n<p>英文原文示例：<code>its UV peak #5 is not counted in the UV purity's sample reading: outside the sample's elution (void, wash or system peak)</code></p>\n<h3 id=\"region-edge\">位于区域边缘</h3>\n<p>代码 <code>REGION_EDGE</code> · 级别：说明</p>\n<p>本物种的峰顶位于其色谱区域的起点或终点：它可能跨两个区域，或区域截断了它的峰，含量可能偏低。这条说明由处理时的区域读出；results.json 不保存区域，所以单独重新打开的 results.json 不给出这条说明（网页版的结果包含它）。</p>\n<p><strong>在图中查看：</strong>在提取离子色谱图中看峰是否完整；必要时调整区域设置（边距、信噪比）。</p>\n<p>示例：峰顶位于其色谱区域（12.10-12.90 min）的终点：该物种可能跨两个区域，或区域截断了它的峰，请在色谱图中核对其积分范围。</p>\n<p>英文原文示例：<code>apex at the end of its region (12.10-12.90 min)</code></p>\n<h3 id=\"window-edge\">位于分析时间窗边缘</h3>\n<p>代码 <code>WINDOW_EDGE</code> · 级别：说明</p>\n<p>本物种的峰顶靠近分析时间窗的边界，时间窗可能截断了它的峰。</p>\n<p><strong>在图中查看：</strong>放宽分析时间窗后重新处理，比较其含量。</p>\n<p>示例：峰顶靠近分析时间窗的起点（2.00 min）：时间窗可能截断了它的峰，其含量可能偏低。</p>\n<p>英文原文示例：<code>apex at the start of the analysis window (2.00 min)</code></p>\n<h3 id=\"low-abundance\">含量很低</h3>\n<p>代码 <code>LOW_ABUNDANCE</code> · 级别：说明</p>\n<p>本物种的含量很低（低于所列物种的 0.1 %），读数的相对误差较大。</p>\n<p><strong>在图中查看：</strong>需要报告时，看其信噪比和电荷态是否足以支持该读数。</p>\n<p>示例：含量很低：占所列物种的 0.040 %，低于 0.1 %。读数的相对误差较大。</p>\n<p>英文原文示例：<code>0.040 % of the listed species, below 0.1 %</code></p>\n<h3 id=\"below-floor\">低于杂质表下限</h3>\n<p>代码 <code>BELOW_FLOOR</code> · 级别：说明</p>\n<p>本物种低于杂质表的下限，不在杂质表中列出（但仍在物种列表中）。</p>\n<p><strong>在图中查看：</strong>无须处理。</p>\n<p>示例：低于杂质表的下限（0.01 %），不在杂质表中列出。</p>\n<p>英文原文示例：<code>below the impurity table's floor (0.01 %)</code></p>\n<h2 id=\"run-notes\">整个运行</h2>\n<h3 id=\"run-no-species\">未发现物种</h3>\n<p>代码 <code>RUN_NO_SPECIES</code> · 级别：需核查</p>\n<p>本次运行没有找到物种。</p>\n<p><strong>在图中查看：</strong>核对方法：极性、质量范围、电荷范围、化合物类别；看分析时间窗是否包含样品峰；看文件中是否有 MS 扫描。</p>\n<p>示例：本次运行未发现物种：请核对方法（极性、质量范围、电荷范围）与分析时间窗。</p>\n<p>英文原文示例：<code>no species found</code></p>\n<h3 id=\"run-charge-check\">电荷态检验汇总</h3>\n<p>代码 <code>RUN_CHARGE_CHECK</code> · 级别：说明</p>\n<p>电荷态检验的汇总：检验了多少物种、确认与未确认的电荷态数、非典型包络数。</p>\n<p><strong>在图中查看：</strong>逐个查看带“有未确认电荷态”“非典型包络”的物种。</p>\n<p>示例：电荷态检验：检验了 7 个物种（其中 4 个用包络比对），已确认电荷态 47 个，未确认 14 个，未检验 8 个，非典型包络 2 个，容差 10 ppm。</p>\n<p>英文原文示例：<code>isotope-peak test: 7 species tested (4 by envelopes), 47 states confirmed, 14 not confirmed, 8 untested, 2 atypical envelopes</code></p>\n<h3 id=\"run-no-second\">无第二电荷态汇总</h3>\n<p>代码 <code>RUN_NO_SECOND</code> · 级别：需核查、说明</p>\n<p>未确认第二个电荷态的物种数及其信号份额。</p>\n<p><strong>在图中查看：</strong>在列表中筛选这些物种逐个审阅。</p>\n<p>示例：有 1 个物种未确认第二个电荷态（占信号的 0.0085 %），单独列出待审阅；质量低于 2000 Da 的不作标记。</p>\n<p>英文原文示例：<code>1 species without a second confirmed charge state (0.0085 % of the signal)</code></p>\n<h3 id=\"run-forms-listed\">加合物形式单列</h3>\n<p>代码 <code>RUN_FORMS_LISTED</code> · 级别：说明</p>\n<p>识别出的加合物形式列在其母体旁，未合并：主百分比为基础形式的份额。</p>\n<p><strong>在图中查看：</strong>需要时切换“合并加合物形式”。</p>\n<p>示例：识别出 17 个加合物形式，列在其母体物种旁，未合并入母体（17 个与其物种一起拟合）。各物种的主百分比为其基础形式的份额；全部形式的百分比也一并给出。</p>\n<p>英文原文示例：<code>17 adduct forms identified and listed beside their parents, not merged</code></p>\n<h3 id=\"run-forms-merged\">加合物形式已合并</h3>\n<p>代码 <code>RUN_FORMS_MERGED</code> · 级别：说明</p>\n<p>加合物形式已合并入母体：主百分比为全部形式的份额。</p>\n<p><strong>在图中查看：</strong>无须处理。</p>\n<p>示例：17 个加合物形式已合并入其母体物种（由运行选项设定）：主百分比为全部形式的份额。</p>\n<p>英文原文示例：<code>17 adduct forms merged into their parents</code></p>\n<h3 id=\"run-identify-only\">仅识别用的加合物态</h3>\n<p>代码 <code>RUN_IDENTIFY_ONLY</code> · 级别：说明</p>\n<p>本次运行使用了方法中“仅识别用”的加合物态来识别加合物形式。</p>\n<p><strong>在图中查看：</strong>无须处理。</p>\n<p>示例：本次运行使用了仅供识别的加合物态：+177.16、+TPAO+177.16。</p>\n<p>英文原文示例：<code>identify-only states used: +177.16, +TPAO+177.16</code></p>\n<h3 id=\"run-mass-trace-only\">仅由质量迹线发现的物种</h3>\n<p>代码 <code>RUN_MASS_TRACE_ONLY</code> · 级别：需核查</p>\n<p>有物种只由质量迹线发现（TIC 上无峰）。</p>\n<p><strong>在图中查看：</strong>逐个审阅这些物种并决定是否计入总量。</p>\n<p>示例：有 1 个物种仅由质量迹线发现（TIC 上无峰）：#12。是否计入总量由分析人员决定。</p>\n<p>英文原文示例：<code>1 species found from mass traces only</code></p>\n<h3 id=\"run-saturation\">饱和汇总</h3>\n<p>代码 <code>RUN_SATURATION</code> · 级别：问题</p>\n<p>检测到饱和：有 TIC 峰被标记，或有 MS 谱图的检测器信号削顶。</p>\n<p><strong>在图中查看：</strong>被标记峰内的物种以 UV 定量，或稀释后重新进样。</p>\n<p>示例：检测到饱和：1 个 TIC 峰被标记，0 张 MS 谱图检测器信号削顶。被标记峰的 MS 面积偏低，宜以 UV 定量，或稀释后重新进样。</p>\n<p>英文原文示例：<code>saturation: 1 TIC peaks flagged, 0 clipped MS frames</code></p>\n<h3 id=\"run-unattributed\">未归属加合物信号汇总</h3>\n<p>代码 <code>RUN_UNATTRIBUTED</code> · 级别：说明</p>\n<p>列出了未归属的加合物信号（仅供参考）。</p>\n<p><strong>在图中查看：</strong>看对应物种的说明。</p>\n<p>示例：列出了 3 条未归属的加合物信号（仅供参考）。</p>\n<p>英文原文示例：<code>3 unattributed adduct signals listed</code></p>\n<h3 id=\"run-lock-mass\">锁定质量校正</h3>\n<p>代码 <code>RUN_LOCK_MASS</code> · 级别：说明</p>\n<p>按锁定喷雾参照离子校正了 m/z（Waters 数据）。</p>\n<p><strong>在图中查看：</strong>校正量过大时核对参照 m/z 设置是否正确。</p>\n<p>示例：锁定质量 554.261：m/z 校正 -3.2 ppm，漂移 1.1 ppm，40 张锁定喷雾谱图。</p>\n<p>英文原文示例：<code>lock mass 554.2615: m/z corrected by -3.2 ppm</code></p>\n<h3 id=\"run-uv-delay\">UV 与 MS 的时间差</h3>\n<p>代码 <code>RUN_UV_DELAY</code> · 级别：说明</p>\n<p>UV 与 MS 的时间差及其来源（方法设定、由体积与流速计算、由本次运行估计）。</p>\n<p><strong>在图中查看：</strong>在审阅页比较 UV 与 TIC 的峰顶是否对齐；由运行估计时建议在方法中设定。</p>\n<p>示例：UV 与 MS 的时间差 +0.050 min，来源：方法设定（saturation.uv_delay_min）。</p>\n<p>英文原文示例：<code>UV-to-MS delay 0.05 min (method)</code></p>\n<h3 id=\"run-uv-scope\">UV 纯度计入范围</h3>\n<p>代码 <code>RUN_UV_SCOPE</code> · 级别：说明</p>\n<p>UV 面积纯度按哪个范围计（全部峰、样品峰、有物种信号的峰），以及三种读数。</p>\n<p><strong>在图中查看：</strong>在 UV 峰表中看哪些峰未计入及原因。</p>\n<p>示例：UV 面积纯度按“样品峰”计（主读数）；三种读数：全部峰 92.10 %，样品峰 94.00 %，有物种信号的峰 95.20 %。</p>\n<p>英文原文示例：<code>UV purity scope: sample</code></p>\n<h3 id=\"run-purity\">纯度</h3>\n<p>代码 <code>RUN_PURITY</code> · 级别：说明</p>\n<p>纯度：所用信号上主峰的面积百分比，以及 MS 主物种的份额。</p>\n<p><strong>在图中查看：</strong>核对主峰是否就是主成分所在的峰。</p>\n<p>示例：纯度（UV 260 nm）：主峰 92.40 %；MS 主物种 56.10 %（基础形式）。</p>\n<p>英文原文示例：<code>purity (UV 260 nm): main peak 92.40 %; MS main species 56.10 % (base form)</code></p>\n<h3 id=\"run-potency\">含量</h3>\n<p>代码 <code>RUN_POTENCY</code> · 级别：说明</p>\n<p>按校准设置计算的含量（及占标示量的百分比）。</p>\n<p><strong>在图中查看：</strong>核对校准设置和样品量。</p>\n<p>示例：含量：1.02 mg/mL（标示量的 101.5 %）。</p>\n<p>英文原文示例：<code>potency: 1.02 mg/mL</code></p>\n<h3 id=\"run-isobaric-split\">同量物种拆分</h3>\n<p>代码 <code>RUN_ISOBARIC_SPLIT</code> · 级别：说明</p>\n<p>同量物种拆分是否开启、由谁设定，以及分出的物种数和留下的候选数。</p>\n<p><strong>在图中查看：</strong>逐个查看分出的物种和候选。</p>\n<p>示例：同量物种拆分已开启（由方法设定）：分出 1 个物种，2 个候选留在加合物形式中。</p>\n<p>英文原文示例：<code>isobaric split on: 1 split, 2 candidates</code></p>\n<h3 id=\"run-form-trim\">加合物列修剪</h3>\n<p>代码 <code>RUN_FORM_TRIM</code> · 级别：说明</p>\n<p>加合物列修剪的汇总。</p>\n<p><strong>在图中查看：</strong>无须处理。</p>\n<p>示例：加合物列修剪：检查 12 个，修剪 2 个。</p>\n<p>英文原文示例：<code>2 of 12 adduct columns trimmed</code></p>\n<h3 id=\"run-window\">分析时间窗</h3>\n<p>代码 <code>RUN_WINDOW</code> · 级别：说明</p>\n<p>本次分析的时间窗：窗外的扫描与色谱不参与分析和纯度计算。</p>\n<p><strong>在图中查看：</strong>核对时间窗是否包含所有样品峰。</p>\n<p>示例：分析时间窗：从 2 min 到 30 min；窗外的扫描与色谱不参与分析和纯度计算。</p>\n<p>英文原文示例：<code>analysis window 2.0 to 30.0 min</code></p>\n<h3 id=\"run-uv-blank\">UV 空白扣除</h3>\n<p>代码 <code>RUN_UV_BLANK</code> · 级别：说明、需核查</p>\n<p>是否扣除了 UV 空白，未扣除时说明原因。</p>\n<p><strong>在图中查看：</strong>未扣除时，在 UV 色谱图中看基线漂移是否影响小峰。</p>\n<p>示例：未扣除 UV 空白：too few baseline segments。</p>\n<p>英文原文示例：<code>UV blank not subtracted: too few baseline segments</code></p>\n<h3 id=\"run-polarity\">未标极性的扫描</h3>\n<p>代码 <code>RUN_POLARITY</code> · 级别：说明</p>\n<p>文件中有未标极性的扫描，按所说明的极性读取。</p>\n<p><strong>在图中查看：</strong>核对所说明的极性与采集方法一致。</p>\n<p>示例：有 120 张扫描未标极性，按“负离子”读取。</p>\n<p>英文原文示例：<code>120 untagged scans read as negative</code></p>\n<h2 id=\"peak-notes\">色谱峰</h2>\n<h3 id=\"peak-solvent\">溶剂峰</h3>\n<p>代码 <code>PEAK_SOLVENT</code> · 级别：说明</p>\n<p>该峰被方法的积分事件标为溶剂峰，不计入纯度。</p>\n<p><strong>在图中查看：</strong>无须处理。</p>\n<p>示例：溶剂峰（方法中的积分事件）：不计入纯度。</p>\n<p>英文原文示例：<code>solvent</code></p>\n<h3 id=\"peak-split\">分割峰</h3>\n<p>代码 <code>PEAK_SPLIT</code> · 级别：说明</p>\n<p>该峰由积分事件分割。</p>\n<p><strong>在图中查看：</strong>看分割位置是否合适。</p>\n<p>示例：峰被分割（积分事件）。</p>\n<p>英文原文示例：<code>split</code></p>\n<h3 id=\"peak-skim-rear\">切线撇峰（后）</h3>\n<p>代码 <code>PEAK_SKIM_REAR</code> · 级别：说明</p>\n<p>该峰骑在前一个大峰的拖尾上，用切线撇峰积分。</p>\n<p><strong>在图中查看：</strong>看切线是否贴合大峰的拖尾。</p>\n<p>示例：切线撇峰（后肩）：该峰骑在前一大峰的拖尾上。</p>\n<p>英文原文示例：<code>tangent skim (rear)</code></p>\n<h3 id=\"peak-skim-front\">切线撇峰（前）</h3>\n<p>代码 <code>PEAK_SKIM_FRONT</code> · 级别：说明</p>\n<p>该峰骑在后一个大峰的前沿上，用切线撇峰积分。</p>\n<p><strong>在图中查看：</strong>看切线是否贴合大峰的前沿。</p>\n<p>示例：切线撇峰（前肩）：该峰骑在后一大峰的前沿上。</p>\n<p>英文原文示例：<code>tangent skim (front)</code></p>\n<h3 id=\"peak-sum-slice\">峰加和切片</h3>\n<p>代码 <code>PEAK_SUM_SLICE</code> · 级别：说明</p>\n<p>该峰按积分事件的“峰加和切片”积分。</p>\n<p><strong>在图中查看：</strong>无须处理。</p>\n<p>示例：峰加和切片（积分事件）。</p>\n<p>英文原文示例：<code>peak sum slice</code></p>\n<h3 id=\"peak-manual\">手动积分</h3>\n<p>代码 <code>PEAK_MANUAL</code> · 级别：说明</p>\n<p>该峰为手动积分。</p>\n<p><strong>在图中查看：</strong>无须处理。</p>\n<p>示例：手动积分。</p>\n<p>英文原文示例：<code>manual</code></p>\n<h3 id=\"peak-shoulder\">肩峰</h3>\n<p>代码 <code>PEAK_SHOULDER</code> · 级别：说明</p>\n<p>该峰为肩峰，用垂线从主峰切下（基线代码 S）。</p>\n<p><strong>在图中查看：</strong>看切分位置是否合适。</p>\n<p>示例：肩峰：以垂线从主峰切下。</p>\n<p>英文原文示例：<code>shoulder</code></p>\n<h3 id=\"uv-peak-class-check\">有离子但无该类别物种</h3>\n<p>代码 <code>UV_PEAK_CLASS_CHECK</code> · 级别：需核查</p>\n<p>该 UV 峰范围内有离子，但没有方法所设类别的物种；按“样品峰”读数仍计入纯度。</p>\n<p><strong>在图中查看：</strong>在自由浏览中看该时间的质谱，判断它是否属于样品。</p>\n<p>示例：该 UV 峰有离子，但没有方法所设类别的物种：已计入，请核对。</p>\n<p>英文原文示例：<code>ions but no species of the method's class: counted; check</code></p>\n<h3 id=\"saturation-flat-top\">TIC 平顶</h3>\n<p>代码 <code>SATURATION_FLAT_TOP</code> · 级别：问题</p>\n<p>TIC 在该峰的一部分范围内呈平顶：检测器饱和。</p>\n<p><strong>在图中查看：</strong>以 UV 定量，或稀释后重新进样。</p>\n<p>示例：TIC 在峰的 30 % 范围内呈平顶（检测器饱和）。</p>\n<p>英文原文示例：<code>flat-topped TIC over 30 % of the peak</code></p>\n<h3 id=\"saturation-esi-drop\">ESI 饱和</h3>\n<p>代码 <code>SATURATION_ESI_DROP</code> · 级别：问题</p>\n<p>相对 UV，MS 响应在峰顶比两翼低：电喷雾（ESI）饱和。</p>\n<p><strong>在图中查看：</strong>以 UV 定量，或稀释后重新进样。</p>\n<p>示例：相对 UV，MS 响应在峰顶比两翼低 35 %（ESI 饱和）。</p>\n<p>英文原文示例：<code>MS response 35 % lower at the apex than on the flanks relative to UV (ESI saturation)</code></p>\n<h2 id=\"untranslated\">未归类的软件标记</h2>\n<h3 id=\"flag\">软件标记（未翻译）</h3>\n<p>代码 <code>flag</code> · 级别：说明</p>\n<p>软件写了一条本页没有归类的说明，按英文原文显示，前面加“软件标记（未翻译）”。</p>\n<p><strong>在图中查看：</strong>按英文原文理解；如反复出现，可反馈以便补充翻译。</p>\n<p>示例：软件标记（未翻译）：some new note</p>\n<p>英文原文示例：<code>some new note</code></p>",
   "id": "judgements",
   "source": "web/app/docs/judgements.md",
   "title": "判别意见"
  },
  {
   "headings": [
    {
     "id": "与本机程序的关系",
     "level": 1,
     "title": "与本机程序的关系"
    },
    {
     "id": "same-code",
     "level": 2,
     "title": "同一套代码"
    },
    {
     "id": "differences",
     "level": 2,
     "title": "与本机程序的差别"
    },
    {
     "id": "run-natively",
     "level": 2,
     "title": "用本机程序处理同一运行"
    },
    {
     "id": "cli-switches",
     "level": 2,
     "title": "运行开关与命令行选项"
    },
    {
     "id": "privacy",
     "level": 2,
     "title": "离线与数据安全"
    }
   ],
   "html": "<h1 id=\"与本机程序的关系\">与本机程序的关系</h1>\n<h2 id=\"same-code\">同一套代码</h2>\n<p>网页版的处理引擎就是本机程序 lcmsdeconv 的 Python 代码，通过 Pyodide（编译为 WebAssembly 的 Python）在浏览器中运行。读取文件、反卷积、关联、积分、定量、判别意见都与本机程序同一份代码；方法文件（YAML）和设置的键也完全相同。网页版多出的部分（审阅、样品信息、报告与导出）不改变软件的处理结果。</p>\n<h2 id=\"differences\">与本机程序的差别</h2>\n<table>\n<thead><tr><th>项目</th><th>网页版</th><th>本机程序</th></tr></thead>\n<tbody>\n<tr><td>输入</td><td>mzML、mzMLb</td><td>mzML、mzMLb，以及 Thermo <code>.raw</code></td></tr>\n<tr><td>电荷判断</td><td>只用峰梳估计器（comb）</td><td>默认用内置电荷网络（未安装时用峰梳估计器），也可指定 comb</td></tr>\n<tr><td>计算</td><td>浏览器中（WebAssembly），CPU</td><td>本机 Python，CPU（训练电荷网络时可用 GPU）</td></tr>\n<tr><td>内存</td><td>单个引擎约 3 GB 上限</td><td>只受电脑内存限制</td></tr>\n<tr><td>输出</td><td>页面、审阅文件、最终结果、Excel、Word、PDF、results.json、species.csv</td><td>results.json、species.csv、HTML 报告等</td></tr>\n</tbody></table>\n<p>数值：同一文件、同一方法、同样的电荷判断（comb）时，物种、质量和含量与本机程序一致；数学库（浮点运算的实现）不同，最后几位小数可能略有差别。本机程序使用电荷网络时，结果可能与网页版（comb）不同：这是两种电荷判断方法的差别，不是网页版的错误。</p>\n<h2 id=\"run-natively\">用本机程序处理同一运行</h2>\n<p>在本机用同一方法处理（选峰梳估计器，与网页版一致）：</p>\n<pre><code>lcmsdeconv process run.mzML --method iprp_neg_oligo --out results/</code></pre>\n<p><code>--method</code> 可以是内置方法名（<code>lcmsdeconv methods</code> 列出全部）或方法 YAML 文件的路径。网页版设置表中改动过的设置，在 YAML 中改为同样的值即可（键相同，见<a href=\"#doc:settings\" data-doc=\"settings\" data-anchor=\"\">设置</a>）；要与网页版一样只用峰梳估计器，在方法中设 <code>deconvolution.model: comb</code>。“处理”页可查看所选内置方法的 YAML（“查看方法文件（YAML）”）；Excel 的“设置与版本”表列出本次处理的全部设置。</p>\n<h2 id=\"cli-switches\">运行开关与命令行选项</h2>\n<p>设置表最上方的“运行开关”对应本机程序的命令行选项：</p>\n<table>\n<thead><tr><th>网页版运行开关</th><th>本机程序</th></tr></thead>\n<tbody>\n<tr><td>合并加合物形式：合并 / 不合并</td><td><code>--merge-adduct-forms</code> / <code>--no-merge-adduct-forms</code></td></tr>\n<tr><td>同量物种拆分：关闭</td><td><code>--no-isobaric-split</code></td></tr>\n<tr><td>同量物种拆分：开启</td><td>在方法中设 <code>linking.split_isobaric_forms: true</code>（无命令行选项）</td></tr>\n<tr><td>分析时间窗</td><td><code>--rt-window START END</code></td></tr>\n<tr><td>未标极性扫描的极性</td><td><code>--assume-polarity positive</code>（或 <code>negative</code>、<code>cycle</code>）</td></tr>\n<tr><td>UV 数据（可选）</td><td><code>--uv-csv FILE</code></td></tr>\n<tr><td>名称别名（可选）</td><td><code>--alias-file FILE</code> 或 <code>--alias OLD=NEW</code></td></tr>\n</tbody></table>\n<h2 id=\"privacy\">离线与数据安全</h2>\n<p>网页版不需要安装，不连接网络：程序、Python 引擎、所需的库和说明都在解压后的文件夹中。数据文件只在浏览器内存中读取，不上传、不发送到任何地方。审阅草稿只保存在本机浏览器的存储中。导出的文件由浏览器保存到本机。</p>",
   "id": "native",
   "source": "web/app/docs/native.md",
   "title": "与本机程序的关系"
  },
  {
   "headings": [
    {
     "id": "结果与审阅",
     "level": 1,
     "title": "结果与审阅"
    },
    {
     "id": "results-page",
     "level": 2,
     "title": "结果页"
    },
    {
     "id": "basis",
     "level": 3,
     "title": "含量基准"
    },
    {
     "id": "filters",
     "level": 2,
     "title": "筛选"
    },
    {
     "id": "review-page",
     "level": 2,
     "title": "审阅页"
    },
    {
     "id": "verdicts",
     "level": 2,
     "title": "人工结论"
    },
    {
     "id": "charge-verdicts",
     "level": 2,
     "title": "电荷态结论"
    },
    {
     "id": "include-in-total",
     "level": 2,
     "title": "计入总量"
    },
    {
     "id": "comment",
     "level": 2,
     "title": "备注"
    },
    {
     "id": "notes",
     "level": 2,
     "title": "图上标注"
    },
    {
     "id": "keys",
     "level": 2,
     "title": "快捷键"
    },
    {
     "id": "drafts",
     "level": 2,
     "title": "审阅草稿"
    }
   ],
   "html": "<h1 id=\"结果与审阅\">结果与审阅</h1>\n<p>处理完成后，“结果”页列出软件的结果，“审阅”页用于逐个物种核对并给出人工结论。软件的原始结果始终不变；人工结论、备注和标注另存于审阅文件中，导出时与原始结果并列。</p>\n<h2 id=\"results-page\">结果页</h2>\n<p>“结果”页从上到下：</p>\n<ul><li><strong>运行信息与运行判别意见</strong>：方法、极性、处理用时，运行层面的判别意见和警告（软件警告给出中文说明，并保留英文原文）。见<a href=\"#doc:judgements#run-notes\" data-doc=\"judgements\" data-anchor=\"run-notes\">判别意见：运行</a>。</li><li><strong>物种表</strong>：每个物种一行。列包括编号、物种名（注释）、质量（主质量类型；另有单同位素与平均质量）、Δ主峰、保留时间、面积、含量 %、电荷态、加合物、判别意见、审阅结论、计入总量、备注。单击列标题排序，再点一次反向。鼠标停在列标题上可看到英文原名。</li><li><strong>加合物形式行</strong>：识别出的加合物形式列在其物种下方（编号带括号），可在筛选中隐藏。</li><li><strong>峰表</strong>：UV 和 TIC 色谱的积分峰表（保留时间、起止、面积、峰高、半高宽、面积 %、拖尾因子；UV 峰表还有计入纯度与否及原因）。</li></ul>\n<p>物种表中，单击一行（或在行上按 Enter）在“审阅”页打开该物种；↑ / ↓、Home / End 在行间移动。</p>\n<h3 id=\"basis\">含量基准</h3>\n<p>“含量基准”切换物种表的主百分比：</p>\n<ul><li><strong>基本形式</strong>（默认）：各物种基础形式（不含加合物）的面积占比；</li><li><strong>全部形式（合并）</strong>：把识别出的加合物形式并入其物种后的占比（防护规则排除的形式除外）。</li></ul>\n<p>切换只改变显示，不重新处理。两种百分比都会导出。处理前也可用设置“合并加合物形式”决定默认的主百分比（见<a href=\"#doc:settings#merge-adduct-forms\" data-doc=\"settings\" data-anchor=\"merge-adduct-forms\">设置：合并加合物形式</a>）。</p>\n<h2 id=\"filters\">筛选</h2>\n<p>筛选条同时作用于物种表和“审阅”页左侧的物种列表：</p>\n<table>\n<thead><tr><th>筛选</th><th>作用</th></tr></thead>\n<tbody>\n<tr><td>判别意见级别</td><td>全部 / 需关注及问题 / 仅问题</td></tr>\n<tr><td>审阅结论</td><td>全部 / 未审阅 / 确认 / 否决 / 存疑</td></tr>\n<tr><td>隐藏已否决</td><td>不显示已否决的物种</td></tr>\n<tr><td>隐藏加合物形式行</td><td>不显示列在物种下方的加合物形式子行</td></tr>\n<tr><td>只看与样品相符</td><td>只显示与“样品信息”理论值相符的物种（需先填写样品信息）</td></tr>\n<tr><td>搜索</td><td>按名称、质量、编号或备注查找</td></tr>\n<tr><td>含量 ≥</td><td>最低含量 %</td></tr>\n<tr><td>质量、RT 起止</td><td>质量范围与保留时间范围</td></tr>\n<tr><td>极性</td><td>正离子或负离子（两种极性都处理时）</td></tr>\n</tbody></table>\n<p>“重置筛选”恢复全部显示。标题旁的计数显示共有多少物种、显示了多少、已审多少、需关注多少。</p>\n<h2 id=\"review-page\">审阅页</h2>\n<p>“审阅”页分三栏：</p>\n<ul><li><strong>左栏</strong>：物种列表（跟随“结果”页的筛选与排序；可勾选“只看未审”）。</li><li><strong>中栏</strong>：该物种的图：UV、TIC（标出物种的保留时间范围）、各电荷态的提取离子色谱（EIC）与反卷积 EIC、物种保留时间范围内的平均质谱（标出各电荷态的 m/z 窗口和同位素峰位置；填写样品信息时叠加理论同位素包络）。</li><li><strong>右栏</strong>：人工结论、电荷态结论、计入总量、软件判别意见、备注、标注列表。</li></ul>\n<p>图例中的电荷态：实线为已列出的电荷态，虚线为未确认的电荷态，灰色为只参与拟合、未列出的电荷态。点上方的电荷态按钮（如 <code>z=7</code>）把质谱缩放到该电荷态的窗口并加粗其 EIC；“全谱”恢复。按钮的提示中给出该电荷态的同位素峰检验结果（参照态、已确认、未确认、未检验）及原因原文。</p>\n<p>“对齐”按 UV→MS 的时间差把 UV 色谱移到 MS 时间轴上；“原始”显示 UV 检测器的原始时间。反卷积 EIC 可按原值显示，或缩放到最强电荷态 EIC 的高度以便比较峰形。</p>\n<p>每张图都可以缩放（拖动）、复原（双击）、保存为图片或导出数据（见<a href=\"#doc:viewer#save-plots\" data-doc=\"viewer\" data-anchor=\"save-plots\">保存图片</a>）。</p>\n<h2 id=\"verdicts\">人工结论</h2>\n<p>每个物种可给出一个结论：</p>\n<table>\n<thead><tr><th>结论</th><th>快捷键</th><th>含义</th></tr></thead>\n<tbody>\n<tr><td>确认</td><td>1</td><td>物种成立，质量与含量可用</td></tr>\n<tr><td>否决</td><td>2</td><td>物种不成立（例如是另一物种的加合物、拖尾或噪声）</td></tr>\n<tr><td>存疑</td><td>3</td><td>需要进一步核对</td></tr>\n<tr><td>清除</td><td>0</td><td>回到“未审”</td></tr>\n</tbody></table>\n<p>默认给出结论后自动跳到下一个未审的物种（可在面板中关闭）。结论只记录在审阅文件中，不改变软件的原始结果。</p>\n<h2 id=\"charge-verdicts\">电荷态结论</h2>\n<p>右栏的“电荷态结论”可对每个电荷态单独给出确认、否决或存疑（再点一次取消）。例如软件把某电荷态列为未确认、而您从质谱中判断它确实属于该物种时，可单独确认它。电荷态结论只记录在审阅文件和导出的“电荷态”表中，不改变含量。</p>\n<h2 id=\"include-in-total\">计入总量</h2>\n<p>“计入总量”决定该物种是否参与“最终 %（按审阅结果重算）”的分母：</p>\n<ul><li>默认：否决的物种不计入，其余（确认、存疑、未审）计入；</li><li>可明确设为“计入”或“不计入”，明确设定优先于默认；</li><li>快捷键 T 在计入与不计入之间切换。</li></ul>\n<p>软件给出的原始百分比不变，也一并导出。计算规则见<a href=\"#doc:export#final-results\" data-doc=\"export\" data-anchor=\"final-results\">最终结果</a>。</p>\n<h2 id=\"comment\">备注</h2>\n<p>右栏的备注框写下对该物种的说明。按 Enter 进入备注框，Esc 退出（回到物种列表继续用快捷键）。备注随审阅文件保存并导出到报告。</p>\n<h2 id=\"notes\">图上标注</h2>\n<p>在任何一张图上可以加标注：按 N（或点“添加标注”），再单击图上的位置放置标注，或拖动标注一个范围；输入文字后按 Enter 保存，Esc 取消。标注记录图的种类（TIC、BPC、UV、EIC、质谱、反卷积）、坐标和文字，列在右栏，可单击跳转或删除。标注随审阅文件保存，导出到 Excel 的“标注”表和报告的“人工标注”一节。</p>\n<h2 id=\"keys\">快捷键</h2>\n<p>在“审阅”页（光标不在输入框中时）：</p>\n<table>\n<thead><tr><th>按键</th><th>作用</th></tr></thead>\n<tbody>\n<tr><td>J 或 ↓</td><td>下一个物种</td></tr>\n<tr><td>K 或 ↑</td><td>上一个物种</td></tr>\n<tr><td>1</td><td>确认</td></tr>\n<tr><td>2</td><td>否决</td></tr>\n<tr><td>3</td><td>存疑</td></tr>\n<tr><td>0</td><td>清除结论</td></tr>\n<tr><td>N</td><td>在图上添加标注</td></tr>\n<tr><td>T</td><td>切换计入总量</td></tr>\n<tr><td>Enter</td><td>进入备注框</td></tr>\n<tr><td>Esc</td><td>离开备注框</td></tr>\n<tr><td>Ctrl+S</td><td>保存审阅文件</td></tr>\n</tbody></table>\n<p>任何页面：Alt+1 到 Alt+6 切换标签页；“处理”页 Ctrl+Enter 开始处理。</p>\n<h2 id=\"drafts\">审阅草稿</h2>\n<p>审阅内容随时自动保存为本机浏览器中的草稿（按数据文件的指纹区分）。再次打开同一个数据文件并处理后，草稿自动恢复。草稿只在这台电脑的这个浏览器中；换电脑、清除浏览器数据或使用隐私窗口时草稿不可用，因此请用 Ctrl+S 保存审阅文件（见<a href=\"#doc:export#review-file\" data-doc=\"export\" data-anchor=\"review-file\">审阅文件</a>）。浏览器存储不可用时页面会提示。</p>",
   "id": "review",
   "source": "web/app/docs/review.md",
   "title": "结果与审阅"
  },
  {
   "headings": [
    {
     "id": "样品信息",
     "level": 1,
     "title": "样品信息"
    },
    {
     "id": "kinds",
     "level": 2,
     "title": "类型"
    },
    {
     "id": "formula",
     "level": 2,
     "title": "分子式"
    },
    {
     "id": "oligo",
     "level": 2,
     "title": "核酸"
    },
    {
     "id": "peptide",
     "level": 2,
     "title": "肽段"
    },
    {
     "id": "mass",
     "level": 2,
     "title": "期望质量"
    },
    {
     "id": "theory",
     "level": 2,
     "title": "理论值"
    },
    {
     "id": "compare",
     "level": 2,
     "title": "与结果比对"
    },
    {
     "id": "envelope",
     "level": 2,
     "title": "理论同位素包络"
    },
    {
     "id": "related-forms",
     "level": 2,
     "title": "相关形式"
    }
   ],
   "html": "<h1 id=\"样品信息\">样品信息</h1>\n<p>“处理”页的“样品信息”中可以填写期望的分子：分子式、核酸序列或碱基组成、肽段序列或氨基酸组成，或只填一个期望质量。软件据此计算理论质量与同位素分布，并在结果中标出与之相符的物种。</p>\n<p>样品信息只作参照：它<strong>不改变处理</strong>，物种、质量和含量与不填时完全相同。所有理论值都标为“计算值，仅供比对”。样品信息随审阅文件保存。</p>\n<h2 id=\"kinds\">类型</h2>\n<table>\n<thead><tr><th>类型</th><th>填写</th><th>例子</th></tr></thead>\n<tbody>\n<tr><td>分子式</td><td>中性分子的元素组成</td><td><code>C10H13N5O4</code></td></tr>\n<tr><td>核酸：序列</td><td>5′→3′ 序列，DNA 或 RNA 骨架</td><td><code>A*C*G*TTGCA*T*C</code></td></tr>\n<tr><td>核酸：碱基组成</td><td>各碱基个数与硫代磷酸酯连接数</td><td>A 5、C 4、G 6、T 5，PS 19</td></tr>\n<tr><td>肽段：序列</td><td>N→C 单字母或三字母序列</td><td><code>GIVEQCCTSICSLYQLENYCN</code></td></tr>\n<tr><td>肽段：氨基酸组成</td><td>各氨基酸个数</td><td></td></tr>\n<tr><td>期望质量</td><td>一个质量（Da）及其类型</td><td><code>7012.35</code>，平均质量</td></tr>\n</tbody></table>\n<h2 id=\"formula\">分子式</h2>\n<p>元素符号区分大小写（<code>Co</code> 是钴，<code>CO</code> 是碳和氧）。可用括号，例如 <code>C2H5(CH2)3OH</code>。不认识的元素符号会被指出。分子式是中性分子的组成，不含加合物和电荷。</p>\n<h2 id=\"oligo\">核酸</h2>\n<p><strong>序列</strong>：按 5′→3′ 填写，字母不区分大小写；空格、<code>-</code>、<code>_</code> 忽略。两个碱基之间的 <code>*</code> 表示硫代磷酸酯（PS）连接，其余为磷酸二酯（PO）连接。也接受 <code>5'-ACGT-3'</code>、<code>d(ACGT)</code>、<code>dA*dC</code> 等写法（<code>d</code> 表示脱氧核苷酸）。</p>\n<p><strong>碱基组成</strong>：填写各碱基个数和 PS 连接数（PS 的位置未知）。</p>\n<p><strong>骨架</strong>：DNA（A、C、G、T）或 RNA（A、C、G、U）。</p>\n<p><strong>末端</strong>：5′ 端与 3′ 端各为羟基（OH）或磷酸（phosphate）。</p>\n<p>组成规则：线性寡核苷酸（5′-OH、3′-OH）= 各核苷酸残基之和 − HPO3 + H2O；每个末端磷酸加一个 HPO3；每个 PS 连接把一个非桥连 O 换为 S。</p>\n<h2 id=\"peptide\">肽段</h2>\n<p><strong>序列</strong>：按 N→C 填写单字母代码（不区分大小写）或三字母代码（如 <code>H-Asp-Arg-Val-OH</code>）；空格、数字、<code>-</code>、<code>_</code>、<code>.</code> 和 FASTA 标题行忽略。<code>U</code> 为硒代半胱氨酸；吡咯赖氨酸只接受三字母 <code>Pyl</code>。</p>\n<p><strong>末端</strong>：N 端为游离氨基（H）或乙酰化（acetyl）；C 端为游离羧基（OH）或酰胺（amide）。序列写成 <code>Ac-…-NH2</code> 时末端按写法读取。</p>\n<p><strong>二硫键</strong>：每个二硫键减去 H2。</p>\n<h2 id=\"mass\">期望质量</h2>\n<p>只知道质量时填写期望质量（Da），并说明是平均质量还是单同位素质量。这种类型没有同位素分布，也没有相关形式。</p>\n<h2 id=\"theory\">理论值</h2>\n<p>填写后即计算（正在处理数据时，等处理结束后计算；输入有误时说明原因）：</p>\n<ul><li>元素组成、单同位素质量、平均质量、最高同位素峰的质量；</li><li>理论同位素分布（只列丰度高于最高峰 0.1 % 的峰）；</li><li>相关形式（见下）。</li></ul>\n<h2 id=\"compare\">与结果比对</h2>\n<p>处理完成后，软件把样品信息与每个物种比较：</p>\n<ul><li>同类质量相比：物种和样品信息都有单同位素质量时比单同位素质量；比不了或不相符时比平均质量。物种的单同位素读数差一个同位素时，仍可按平均质量相符。</li><li>默认容差：单同位素质量 20 ppm；平均质量 0.5 Da 与 50 ppm 中较大者。“比对容差”可改为一个 Da 或 ppm 值（两种质量都用它）。</li><li>结果页的物种表中，与样品相符的物种有标记；筛选中可“只看与样品相符”。相符最好的一个标为“最佳相符”。</li></ul>\n<h2 id=\"envelope\">理论同位素包络</h2>\n<p>填写了样品信息后，“审阅”页的质谱图上叠加理论同位素包络：放在该物种每个已列出的电荷态处，高度按该电荷态的观测峰顶缩放，标为“计算值，仅供比对”。</p>\n<ul><li>物种质量与理论质量相差不到 3 Da 时，包络按理论质量放置，可同时比较位置与形状；</li><li>相差更多时（例如杂质），包络平移到该物种的质量，只比较形状，图例注明平移了多少 Da；</li><li>样品信息只有期望质量时没有同位素分布，只在各电荷态处标出预期 m/z。</li></ul>\n<p>包络只供目视比较，软件的判别不使用它。</p>\n<h2 id=\"related-forms\">相关形式</h2>\n<p>软件列出少数化学上确定的相关产物，标为“计算值，仅供比对”：</p>\n<table>\n<thead><tr><th>样品类型</th><th>相关形式</th></tr></thead>\n<tbody>\n<tr><td>含 PS 连接的核酸</td><td>PS→PO 一处、两处（脱硫，S 换为 O）</td></tr>\n<tr><td>按序列给出的核酸</td><td>5′ 端或 3′ 端少一个核苷酸（n-1；末端基团不变，按序列计入所缺连接的 PS）</td></tr>\n<tr><td>含 Met 的肽段</td><td>氧化 +O</td></tr>\n<tr><td>含 Asn 或 Gln 的肽段</td><td>脱酰胺 +0.984 Da</td></tr>\n</tbody></table>\n<p>分子式和期望质量没有相关形式。序列中没有用 <code>*</code> 标出 PS 位置时（只给了 PS 个数），无法确定 n-1 产物含几个 PS，这两项不列出。</p>\n<p>相关形式的比对与样品本身相同；相符的物种在结果中注明是哪一种相关形式。这只是质量相符，不是鉴定。</p>",
   "id": "sample",
   "source": "web/app/docs/sample.md",
   "title": "样品信息"
  },
  {
   "headings": [
    {
     "id": "设置",
     "level": 1,
     "title": "设置"
    },
    {
     "id": "run-switches",
     "level": 2,
     "title": "运行开关"
    },
    {
     "id": "method",
     "level": 2,
     "title": "方法"
    },
    {
     "id": "acquisition",
     "level": 2,
     "title": "采集"
    },
    {
     "id": "lock-mass",
     "level": 3,
     "title": "锁定质量（Waters）"
    },
    {
     "id": "assume-polarity",
     "level": 3,
     "title": "未标极性的扫描"
    },
    {
     "id": "uv-delay",
     "level": 3,
     "title": "UV 与 MS 的时间差"
    },
    {
     "id": "uv-blank",
     "level": 3,
     "title": "UV 空白"
    },
    {
     "id": "instrument",
     "level": 2,
     "title": "仪器"
    },
    {
     "id": "deconvolution",
     "level": 2,
     "title": "反卷积"
    },
    {
     "id": "mass-type",
     "level": 3,
     "title": "主质量类型：平均质量与单同位素质量"
    },
    {
     "id": "charge-check",
     "level": 2,
     "title": "电荷态检验"
    },
    {
     "id": "adducts",
     "level": 2,
     "title": "加合物"
    },
    {
     "id": "regions",
     "level": 2,
     "title": "区域"
    },
    {
     "id": "rt-window",
     "level": 3,
     "title": "分析时间窗"
    },
    {
     "id": "linking",
     "level": 2,
     "title": "关联"
    },
    {
     "id": "isobaric",
     "level": 2,
     "title": "同量物种"
    },
    {
     "id": "integration",
     "level": 2,
     "title": "积分"
    },
    {
     "id": "slope-sensitivity",
     "level": 3,
     "title": "斜率阈值"
    },
    {
     "id": "timed-events",
     "level": 3,
     "title": "定时积分事件"
    },
    {
     "id": "quant",
     "level": 2,
     "title": "定量"
    },
    {
     "id": "merge-adduct-forms",
     "level": 3,
     "title": "合并加合物形式"
    },
    {
     "id": "uv-purity-scope",
     "level": 3,
     "title": "UV 纯度计入范围"
    },
    {
     "id": "calibration",
     "level": 2,
     "title": "校准"
    },
    {
     "id": "saturation",
     "level": 2,
     "title": "饱和"
    },
    {
     "id": "report",
     "level": 2,
     "title": "报告"
    }
   ],
   "html": "<h1 id=\"设置\">设置</h1>\n<p>“处理”页的设置表列出所选方法的全部设置。表中显示的是方法文件中的值；改动的设置会突出显示，可逐项“恢复”或“全部恢复为方法值”。改动只用于这一次处理，不改变内置方法；所用的设置随结果一起保存（结果中的“设置与版本”）。高级设置默认隐藏，打开“显示高级设置”才显示：它们很少需要改动，内置方法已按实测选好。</p>\n<p>每项设置旁的“说明”链接到本页对应的段落。下表中的“默认”是方法文件不写这一项时所用的值；内置方法常常设了别的值，设置表中显示的才是本次处理实际使用的值。设置的键（如 <code>deconvolution.mass_type</code>）与本机程序的方法文件（YAML）完全相同，见<a href=\"#doc:native\" data-doc=\"native\" data-anchor=\"\">与本机程序的关系</a>。</p>\n<p>填写规则：开关项选“开 / 关”；数值项填数字（小数点用英文句点）；“空”表示不设（由软件自动决定或不使用）；范围类设置填两个数，例如质量范围 [1000, 60000]；JSON 类设置（定时积分事件、校准级别）按示例格式填写。填写不合规时，处理前会用中文说明哪一项、为什么不被接受（同时给出英文原文）。</p>\n<h2 id=\"run-switches\">运行开关</h2>\n<p>运行开关不是方法文件中的设置，只对这一次处理起作用，相当于本机程序命令行的同名选项。选“按方法”时用方法文件中的值。</p>\n<table>\n<thead><tr><th>设置</th><th>键</th><th>默认</th><th>说明</th></tr></thead>\n<tbody>\n<tr><td>合并加合物形式（本次运行）</td><td><code>cli.merge_adduct_forms</code></td><td>空</td><td>按方法：用 quant.merge_adduct_forms；合并 / 不合并：本次运行改用所选（命令行 --merge-adduct-forms / --no-merge-adduct-forms）。处理后也可在结果中切换，无需重新处理。 可选：按方法（空）；合并（开）；不合并（关）。</td></tr>\n<tr><td>同量物种拆分（本次运行）</td><td><code>cli.split_isobaric_forms</code></td><td>空</td><td>按方法：用 linking.split_isobaric_forms；关闭：本次运行不拆分（命令行 --no-isobaric-split）；开启：本次运行拆分。 可选：按方法（空）；开启（开）；关闭（关）。</td></tr>\n<tr><td>分析时间窗（本次运行）（min）</td><td><code>cli.rt_window</code></td><td>空</td><td>[起点, 终点]（分钟，任一端可空）；空：用方法的 regions.rt_window（命令行 --rt-window START END）。</td></tr>\n<tr><td>未标极性扫描的极性（本次运行）</td><td><code>cli.assume_polarity</code></td><td>空</td><td>按方法：用 acquisition.assume_polarity；否则本次运行按所选读取未标极性的扫描（命令行 --assume-polarity）。 可选：按方法（空）；正离子（<code>positive</code>）；负离子（<code>negative</code>）；按极性切换周期（<code>cycle</code>）。</td></tr>\n</tbody></table>\n<h2 id=\"method\">方法</h2>\n<p>方法的名称与说明，写入结果和报告，不影响处理。</p>\n<table>\n<thead><tr><th>设置</th><th>键</th><th>默认</th><th>说明</th></tr></thead>\n<tbody>\n<tr><td>方法名称</td><td><code>name</code></td><td><code>default</code></td><td>方法的名称，写入结果文件与报告。</td></tr>\n<tr><td>方法说明</td><td><code>description</code></td><td>空文本</td><td>一句话说明方法的用途（色谱、离子化方式、分析物）。</td></tr>\n</tbody></table>\n<h2 id=\"acquisition\">采集</h2>\n<p>数据是怎样采集的：处理哪种极性、用哪个 UV 通道、Waters 锁定质量、UV 与 MS 之间的时间差、UV 空白。</p>\n<h3 id=\"lock-mass\">锁定质量（Waters）</h3>\n<p>Waters 数据常带锁定喷雾（lockspray）功能。填写参照离子的 m/z（例如亮氨酸脑啡肽 [M-H]- 554.2615）后，软件在锁定喷雾扫描中读取它，按“观测值 / 参照值”的比值校正所有 MS 扫描的 m/z（插值到 MS 扫描按 TIC 加权的平均保留时间，所有扫描共用一个比值）。运行中没有锁定喷雾扫描或读不到参照离子时不校正，并给出警告。</p>\n<h3 id=\"assume-polarity\">未标极性的扫描</h3>\n<p>有些转换器不在 mzML 中写扫描极性。含这类扫描的运行需要说明极性才会处理：正离子、负离子，或“按极性切换周期”（按扫描在周期中的位置指定）。说明与文件中已标的极性矛盾时拒绝处理（错误代码 E_POLARITY，见<a href=\"#doc:troubleshooting\" data-doc=\"troubleshooting\" data-anchor=\"\">错误代码</a>）。可在方法中设定（acquisition.assume_polarity），也可在打开文件时或“运行开关”中为本次运行指定。</p>\n<h3 id=\"uv-delay\">UV 与 MS 的时间差</h3>\n<p>UV 检测器与离子源串联时，同一物质到达两者的时间不同。软件用这个时间差把物种对应到 UV 峰（UV 纯度的计入范围、饱和判断）。优先级：saturation.uv_delay_min（直接给出分钟数）；否则由 acquisition.uv_ms_delay_ul（管路体积）与流速计算：时间差 (min) = -体积 (µL) / (1000 × 流速 (mL/min))，流速优先取文件中的流速曲线，其次 acquisition.flow_rate_ml_min；都没有时由本次运行估计，并给出警告。</p>\n<h3 id=\"uv-blank\">UV 空白</h3>\n<p>给出同一 LC 方法的空白运行后，软件在样品的基线段上比较空白与样品（允许时间平移和偏移）；两者在噪声内一致时先扣除空白再积分 UV，否则照常积分，并在结果中说明未扣除的原因。</p>\n<table>\n<thead><tr><th>设置</th><th>键</th><th>默认</th><th>说明</th></tr></thead>\n<tbody>\n<tr><td>处理的极性</td><td><code>acquisition.polarity</code></td><td><code>auto</code></td><td>处理哪些扫描：自动与“两种”处理运行中有的每种极性。 可选：自动（<code>auto</code>）；正离子（<code>positive</code>）；负离子（<code>negative</code>）；两种极性（<code>both</code>）。</td></tr>\n<tr><td>UV 通道</td><td><code>acquisition.uv_channel</code></td><td>空</td><td>用于纯度与区域的 UV 色谱名称（如文件中所写）。空：第一个 UV 通道。</td></tr>\n<tr><td>锁定质量 m/z</td><td><code>acquisition.lock_mass_mz</code></td><td>空</td><td>锁定喷雾参照离子的 m/z（Waters 数据，例如亮氨酸脑啡肽 [M-H]- 554.2615）。设定后，所有 MS 扫描的 m/z 按同一个比值（观测值 / 参照值）校正；空：不校正。</td></tr>\n<tr><td>未标极性扫描的极性</td><td><code>acquisition.assume_polarity</code></td><td>空</td><td>有些转换器不写扫描极性。空：未说明，含这类扫描的运行不处理；正 / 负：给这些扫描指定极性；周期：按极性切换周期中的位置指定。与文件中已标的极性矛盾时拒绝。 可选：未说明（空）；正离子（<code>positive</code>）；负离子（<code>negative</code>）；按极性切换周期（<code>cycle</code>）。</td></tr>\n<tr><td>UV 到离子源的体积（µL）</td><td><code>acquisition.uv_ms_delay_ul</code></td><td>空</td><td>UV 检测池到离子源之间的管路体积（MS 在 UV 下游时为正）。与流速一起给出 UV 与 MS 的时间差：时间差 (min) = -体积 (µL) / (1000 × 流速 (mL/min))。空：由每次运行估计，并给出警告。</td></tr>\n<tr><td>流速（mL/min）</td><td><code>acquisition.flow_rate_ml_min</code></td><td>空</td><td>LC 流速；文件中没有流速曲线时使用（文件中有则优先用文件的）。</td></tr>\n<tr><td>UV 空白文件（高级）</td><td><code>acquisition.uv_blank</code></td><td>空</td><td>同一 LC 方法、不进样的空白运行（mzML、mzMLb，或两列 CSV/TXT 的 UV 曲线）。在样品基线段上与样品曲线一致（允许时间平移和偏移）时，先扣除空白再积分 UV；否则照常积分并在结果中说明原因。网页版中只能使用已载入浏览器的文件。</td></tr>\n</tbody></table>\n<h2 id=\"instrument\">仪器</h2>\n<p>仪器模型：分析器类型与分辨率。分辨率决定同位素峰是否算“分开”，从而影响电荷读数、单同位素质量和电荷态检验。请按仪器实际的分辨率设置；设得偏高时，软件会警告“同位素峰宽是仪器模型的 N 倍”，并不报告单同位素质量。</p>\n<table>\n<thead><tr><th>设置</th><th>键</th><th>默认</th><th>说明</th></tr></thead>\n<tbody>\n<tr><td>质量分析器类型</td><td><code>instrument.kind</code></td><td><code>tof</code></td><td>决定分辨率随 m/z 变化的方式（ToF 不变，Orbitrap 按 m/z 的 -0.5 次方，FT-ICR 按 -1 次方），以及“由同位素间距读电荷”自动时是否开启（Orbitrap、FT-ICR 开，ToF 关）。在设置表中改变分析器类型、而未同时改“分辨率随 m/z 变化的指数”和“分辨率的参考 m/z”时，指数按新类型取值；参考 m/z 若是原类型的常用值（ToF 1000、Orbitrap 200、FT-ICR 400），也换成新类型的常用值。分辨率不随之改变，请按新仪器填写。 可选：飞行时间（ToF、Q-TOF）（<code>tof</code>）；Orbitrap（<code>orbitrap</code>）；FT-ICR（<code>fticr</code>）。</td></tr>\n<tr><td>分辨率（半峰宽）</td><td><code>instrument.resolution</code></td><td><code>30000.0</code></td><td>仪器在参考 m/z 处的分辨率（FWHM 定义）。它决定同位素峰是否算分开、能否读单同位素质量、谐波检验和电荷态检验的窗口。设得比实际高时，软件会警告“同位素峰宽是仪器模型的 N 倍”并不报告单同位素质量。</td></tr>\n<tr><td>分辨率的参考 m/z</td><td><code>instrument.mz_ref</code></td><td><code>1000.0</code></td><td>上面的分辨率所对应的 m/z。方法文件不写此项（或写 1000）时，Orbitrap 按 200，FT-ICR 按 400。只改分析器类型时，原类型的常用值会换成新类型的常用值，其他值保留。</td></tr>\n<tr><td>分辨率随 m/z 变化的指数（高级）</td><td><code>instrument.mz_exponent</code></td><td>空</td><td>R(m/z) = 分辨率 × (m/z / 参考 m/z)^指数。空：按分析器类型（ToF 0，Orbitrap -0.5，FT-ICR -1）。内置方法都写明了指数，表中显示的是方法的值；只改分析器类型时，指数随之按新类型取值，如需别的值请同时填写此项。</td></tr>\n<tr><td>峰形（高级）</td><td><code>instrument.shape</code></td><td><code>gaussian</code></td><td>仪器模型的峰形。 可选：高斯（<code>gaussian</code>）；洛伦兹（<code>lorentzian</code>）；高斯与洛伦兹混合（<code>mixed</code>）。</td></tr>\n<tr><td>洛伦兹成分比例（高级）</td><td><code>instrument.eta</code></td><td><code>0.0</code></td><td>峰形为“混合”时洛伦兹成分所占比例（0-1）。</td></tr>\n<tr><td>检测器饱和电平（模型）（高级）</td><td><code>instrument.saturation_level</code></td><td>空</td><td>仪器模型的检测器饱和电平，用于生成合成数据；处理时检测器饱和由“饱和”组的设置判断。空：不设。</td></tr>\n<tr><td>饱和方式（模型）（高级）</td><td><code>instrument.saturation_kind</code></td><td><code>clip</code></td><td>仪器模型的饱和方式，用于生成合成数据。 可选：削顶（ADC）（<code>clip</code>）；死时间压缩（TDC）（<code>tdc</code>）。</td></tr>\n<tr><td>每个峰宽的采样点数（模型）（高级）</td><td><code>instrument.points_per_fwhm</code></td><td><code>5.0</code></td><td>仪器模型每个半峰宽的采样点数，用于生成合成谱图。</td></tr>\n</tbody></table>\n<h2 id=\"deconvolution\">反卷积</h2>\n<p>反卷积：在哪个质量与电荷范围内找物种、化合物类别、主质量类型，以及判断候选是否为真实物种的规则。大多数规则是高级设置，内置方法已按实测选好。</p>\n<h3 id=\"mass-type\">主质量类型：平均质量与单同位素质量</h3>\n<p>每个物种都报告平均质量；同位素分开、单同位素峰读得可靠时还报告单同位素质量（否则说明原因）。主质量类型决定哪一个作为主质量，用于注释、与主成分的质量差、加合物形式和排序。选“单同位素质量”时，读不出单同位素质量的物种仍用平均质量，并注明原因（见<a href=\"#doc:judgements#mono-not-read\" data-doc=\"judgements\" data-anchor=\"mono-not-read\">判别意见：未读出单同位素质量</a>）。能否读出单同位素质量取决于同位素间距与峰宽之比：ToF 分辨率 15000 时，默认设置约读到 7.5 kDa。</p>\n<table>\n<thead><tr><th>设置</th><th>键</th><th>默认</th><th>说明</th></tr></thead>\n<tbody>\n<tr><td>质量范围（Da）</td><td><code>deconvolution.mass_range</code></td><td><code>[200.0, 300000.0]</code></td><td>搜索物种的中性质量范围 [最小, 最大]。</td></tr>\n<tr><td>电荷范围</td><td><code>deconvolution.charge_range</code></td><td><code>[1, 100]</code></td><td>考虑的电荷数范围 [最小, 最大]。</td></tr>\n<tr><td>m/z 范围</td><td><code>deconvolution.mz_range</code></td><td><code>[null, null]</code></td><td>只读取此 m/z 范围内的谱图数据 [下限, 上限]；空表示不限。</td></tr>\n<tr><td>化合物类别</td><td><code>deconvolution.compound_class</code></td><td><code>auto</code></td><td>决定同位素分布模型、可能的修饰与杂质类型（注释用）。自动：从候选类别中选最吻合的一个，并在物种上注明“自动选择”。 可选：自动选择（<code>auto</code>）；DNA（<code>dna</code>）；RNA（<code>rna</code>）；硫代 DNA（<code>ps_dna</code>）；硫代 RNA（<code>ps_rna</code>）；多肽/蛋白（<code>peptide</code>）；聚糖（<code>glycan</code>）；PEG（<code>peg</code>）；PPG（<code>ppg</code>）；PLGA（<code>plga</code>）；通用（未知类别）（<code>generic</code>）；小分子（<code>small_molecule</code>）。</td></tr>\n<tr><td>候选类别（高级）</td><td><code>deconvolution.class_candidates</code></td><td><code>[\"peptide\", \"dna\", \"rna\", \"glycan\", \"peg\"]</code></td><td>化合物类别为“自动”时可选的类别。</td></tr>\n<tr><td>主质量类型</td><td><code>deconvolution.mass_type</code></td><td><code>average</code></td><td>每个物种都报告平均质量，以及（同位素分开且单同位素峰读得可靠时）单同位素质量。此项决定哪个作为主质量（注释、质量差、加合物形式、排序）。auto 按平均质量处理并给出警告。 可选：平均质量（<code>average</code>）；单同位素质量（读不出时用平均质量并注明原因）（<code>mono</code>）；auto（按平均质量）（<code>auto</code>）。</td></tr>\n<tr><td>读单同位素质量所需的同位素间距（× 峰宽）（高级）</td><td><code>deconvolution.mono_min_spacing_fwhm</code></td><td><code>2.0</code></td><td>同位素间距（1.00336/z）至少为该电荷 m/z 处峰宽（FWHM）的多少倍才读单同位素质量。2.0 时每个齿的窗口含其峰的 98 %。ToF 上这相当于质量上限 1.00336 R / k：分辨率 15000 时 2.0 读到 7.5 kDa。</td></tr>\n<tr><td>最小相对丰度（高级）</td><td><code>deconvolution.min_relative_abundance</code></td><td><code>0.0001</code></td><td>相对最强物种的丰度下限，低于此的组分不报告。</td></tr>\n<tr><td>信噪比阈值（高级）</td><td><code>deconvolution.snr_threshold</code></td><td><code>3.0</code></td><td>谱图中的信号至少高于噪声的倍数。</td></tr>\n<tr><td>电荷网络模型（高级）</td><td><code>deconvolution.model</code></td><td>空</td><td>电荷网络的 ONNX 文件；空：内置模型（未安装时用峰梳估计器）；comb：峰梳估计器。网页版只用峰梳估计器。</td></tr>\n<tr><td>onnxruntime 执行后端（高级）</td><td><code>deconvolution.providers</code></td><td><code>[\"CPUExecutionProvider\"]</code></td><td>运行电荷网络的后端。网页版只在 CPU 上运行。</td></tr>\n<tr><td>逐扫描运行网络（保留项）（高级）</td><td><code>deconvolution.per_frame_nn</code></td><td>关</td><td>保留项：当前处理不读取。</td></tr>\n<tr><td>由同位素间距读电荷（高级）</td><td><code>deconvolution.isotope_charges</code></td><td>空</td><td>峰梳估计器由分开的同位素峰间距读电荷。自动：Orbitrap、FT-ICR 开，ToF 关（ToF 上低电荷态的同位素只是勉强分开）。 可选：自动（空）；开（开）；关（关）。</td></tr>\n<tr><td>同位素间距读数要求相邻峰份额（高级）</td><td><code>deconvolution.isotope_neighbour_share</code></td><td>关</td><td>由同位素间距读电荷时，还要求相邻峰在线性尺度上有同位素峰应有的份额；否则全轮廓谱中强峰的拖尾或振铃（其高度的百分之几）会被读成仪器能分开的最大电荷的同位素峰。</td></tr>\n<tr><td>扣除谱图基底（高级）</td><td><code>deconvolution.subtract_baseline</code></td><td>关</td><td>读谱前先扣除每张谱图的基底（m/z 的 2 % 范围内的滚动中位数），噪声按扣除后的离散度计。用于每个点都有信号的全轮廓谱；经阈值处理的谱图没有基底，不受影响。</td></tr>\n<tr><td>接受只有一个电荷态的物种（高级）</td><td><code>deconvolution.single_charge</code></td><td>关</td><td>也接受只在一个电荷态（z ≥ 2）出现、但同位素间距确定其电荷的物种。默认关：在真实 Orbitrap 寡核苷酸数据上它多找到少数已知物种，但也多出许多无法确认的报告。</td></tr>\n<tr><td>单电荷物种也计（高级）</td><td><code>deconvolution.singly_charged_species</code></td><td>开</td><td>只以单电荷离子出现的物种也计（小分子、聚糖、聚合物）。关时 z = 1 不能单独构成物种。</td></tr>\n<tr><td>电荷态共洗脱相关系数下限（高级）</td><td><code>deconvolution.coelution_r</code></td><td><code>0.5</code></td><td>一个物种的各电荷态在区域内的逐扫描强度曲线的 Pearson 相关系数至少为此值（0 = 不检验）。</td></tr>\n<tr><td>约束电荷网络的投票（高级）</td><td><code>deconvolution.restrain_network_votes</code></td><td>关</td><td>约束电荷网络（不影响峰梳估计器）的第二选择投票及与同位素读数相反的投票。网页版只用峰梳估计器，此项不起作用。</td></tr>\n<tr><td>共享证据：按自身列判断（高级）</td><td><code>deconvolution.shared_evidence_own_columns</code></td><td>关</td><td>大部分强度落在更强物种包络上的拟合物种通常作为电荷误读删除；开启后，若它自己的、不被更强包络占据的基础包络跨两个电荷态，则保留，其共享的加合物包络不计入它。</td></tr>\n<tr><td>共享证据：按洗脱判断（高级）</td><td><code>deconvolution.shared_evidence_elution</code></td><td>开</td><td>同一规则要删除的物种先在区域扫描上检验：去掉更强物种的洗脱曲线后其离子仍有一半以上且有自己的洗脱曲线，则其包络算作它自己的。默认开。</td></tr>\n<tr><td>同位素偏移防护（加合物游走）（高级）</td><td><code>deconvolution.isotope_offset_walk</code></td><td>开</td><td>同位素分开时，加合物游走不把候选移到中心相距五分之四个间距以上的较轻物种上。默认开。</td></tr>\n<tr><td>同位素偏移防护（共享证据）（高级）</td><td><code>deconvolution.isotope_offset_shared</code></td><td>关</td><td>开启后，更强物种同电荷的加合物列若与较弱物种分开的包络中心相距半个到一个半间距，则不占据较弱物种的基础列。用于与共洗脱邻居的加合物形式相差一个同位素的弱物种；默认关。</td></tr>\n<tr><td>允许共洗脱的电荷态子集（高级）</td><td><code>deconvolution.coelution_subset</code></td><td>关</td><td>候选的电荷态须与其最强电荷态共洗脱；开启后，剩下的太少时，彼此共洗脱的一组电荷态也可以。</td></tr>\n<tr><td>精修迭代次数（高级）</td><td><code>deconvolution.refine_iterations</code></td><td><code>2</code></td><td>反卷积精修的迭代次数。</td></tr>\n<tr><td>网络概率下限（高级）</td><td><code>deconvolution.nn_probability_min</code></td><td><code>0.05</code></td><td>电荷网络输出概率的下限。</td></tr>\n<tr><td>最少电荷态数（高级）</td><td><code>deconvolution.min_charge_support</code></td><td><code>2</code></td><td>一个物种至少需要的电荷态数。</td></tr>\n<tr><td>去除多聚体读数（高级）</td><td><code>deconvolution.suppress_multimers</code></td><td>开</td><td>去掉按谐波（另一电荷）读出的多聚体组分。</td></tr>\n<tr><td>谐波峰梳检验（高级）</td><td><code>deconvolution.harmonic_comb_test</code></td><td>开</td><td>去除多聚体读数时，也用较轻物种的同位素峰梳判断较重组分：仪器分得开较轻物种同位素、分不开较重组分时，较重组分的列若呈现这样的峰梳，就是较轻物种的离子按另一电荷读出。关：0.1.2 的判断。</td></tr>\n<tr><td>ln(m/z) 网格步长（高级）</td><td><code>deconvolution.grid_step</code></td><td><code>2e-05</code></td><td>反卷积所用 ln(m/z) 网格的步长。</td></tr>\n<tr><td>每区域最多组分数（高级）</td><td><code>deconvolution.max_components</code></td><td><code>200</code></td><td>每个区域最多拟合的组分数。</td></tr>\n<tr><td>逐扫描拟合定量（高级）</td><td><code>deconvolution.quantify_frames</code></td><td>开</td><td>在区域的每张扫描上拟合各物种并按此定量；同量物种拆分与加合物列修剪需要它。</td></tr>\n<tr><td>逐扫描拟合的组分上限（高级）</td><td><code>deconvolution.quantify_max_components</code></td><td><code>20</code></td><td>每个区域的逐扫描拟合只含最强的这么多个组分，其余在区域加和谱中拟合且不报告。</td></tr>\n</tbody></table>\n<h2 id=\"charge-check\">电荷态检验</h2>\n<p>电荷态检验在同位素峰层面检查每个物种的各电荷态是否真的属于它（见<a href=\"#doc:judgements#charge-states\" data-doc=\"judgements\" data-anchor=\"charge-states\">判别意见：电荷态</a>）。检验只决定表中如何列出和标记，不改变含量、质量或物种。</p>\n<table>\n<thead><tr><th>设置</th><th>键</th><th>默认</th><th>说明</th></tr></thead>\n<tbody>\n<tr><td>定向搜索电荷态（高级）</td><td><code>deconvolution.targeted_charge_search</code></td><td>关</td><td>从一个由同位素间距确定的电荷态出发，逐扫描在相邻电荷态应出现同位素峰的位置搜索（与对照位置比较）。只用于同位素分开的阈值化扫描。</td></tr>\n<tr><td>电荷态检验</td><td><code>deconvolution.charge_isotope_check</code></td><td>开</td><td>在同位素峰层面检验每个物种的电荷态：最强电荷态（参照态）的同位素峰须在其他电荷态的相应位置出现（容差内）、峰高相似、色谱曲线一致。未通过的电荷态单独列出，参照态包络有多个峰顶时标记。只决定列表与标记，不改变含量、质量或物种。同位素未分开时改为比对包络；质心数据不做。</td></tr>\n<tr><td>电荷态检验的质量容差（ppm）</td><td><code>deconvolution.charge_isotope_ppm</code></td><td><code>10.0</code></td><td>同位素峰位置比对的容差。</td></tr>\n<tr><td>标记无第二电荷态的物种</td><td><code>deconvolution.second_charge_state_flag</code></td><td>开</td><td>标记没有确认第二个电荷态的物种，并在报告中单独列出：多电荷分析物通常不会只有一个电荷态。不删除物种，不改变含量。</td></tr>\n<tr><td>无第二电荷态标记的质量下限（Da）</td><td><code>deconvolution.second_charge_state_min_mass</code></td><td><code>2000.0</code></td><td>低于此质量的物种（以及小分子类别）不作上项标记。</td></tr>\n</tbody></table>\n<h2 id=\"adducts\">加合物</h2>\n<p>加合物：按色谱模式决定候选加合物（如离子对反相的 TEA、HFIP，反相的 Na、K、NH4），以及加合物形式如何识别与计数。</p>\n<table>\n<thead><tr><th>设置</th><th>键</th><th>默认</th><th>说明</th></tr></thead>\n<tbody>\n<tr><td>加合物列比例上限（高级）</td><td><code>deconvolution.adduct_ratio_bound</code></td><td><code>0.0</code></td><td>拟合物种的一个加合物列最多含：区域最强物种中该加合物态与基础形式之比的这么多倍 × 本物种的基础形式（且不少于下项乘以基础形式）；超出部分按该质量处的独立物种计。0：不设上限（默认）；实测值为 10。</td></tr>\n<tr><td>加合物列比例下限（高级）</td><td><code>deconvolution.adduct_ratio_floor</code></td><td><code>1.0</code></td><td>设了上项时，一个加合物态无论最强物种如何至少可含其基础形式的这么多倍：1 表示可达到其基础形式。</td></tr>\n<tr><td>流动相（加合物）模式</td><td><code>deconvolution.adducts.mode</code></td><td><code>rplc</code></td><td>按色谱模式决定候选加合物（括号内为该模式的加合物）。 可选：反相 LC（Na、K、NH4）（<code>rplc</code>）；反相 LC（TFA）（Na、K、TFA）（<code>rplc_tfa</code>）；离子对反相（TEA、DIPEA、HFIP、Na、K）（<code>iprp</code>）；离子对反相（同 iprp）（TEA、DIPEA、HFIP、Na、K）（<code>ip-rplc</code>）；HILIC（NH4、Na、K、formate、acetate）（<code>hilic</code>）；离子对 HILIC（TEA、DIPEA、NH4、Na、K）（<code>ip-hilic</code>）；正相 LC（Na、K、NH4）（<code>nplc</code>）；体积排阻（SEC）（Na、K、NH4）（<code>sec</code>）；非变性 ESI（Na、K、NH4）（<code>native</code>）；聚合物（Na、K、NH4）（<code>polymer</code>）；无加合物（不拟合加合物）（<code>none</code>）。</td></tr>\n<tr><td>额外加入的加合物</td><td><code>deconvolution.adducts.include</code></td><td><code>[]</code></td><td>在模式的列表之外加入的加合物（名称或化学式）。</td></tr>\n<tr><td>排除的加合物</td><td><code>deconvolution.adducts.exclude</code></td><td><code>[]</code></td><td>从模式的列表中去掉的加合物。</td></tr>\n<tr><td>每种加合物最多个数（高级）</td><td><code>deconvolution.adducts.max_per_type</code></td><td><code>3</code></td><td>一个离子上同一种加合物最多几个。</td></tr>\n<tr><td>加合物总数上限（高级）</td><td><code>deconvolution.adducts.max_total</code></td><td><code>4</code></td><td>一个离子上加合物的总数上限。</td></tr>\n<tr><td>混合的加合物种类上限（高级）</td><td><code>deconvolution.adducts.max_types_mixed</code></td><td><code>2</code></td><td>一个离子上最多混合几种加合物。</td></tr>\n<tr><td>报告加合物的最小份额（保留项）（高级）</td><td><code>deconvolution.adducts.min_fraction_report</code></td><td><code>0.005</code></td><td>保留项：当前处理不读取。</td></tr>\n<tr><td>只用谱图中有证据的加合物</td><td><code>deconvolution.adducts.require_evidence</code></td><td>开</td><td>只保留谱图显示的加合物种类：最强物种在 M + 加合物质量处的包络须像物种一样通过一致性检验（两个电荷态，同位素分开时还要有同位素峰梳）。</td></tr>\n<tr><td>加合物证据取自整个运行（高级）</td><td><code>deconvolution.adducts.evidence_from_run</code></td><td>关</td><td>开启后，运行中某个区域有证据的加合物种类可在每个区域拟合，由拟合决定每个物种含多少。需要先对各区域做一遍检验，较慢。默认关。</td></tr>\n<tr><td>加合物证据的范围（高级）</td><td><code>deconvolution.adducts.evidence_scope</code></td><td><code>all</code></td><td>上项开启时，哪些区域的证据算数：全部区域，或只看最强物种所在的区域。 可选：全部区域（<code>all</code>）；最强物种所在区域（<code>main</code>）。</td></tr>\n<tr><td>重合加合物列按证据归属（高级）</td><td><code>deconvolution.adducts.coincident_by_evidence</code></td><td>关</td><td>较弱物种的加合物列与较强物种的某个加合物态相距半个道尔顿以内时归较强物种；开启后只考虑本区域拟合的加合物种类的态，且离子与自身物种一起洗脱的列仍留在原处。默认关。</td></tr>\n<tr><td>列出未归属的加合物信号（高级）</td><td><code>deconvolution.adducts.unattributed_check</code></td><td>关</td><td>为每个报告的物种列出其电荷态上、与之共洗脱、未被任何物种或加合物形式解释的加合物信号。只是列表，不改变含量、质量或物种。默认关。</td></tr>\n<tr><td>仅识别用的加合物态（高级）</td><td><code>deconvolution.adducts.identify_only</code></td><td><code>[]</code></td><td>这些加合物态不作为加合物列拟合，只在运行层面识别：在较强共洗脱物种质量加上其中某态处另行报告的物种即为其加合物形式（在数量上限内）。按输出中的写法填写，如 +177.16、+TPAO+177.16。</td></tr>\n</tbody></table>\n<h2 id=\"regions\">区域</h2>\n<p>区域：先在色谱曲线上找峰，把保留时间划分为区域，再在每个区域内反卷积。也可设定分析时间窗。</p>\n<h3 id=\"rt-window\">分析时间窗</h3>\n<p>[起点, 终点]（分钟）。只在窗内划分区域、反卷积、积分 TIC 和 UV、计算纯度与含量，用于去掉进样前沿和柱冲洗。任一端可留空（从运行开始 / 到运行结束）。可在方法中设定（regions.rt_window），也可在“运行开关”中只为本次运行设定（优先于方法）。靠近时间窗边界的物种会有“位于分析时间窗边缘”的说明。</p>\n<table>\n<thead><tr><th>设置</th><th>键</th><th>默认</th><th>说明</th></tr></thead>\n<tbody>\n<tr><td>区域来源</td><td><code>regions.source</code></td><td><code>tic</code></td><td>按哪条色谱曲线划分要反卷积的保留时间区域。 可选：TIC（总离子流）（<code>tic</code>）；UV（<code>uv</code>）；BPC（基峰）（<code>bpc</code>）；固定宽度的窗口（<code>fixed</code>）。</td></tr>\n<tr><td>固定窗口宽度（min）（高级）</td><td><code>regions.window_min</code></td><td><code>0.5</code></td><td>来源为“固定”或找不到峰时的窗口宽度。</td></tr>\n<tr><td>区域边距（min）（高级）</td><td><code>regions.margin_min</code></td><td><code>0.05</code></td><td>每个区域两侧各加宽的时间。</td></tr>\n<tr><td>区域最少扫描数（高级）</td><td><code>regions.min_frames</code></td><td><code>2</code></td><td>一个区域至少包含的扫描数。</td></tr>\n<tr><td>区域峰的信噪比下限</td><td><code>regions.min_snr</code></td><td><code>10.0</code></td><td>色谱峰高出曲线噪声这么多倍才成为区域（寡核苷酸方法用 3：单独洗脱的 2 % 杂质约为噪声的 4 倍）。</td></tr>\n<tr><td>区域峰的相对高度下限（高级）</td><td><code>regions.min_rel_height</code></td><td><code>0.002</code></td><td>色谱峰还须达到最高峰高度的这个比例（0.001 = 0.1 %），防止主峰拖尾上的波纹成为区域。</td></tr>\n<tr><td>也由质量迹线划分区域</td><td><code>regions.mass_traces</code></td><td>关</td><td>总离子流把所有离子加在一起：高背景下，一个在自身质量通道上升百倍的物种可能不在 TIC 上形成峰。开启后，质量迹线色谱（每个 1 m/z 通道高出其自身背景部分之和）中峰顶不在任何区域内的峰也成为区域。这样发现的物种会标记“仅由质量迹线发现”。</td></tr>\n<tr><td>质量迹线区域数上限（高级）</td><td><code>regions.max_mass_trace_regions</code></td><td><code>10</code></td><td>这样增加的区域最多几个（最高的峰优先）。</td></tr>\n<tr><td>分析时间窗（min）</td><td><code>regions.rt_window</code></td><td>空</td><td>[起点, 终点]（分钟，任一端可空表示从运行开始 / 到运行结束）；空：分析整个运行。只在窗内划分区域、反卷积、积分 TIC 和 UV、计算纯度与含量：用于去掉进样前沿和柱冲洗（例如 [2, 30]）。“运行开关”中的分析时间窗优先于此项。</td></tr>\n</tbody></table>\n<h2 id=\"linking\">关联</h2>\n<p>关联：把各扫描、各区域的读数连成物种，以及对加合物形式和后段洗脱的处理。</p>\n<table>\n<thead><tr><th>设置</th><th>键</th><th>默认</th><th>说明</th></tr></thead>\n<tbody>\n<tr><td>关联的质量容差（ppm）（高级）</td><td><code>linking.mass_tolerance_ppm</code></td><td><code>30.0</code></td><td>跨扫描、跨区域把读数关联为同一物种的容差。</td></tr>\n<tr><td>关联的质量容差（Da）（高级）</td><td><code>linking.mass_tolerance_da</code></td><td><code>0.5</code></td><td>同上，以道尔顿计。</td></tr>\n<tr><td>物种最少扫描数（高级）</td><td><code>linking.min_frames</code></td><td><code>2</code></td><td>一个物种至少出现在几张扫描中。</td></tr>\n<tr><td>允许的扫描间断（高级）</td><td><code>linking.max_gap_frames</code></td><td><code>2</code></td><td>关联时最多允许连续缺几张扫描。</td></tr>\n<tr><td>化学噪声判据（高级）</td><td><code>linking.noise_peak_ratio</code></td><td><code>3.0</code></td><td>物种提取离子色谱的最大值 / 中位数低于此值时视为化学噪声。</td></tr>\n<tr><td>主成分的后段洗脱不单独报告</td><td><code>linking.set_aside_later_elutions</code></td><td>关</td><td>主物种在其谱带之后再次出现的同一分子（不超过其二十分之一、在谱带后 0.2 min 以上开始、同位素表明是同一分子：拖尾或柱冲洗时再洗脱）写入主物种的标记，不作为物种报告。默认关：晚洗脱的异构体也会被这样处理。寡核苷酸方法开启。</td></tr>\n<tr><td>识别错一个同位素的加合物形式（高级）</td><td><code>linking.identify_read_off</code></td><td>关</td><td>另行报告的物种与其母体的质量差只差一个同位素就符合某加合物态时，也识别为加合物形式（在容差内、最多半个同位素步长，且无共洗脱物种按读数相符；若该类别的修饰也能解释，则标为“不确定”）。内置方法都关。</td></tr>\n<tr><td>只用有证据的加合物标记形式（高级）</td><td><code>linking.mark_evidenced_only</code></td><td>关</td><td>标记单列的加合物形式时，只用运行有证据的加合物（阳离子、某区域拟合过的加合物、仅识别用的态），而不是模式列表中的全部加合物。内置方法都关。</td></tr>\n</tbody></table>\n<h2 id=\"isobaric\">同量物种</h2>\n<p>同量物种：一个真实杂质可能恰好与某强物种的加合物形式质量相同（例如与 +TPAO 形式同量的杂质）。开启拆分后，软件按洗脱曲线把它从加合物形式中分出为独立物种（见<a href=\"#doc:judgements#isobaric-species\" data-doc=\"judgements\" data-anchor=\"isobaric-species\">判别意见：与加合物形式同量的物种</a>）。</p>\n<table>\n<thead><tr><th>设置</th><th>键</th><th>默认</th><th>说明</th></tr></thead>\n<tbody>\n<tr><td>按洗脱曲线拆分同量物种</td><td><code>linking.split_isobaric_forms</code></td><td>关</td><td>区分真实物种与其共洗脱物种的、质量相同的加合物形式：一个已识别的加合物形式，若其占母体的份额在一侧峰翼上升，超出扫描噪声和纯形式应有的差异（母体份额预测值的 1.5 倍），且离子出现在三个或更多电荷态上，就拆分为独立物种；较小或未确认的超出仍留在形式中，作为候选写入母体标记。需要逐扫描拟合定量。“运行开关”可对单次运行关闭。默认关；rda_iprp_neg_oligo 开启。</td></tr>\n<tr><td>拆分的运行份额下限（%）（高级）</td><td><code>linking.isobaric_min_percent</code></td><td><code>0.5</code></td><td>低于所列物种（基础形式）这一份额的拆分仍作为候选。</td></tr>\n<tr><td>拆分的形式份额下限（%）（高级）</td><td><code>linking.isobaric_min_form_percent</code></td><td><code>10.0</code></td><td>低于其形式列所含数量这一份额的拆分也仍作为候选（该数量包括拆分本身和共洗脱物种放入该列的部分）；0：只用上项作下限。</td></tr>\n<tr><td>以解码器结果确认拆分（高级）</td><td><code>linking.isobaric_decoder_evidence</code></td><td>关</td><td>拆分开启时：超出部分的离子高于形式的电荷态不足三个时，由解码器自己的发现确认（它在三个或更多电荷态上找到、后被计入该形式的物种）。</td></tr>\n<tr><td>修剪不随物种洗脱的加合物列读数（高级）</td><td><code>linking.trim_untracked_forms</code></td><td>关</td><td>从每个拟合的加合物列中去掉不随其物种洗脱的读数（例如附近更强物种的同位素拖尾），按拆分的标准判断；去掉的部分不归属任何物种，母体标记中注明占该形式的比例。需要逐扫描拟合定量。默认关。</td></tr>\n</tbody></table>\n<h2 id=\"integration\">积分</h2>\n<p>色谱积分（Agilent 风格的积分事件）。UV、TIC 和反卷积提取离子色谱（EIC）各有一组设置；纯度用 UV（或方法所设信号）的峰表。</p>\n<h3 id=\"slope-sensitivity\">斜率阈值</h3>\n<p>积分按曲线的斜率找峰的起点、峰顶和终点。斜率阈值为 0 时由曲线噪声读取（导数的五倍稳健偏差）：“斜率噪声”为“分块”时每分钟一块取中位数，死体积、柱冲洗或密集峰簇不会把阈值抬高（UV 默认）。大于 0 的数为手动阈值，单位是曲线单位每分钟：同一个数在 AU 曲线和计数曲线上含义完全不同。阈值偏高时小峰不被积分，软件会警告“斜率阈值是该曲线噪声所需的 N 倍”。</p>\n<h3 id=\"timed-events\">定时积分事件</h3>\n<p>与 Agilent 积分事件相同的定时事件，按 JSON 列表填写，每项为 {\"time\": 分钟, \"event\": 事件名, \"value\": 值}。例如 [{\"time\": 0.0, \"event\": \"integration_off\", \"value\": null}, {\"time\": 1.5, \"event\": \"integration_on\", \"value\": null}]。常用事件：integration_on / integration_off、solvent_peak（溶剂峰）、split_peak（分割）、baseline_now、baseline_hold、tangent_skim、front_tangent_skim、shoulders、peak_sum_slice，以及在某时刻改变 slope_sensitivity、peak_width、area_reject 等数值的事件。</p>\n<p>下表中键的 <code>&lt;信号&gt;</code> 为 <code>uv</code>（UV）、<code>tic</code>（TIC）或 <code>deic</code>（反卷积 EIC），三组设置各自独立；默认一栏依次为三者的默认值。</p>\n<table>\n<thead><tr><th>设置</th><th>键</th><th>默认（UV / TIC / 反卷积 EIC）</th><th>说明</th></tr></thead>\n<tbody>\n<tr><td>斜率阈值</td><td><code>integration.&lt;信号&gt;.slope_sensitivity</code></td><td><code>0.0</code> / <code>1.0</code> / <code>1.0</code></td><td>大于 0：手动设定的阈值，单位为曲线单位每分钟（1.0 在 AU 曲线和计数曲线上意义完全不同）；0：从曲线噪声读取（其导数的五倍稳健偏差，“斜率噪声”决定在哪里读）。UV 默认 0。</td></tr>\n<tr><td>峰宽（min）</td><td><code>integration.&lt;信号&gt;.peak_width</code></td><td><code>0.1</code> / <code>0.1</code> / <code>0.1</code></td><td>预期的半高峰宽。</td></tr>\n<tr><td>面积下限（高级）</td><td><code>integration.&lt;信号&gt;.area_reject</code></td><td><code>0.0</code> / <code>0.0</code> / <code>0.0</code></td><td>面积低于此值的峰不报告（0 = 不限）。</td></tr>\n<tr><td>峰高下限（高级）</td><td><code>integration.&lt;信号&gt;.height_reject</code></td><td><code>0.0</code> / <code>0.0</code> / <code>0.0</code></td><td>峰高低于此值的峰不报告（0 = 不限）。</td></tr>\n<tr><td>面积百分比下限（%）</td><td><code>integration.&lt;信号&gt;.area_pct_reject</code></td><td><code>0.0</code> / <code>0.0</code> / <code>0.0</code></td><td>面积占总面积低于此百分比的峰不报告（0 = 不限）。</td></tr>\n<tr><td>肩峰处理</td><td><code>integration.&lt;信号&gt;.shoulders</code></td><td><code>off</code> / <code>off</code> / <code>off</code></td><td>关：不切肩峰；垂线（drop）：在峰翼斜率减缓至少一个斜率阈值、再变陡同样多处用垂线切下肩峰（代码 S，标记“肩峰”）；切线（tangent）：按垂线处理。</td></tr>\n<tr><td>切线撇峰方式（保留项）（高级）</td><td><code>integration.&lt;信号&gt;.tangent_skim_mode</code></td><td><code>standard</code> / <code>standard</code> / <code>standard</code></td><td>保留项：当前处理不读取。</td></tr>\n<tr><td>后切线撇峰的峰高比（高级）</td><td><code>integration.&lt;信号&gt;.tail_skim_height_ratio</code></td><td><code>0.0</code> / <code>0.0</code> / <code>0.0</code></td><td>母峰与子峰的峰高比高于此值时，母峰拖尾上的子峰用切线撇峰（0 = 关）。</td></tr>\n<tr><td>前切线撇峰的峰高比（高级）</td><td><code>integration.&lt;信号&gt;.front_skim_height_ratio</code></td><td><code>0.0</code> / <code>0.0</code> / <code>0.0</code></td><td>同上，用于母峰前沿上的子峰（0 = 关）。</td></tr>\n<tr><td>撇峰的峰谷比（%）（高级）</td><td><code>integration.&lt;信号&gt;.skim_valley_ratio</code></td><td><code>20.0</code> / <code>20.0</code> / <code>20.0</code></td><td>谷高须超过子峰高度的这个百分比才撇峰。</td></tr>\n<tr><td>每个谷都落基线（高级）</td><td><code>integration.&lt;信号&gt;.baseline_all_valleys</code></td><td>关 / 关 / 关</td><td>开：谷到谷基线；关：峰簇内在谷处垂线切分，共用一条直线基线（Agilent 默认）。</td></tr>\n<tr><td>检测负峰（高级）</td><td><code>integration.&lt;信号&gt;.detect_negative_peaks</code></td><td>关 / 关 / 关</td><td>也积分向下的峰（用于积分事件）。</td></tr>\n<tr><td>固定峰宽（高级）</td><td><code>integration.&lt;信号&gt;.fixed_peak_width</code></td><td>关 / 关 / 关</td><td>积分事件用：峰宽不随时间调整。</td></tr>\n<tr><td>面积上限（高级）</td><td><code>integration.&lt;信号&gt;.max_area</code></td><td><code>0.0</code> / <code>0.0</code> / <code>0.0</code></td><td>面积高于此值的峰不报告（0 = 不限）。</td></tr>\n<tr><td>峰高上限（高级）</td><td><code>integration.&lt;信号&gt;.max_height</code></td><td><code>0.0</code> / <code>0.0</code> / <code>0.0</code></td><td>峰高高于此值的峰不报告（0 = 不限）。</td></tr>\n<tr><td>面积单位（高级）</td><td><code>integration.&lt;信号&gt;.area_unit</code></td><td><code>signal*s</code> / <code>signal*s</code> / <code>signal*s</code></td><td>面积的时间单位：以 s 结尾按秒计（信号 × 秒），否则按分钟。</td></tr>\n<tr><td>定时积分事件（高级）</td><td><code>integration.&lt;信号&gt;.timed_events</code></td><td><code>[]</code> / <code>[]</code> / <code>[]</code></td><td>Agilent 风格的定时事件，JSON 列表，每项 {\"time\": 分钟, \"event\": 事件名, \"value\": 值}，例如 {\"time\": 1.2, \"event\": \"solvent_peak\", \"value\": null}。</td></tr>\n<tr><td>峰终点判据（高级）</td><td><code>integration.&lt;信号&gt;.peak_end</code></td><td><code>slope</code> / <code>slope</code> / <code>slope</code></td><td>斜率（slope）：峰顶后斜率首次回到阈值内处，噪声曲线上相邻峰各有自己的基线；稳定（settled）：斜率在一个峰宽内都保持在阈值内处，期间再次上升视为越过谷，在同一峰簇内用垂线切分。</td></tr>\n<tr><td>峰高信噪比下限（高级）</td><td><code>integration.&lt;信号&gt;.height_snr_reject</code></td><td><code>0.0</code> / <code>0.0</code> / <code>0.0</code></td><td>峰高低于曲线点噪声（一阶差分的稳健离散度）这么多倍的峰不报告；0 = 关。</td></tr>\n<tr><td>斜率噪声的读法（高级）</td><td><code>integration.&lt;信号&gt;.slope_noise</code></td><td><code>blocks</code> / <code>trace</code> / <code>trace</code></td><td>斜率阈值为 0（自动）时从哪里读导数噪声：整条曲线（0.1.2），或分块（每分钟一块取中位数，死体积、柱冲洗或密集峰簇不会抬高它）。UV 默认分块。</td></tr>\n<tr><td>求导方式（高级）</td><td><code>integration.&lt;信号&gt;.derivative</code></td><td><code>bunched</code> / <code>bunched</code> / <code>bunched</code></td><td>成束（bunched）：曲线按四分之一峰宽平均后逐点求导（0.1.2）；Savitzky-Golay：半个峰宽的二阶 SG 导数，用于等间隔采样的曲线。峰顶、谷和峰起点都在成束曲线上读。</td></tr>\n</tbody></table>\n<h2 id=\"quant\">定量</h2>\n<p>定量：纯度用哪条信号、杂质表下限、加合物形式是否合并、UV 纯度计入哪些峰。</p>\n<h3 id=\"merge-adduct-forms\">合并加合物形式</h3>\n<p>关（默认）：识别出的加合物形式列在其母体旁，表格的主百分比是各物种基础形式的份额；开：加合物形式计入母体，主百分比是全部形式的份额（防护规则排除的形式除外）。两种百分比总是一并写出（percent_base、percent_merged），处理后也可以在结果页切换而无须重新处理。“运行开关”中的“合并加合物形式”只对本次运行起作用（命令行 --merge-adduct-forms / --no-merge-adduct-forms）。</p>\n<h3 id=\"uv-purity-scope\">UV 纯度计入范围</h3>\n<p>全部峰（0.1.2 的做法）：UV 峰表中除溶剂峰外的每个峰都计入。样品峰：去掉已证明不属于样品的峰（溶剂事件、在样品洗脱范围外且没有其物种、没有物种的宽鼓包、峰范围内没有离子）。有物种信号的峰：只计入每单位 UV 面积的物种信号达到最强者一定比例（“物种信号下限”）的峰。选后两者时三种读数都写出，所选的为主读数；未计入的峰在 UV 峰表的“说明”列写明原因。需要 MS 扫描。</p>\n<table>\n<thead><tr><th>设置</th><th>键</th><th>默认</th><th>说明</th></tr></thead>\n<tbody>\n<tr><td>纯度所用信号</td><td><code>quant.purity_signal</code></td><td><code>uv</code></td><td>按哪条色谱曲线计算面积纯度。 可选：UV（<code>uv</code>）；TIC（<code>tic</code>）；反卷积 EIC（<code>deic</code>）。</td></tr>\n<tr><td>杂质表下限（%）</td><td><code>quant.impurity_floor_pct</code></td><td><code>0.01</code></td><td>低于此份额的物种不列入杂质表。</td></tr>\n<tr><td>主物种（保留项）（高级）</td><td><code>quant.main_species</code></td><td><code>largest</code></td><td>保留项：当前处理以最强物种为主成分，不读取此项。</td></tr>\n<tr><td>样品量（标示量）</td><td><code>quant.sample_amount</code></td><td>空</td><td>用于计算含量占标示量的百分比；空：不计算。</td></tr>\n<tr><td>合并加合物形式</td><td><code>quant.merge_adduct_forms</code></td><td>关</td><td>关：识别出的加合物形式列在其母体旁，各物种的主百分比为基础形式的份额；开：计入母体，主百分比为全部形式的份额（防护规则排除的形式除外）。两种百分比总是一并给出。“运行开关”可对单次运行改变。</td></tr>\n<tr><td>UV 纯度计入范围</td><td><code>quant.uv_purity_scope</code></td><td><code>all</code></td><td>UV 面积纯度计入哪些峰：全部（0.1.2：除溶剂峰外的所有峰）；样品峰（除已证明不属于样品的峰：溶剂事件、在样品洗脱范围外且无其物种、无物种的宽鼓包、峰范围内无离子）；有物种信号的峰（每单位 UV 面积的物种信号达到最强者的“物种信号下限”）。选后两者时三种读数都写出，所选为主读数。 可选：全部峰（0.1.2）（<code>all</code>）；样品峰（<code>sample</code>）；有物种信号的峰（<code>ms</code>）。</td></tr>\n<tr><td>物种信号下限（高级）</td><td><code>quant.uv_ms_min_response</code></td><td><code>0.02</code></td><td>UV 峰每单位 UV 面积的反卷积物种信号，占含最多者的比例。</td></tr>\n<tr><td>宽鼓包宽度（高级）</td><td><code>quant.uv_hump_width</code></td><td><code>0.0</code></td><td>一串相连的 UV 峰半高宽超过这么多个参照峰宽、且无样品物种或完全在其洗脱范围外时，视为宽鼓包（柱冲洗）而不是峰；0 = 关。</td></tr>\n<tr><td>样品洗脱范围的余量（× 峰宽）（高级）</td><td><code>quant.uv_zone_margin</code></td><td><code>13.0</code></td><td>样品洗脱范围：从份额 ≥ 0.1 % 的物种的第一个到最后一个峰顶，两侧再加宽这么多个峰宽（integration.uv.peak_width）。</td></tr>\n</tbody></table>\n<h2 id=\"calibration\">校准</h2>\n<p>校准：由面积计算含量。不设校准时只报告面积与百分比。</p>\n<table>\n<thead><tr><th>设置</th><th>键</th><th>默认</th><th>说明</th></tr></thead>\n<tbody>\n<tr><td>校准方式</td><td><code>quant.calibration.mode</code></td><td><code>none</code></td><td>无：不计算含量；外标：按标准曲线（各级的量与面积）；响应因子：量 = 面积 / 响应因子。 可选：无（<code>none</code>）；外标曲线（<code>external</code>）；响应因子（<code>response_factor</code>）。</td></tr>\n<tr><td>校准级别</td><td><code>quant.calibration.levels</code></td><td><code>[]</code></td><td>外标曲线的各级，JSON 列表 [[量, 面积], ...]。</td></tr>\n<tr><td>回归加权</td><td><code>quant.calibration.weighting</code></td><td><code>none</code></td><td>外标曲线的回归加权。 可选：不加权（<code>none</code>）；1/x（<code>1/x</code>）；1/x²（<code>1/x2</code>）。</td></tr>\n<tr><td>过原点</td><td><code>quant.calibration.force_zero</code></td><td>关</td><td>外标曲线强制过原点。</td></tr>\n<tr><td>响应因子</td><td><code>quant.calibration.response_factor</code></td><td><code>1.0</code></td><td>校准方式为“响应因子”时：面积 / 量。</td></tr>\n<tr><td>量的单位</td><td><code>quant.calibration.amount_unit</code></td><td><code>mg/mL</code></td><td>含量的单位，例如 mg/mL。</td></tr>\n</tbody></table>\n<h2 id=\"saturation\">饱和</h2>\n<p>饱和检测：TIC 平顶、相对 UV 的 MS 响应下降、检测器削顶；以及 UV 与 MS 的时间差。</p>\n<table>\n<thead><tr><th>设置</th><th>键</th><th>默认</th><th>说明</th></tr></thead>\n<tbody>\n<tr><td>ESI 饱和判据</td><td><code>saturation.esi_ratio_drop</code></td><td><code>0.25</code></td><td>相对 UV，MS 响应在峰顶比两翼低这个比例（0.25 = 25 %）以上时标记 ESI 饱和。</td></tr>\n<tr><td>TIC 平顶判据</td><td><code>saturation.flat_top_fraction</code></td><td><code>0.2</code></td><td>TIC 在峰的这个比例以上范围内呈平顶时标记饱和。</td></tr>\n<tr><td>检测器饱和电平（高级）</td><td><code>saturation.detector_level</code></td><td>空</td><td>MS 谱图中高于此强度的信号视为检测器削顶；空：由数据判断。</td></tr>\n<tr><td>UV 与 MS 的时间差（min）</td><td><code>saturation.uv_delay_min</code></td><td>空</td><td>UV 相对 MS 的延迟（分钟；UV 滞后于 MS 为正，MS 在 UV 下游时通常为负）。空：由体积和流速计算，二者未知时由运行估计。</td></tr>\n</tbody></table>\n<h2 id=\"report\">报告</h2>\n<p>报告：标题等。网页版的报告在“报告与导出”中生成。</p>\n<table>\n<thead><tr><th>设置</th><th>键</th><th>默认</th><th>说明</th></tr></thead>\n<tbody>\n<tr><td>报告标题</td><td><code>report.title</code></td><td>空</td><td>报告的标题；空：用运行名。</td></tr>\n<tr><td>报告中绘图（高级）</td><td><code>report.plots</code></td><td>开</td><td>本机程序的 HTML 报告是否附图。网页版的图在界面中查看和保存。</td></tr>\n<tr><td>报告中的物种图数上限（高级）</td><td><code>report.max_species_plots</code></td><td><code>12</code></td><td>本机程序的报告最多为几个物种绘图。</td></tr>\n</tbody></table>",
   "id": "settings",
   "source": "web/app/docs/settings.md",
   "title": "设置"
  },
  {
   "headings": [
    {
     "id": "错误代码与处理",
     "level": 1,
     "title": "错误代码与处理"
    },
    {
     "id": "e_input",
     "level": 2,
     "title": "EINPUT：输入有误"
    },
    {
     "id": "e_polarity",
     "level": 2,
     "title": "EPOLARITY：极性问题"
    },
    {
     "id": "e_method",
     "level": 2,
     "title": "EMETHOD：方法或设置无法使用"
    },
    {
     "id": "e_read",
     "level": 2,
     "title": "EREAD：文件读取失败"
    },
    {
     "id": "e_mem",
     "level": 2,
     "title": "EMEM：内存不足"
    },
    {
     "id": "e_py",
     "level": 2,
     "title": "EPY：内部错误"
    },
    {
     "id": "e_cancelled",
     "level": 2,
     "title": "ECANCELLED：已取消"
    },
    {
     "id": "warnings",
     "level": 2,
     "title": "软件警告"
    }
   ],
   "html": "<h1 id=\"错误代码与处理\">错误代码与处理</h1>\n<p>处理出错时，页面显示中文说明、错误代码和“详细信息（Details）”（英文原文与程序的调用记录）。需要求助时，请把错误代码和详细信息一起发给维护人员（详细信息中不含数据内容）。</p>\n<h2 id=\"e_input\">E_INPUT：输入有误</h2>\n<p>所给的文件、选项或设置无法使用。常见原因：</p>\n<ul><li>文件不是 mzML 或 mzMLb（例如直接选了 <code>.raw</code> 或 <code>.d</code>）：请先用 msconvert 转换（见<a href=\"#doc:input#msconvert\" data-doc=\"input\" data-anchor=\"msconvert\">输入数据</a>）。</li><li>mzMLb 文件用了网页版不支持的压缩过滤器（说明中提到 blosc 或 filter）：请用 msconvert 重新转换（gzip 压缩），或转为 mzML。</li><li>名称别名文件有误：某行没有 <code>=</code>、左边或右边为空、含不可见字符，或文件不是 UTF-8（见<a href=\"#doc:input#aliases\" data-doc=\"input\" data-anchor=\"aliases\">名称别名</a>）。</li><li>分析时间窗无法使用（例如起点大于终点）。</li><li>UV 空白文件无法使用。</li><li>还没有打开运行或还没有处理就请求结果。</li></ul>\n<h2 id=\"e_polarity\">E_POLARITY：极性问题</h2>\n<p>无法按当前极性设置处理本运行。可能是：</p>\n<ul><li>部分扫描没有标明极性（有些转换器不写）：在“处理”页的“未标极性的扫描按”中选择正离子、负离子或“按极性切换周期”；</li><li>所说明的极性与文件中已标的扫描矛盾；</li><li>方法要求的极性在运行中没有扫描（例如用负离子方法处理正离子运行）：换用合适的方法。</li></ul>\n<p>见<a href=\"#doc:input#polarity\" data-doc=\"input\" data-anchor=\"polarity\">输入数据：极性</a>。</p>\n<h2 id=\"e_method\">E_METHOD：方法或设置无法使用</h2>\n<p>方法文件（YAML）或设置表中的值不被接受。说明中写明是哪一项、为什么（例如“设置项 X 必须是数字”、“不在可选值中”、“超出范围”），并附英文原文。请改正该项后重新开始处理；设置表中可“恢复”该项或“全部恢复为方法值”。见<a href=\"#doc:settings\" data-doc=\"settings\" data-anchor=\"\">设置</a>。</p>\n<h2 id=\"e_read\">E_READ：文件读取失败</h2>\n<p>数据文件或 UV 文件无法读取：文件损坏、不完整（例如还在复制或下载中）、或格式不符。请确认文件完整（大小与原文件相同），必要时重新转换。UV 文件的格式见<a href=\"#doc:input#uv-csv\" data-doc=\"input\" data-anchor=\"uv-csv\">UV 数据</a>。</p>\n<h2 id=\"e_mem\">E_MEM：内存不足</h2>\n<p>浏览器中单个处理引擎约有 3 GB 内存上限。处理大运行时：</p>\n<ul><li>关闭其他占内存的标签页和程序后重试；</li><li>用“分析时间窗”只处理运行的一部分（见<a href=\"#doc:settings#rt-window\" data-doc=\"settings\" data-anchor=\"rt-window\">设置：分析时间窗</a>）；</li><li>用本机程序处理（见<a href=\"#doc:native#run-natively\" data-doc=\"native\" data-anchor=\"run-natively\">与本机程序的关系</a>）。</li></ul>\n<h2 id=\"e_py\">E_PY：内部错误</h2>\n<p>处理引擎中发生了未预料的错误（Python 异常），或处理引擎未能启动、意外停止。请：</p>\n<ul><li>确认解压后的文件夹完整（不要只复制 <code>index.html</code>），用较新的 Chrome 或 Edge 打开（其他浏览器未经测试）；</li><li>刷新页面后重试；</li><li>仍然出错时，把“详细信息”发给维护人员。</li></ul>\n<h2 id=\"e_cancelled\">E_CANCELLED：已取消</h2>\n<p>处理被取消（点了“取消”，或开始了新的处理）。这不是错误。取消后处理引擎会重新启动，已读入的数据需要重新读入；审阅内容不受影响。</p>\n<h2 id=\"warnings\">软件警告</h2>\n<p>警告不是错误：处理已完成，但有需要注意的情况（例如 UV 与 MS 的时间差是估计的、某区域检测器饱和、锁定质量未找到）。“结果”页的运行信息中列出全部警告，每条给出中文说明并保留英文原文；还没有中文说明的警告标为“（未翻译）”并显示英文原文。警告也写入 Excel 的“设置与版本”表和报告。</p>",
   "id": "troubleshooting",
   "source": "web/app/docs/troubleshooting.md",
   "title": "错误代码与处理"
  },
  {
   "headings": [
    {
     "id": "自由浏览",
     "level": 1,
     "title": "自由浏览"
    },
    {
     "id": "chromatograms",
     "level": 2,
     "title": "色谱"
    },
    {
     "id": "spectrum",
     "level": 2,
     "title": "质谱"
    },
    {
     "id": "eic",
     "level": 2,
     "title": "提取离子色谱（EIC）"
    },
    {
     "id": "zoom",
     "level": 2,
     "title": "缩放"
    },
    {
     "id": "notes",
     "level": 2,
     "title": "标注"
    },
    {
     "id": "save-plots",
     "level": 2,
     "title": "保存图片和导出数据"
    }
   ],
   "html": "<h1 id=\"自由浏览\">自由浏览</h1>\n<p>“自由浏览”页用于在整个运行中查看原始数据，与软件的结果无关：任意时间的质谱、任意 m/z 的提取离子色谱（EIC）。数据文件读入后即可使用，处理前和处理中都可以。</p>\n<h2 id=\"chromatograms\">色谱</h2>\n<p>上方的色谱图可显示 TIC（总离子流）、BPC（基峰色谱）和 UV（文件中的或另给的 UV 色谱），勾选即显示；两种极性都有时可选择极性。</p>\n<ul><li><strong>对齐</strong>：按 UV→MS 的时间差把 UV 移到 MS 时间轴上（时间差来自设置或处理结果，见<a href=\"#doc:settings#uv-delay\" data-doc=\"settings\" data-anchor=\"uv-delay\">设置：UV 与 MS 的时间差</a>）；<strong>原始</strong>：显示 UV 检测器的原始时间。没有时间差信息时显示原始时间。</li><li><strong>显示物种标记</strong>（处理完成后）：在色谱上标出各物种的保留时间窗口（虚线为峰顶，数字为质量 Da），在质谱上标出该时间段内各物种电荷态的 m/z（实线为已列出，虚线为未确认，灰色为仅拟合）。</li></ul>\n<h2 id=\"spectrum\">质谱</h2>\n<ul><li><strong>单击色谱</strong>：显示该时刻的单次扫描质谱。</li><li><strong>Shift + 拖动色谱</strong>：显示该时间区间的平均质谱（仅供显示；软件判别用的是各物种自己的窗口谱）。</li><li>要选到某一确切时刻，先拖动放大色谱再单击。</li></ul>\n<h2 id=\"eic\">提取离子色谱（EIC）</h2>\n<ul><li><strong>单击质谱峰</strong>：提取该 m/z 的 EIC；</li><li>或输入 m/z 和容差（例如 <code>1289.79</code> ± 0.02），按 Enter 提取。</li></ul>\n<p>可以同时显示多条 EIC，每条可单独移除，“清除全部 EIC”全部移除。</p>\n<h2 id=\"zoom\">缩放</h2>\n<p>在任何一张图上：拖动 = 缩放，双击 = 复原（或点“重置缩放”）；单击图例项显示或隐藏该曲线。</p>\n<h2 id=\"notes\">标注</h2>\n<p>按 N（光标在图上时）或点“添加标注”，单击放置标注或拖动标注一个范围，输入文字后 Enter 保存，Esc 取消。页面最下方的“自由浏览标注”列表列出全部标注：单击一条或点“跳转”，图缩放到该标注的位置；点“删除”删除它。自由浏览的标注与审阅标注一样保存在审阅文件中，并导出到 Excel 的“标注”表和报告。</p>\n<h2 id=\"save-plots\">保存图片和导出数据</h2>\n<p>网页版中渲染出的每一张图（“审阅”页和“自由浏览”页的色谱、EIC、质谱、反卷积 EIC）都可以保存：</p>\n<ul><li><strong>保存图片 ▾</strong>，选择格式：<ul><li><strong>SVG 矢量图</strong>：可无损缩放，适合放入报告或用矢量软件编辑；</li><li><strong>PNG 图片（2 倍分辨率）</strong>：位图，按屏幕分辨率的 2 倍绘制，清晰度适合幻灯片和文档。</li></ul></li><li><strong>导出数据</strong>：把图中各曲线的数据存为 CSV（UTF-8，Excel 可直接打开）。</li></ul>\n<p>图片和数据都按<strong>当前缩放</strong>保存：先缩放到要看的范围再保存。图中的标注、图例和坐标轴一并保存。文件名包含运行名、物种编号和图的种类。</p>\n<p>Word 和 PDF 报告中的图另由报告生成（见<a href=\"#doc:export#word-pdf\" data-doc=\"export\" data-anchor=\"word-pdf\">报告与导出</a>）。</p>",
   "id": "viewer",
   "source": "web/app/docs/viewer.md",
   "title": "自由浏览"
  }
 ]
};
