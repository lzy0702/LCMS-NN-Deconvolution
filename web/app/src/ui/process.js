/* lcmsdeconv web page: the 处理 page. Starts the engine when the page opens, reads the chosen
 * mzML / mzMLb file (with an optional UV CSV and name aliases), loads the bundled methods and
 * their settings, and runs the processing with progress, elapsed time and cancel. */
(function () {
  'use strict';

  var LCMS = window.LCMS;
  var U = LCMS.ui.util, bus = LCMS.bus, S = LCMS.store, h = U.h;
  var METHOD_KEY = 'lcmsdeconv.web.method';

  var st = {
    engine: 'idle', bootErr: null, methods: [], method: null, file: null, uvFile: null, aliasFile: null,
    aliasText: null, polarity: '', opening: false, openErr: null, busy: false, started: 0, lastAt: 0,
    lastText: '', frac: null, err: null, emittedDone: false, emittedErr: false, settingsLoading: false
  };
  var els = {};
  var timer = null;

  var proc = LCMS.ui.process = {
    get busy() { return st.busy; },
    init: init,
    start: start,
    cancel: cancel,
    openFile: openFile,
    state: st
  };

  // -------------------------------------------------------------- engine
  bus.on('boot:progress', function (p) {
    if (st.engine !== 'ready') { st.engine = 'booting'; st.bootStage = p; drawBar(); }
  });
  bus.on('boot:ready', function () { st.engine = 'ready'; st.bootErr = null; drawBar(); });
  bus.on('boot:error', function (p) { st.engine = 'error'; st.bootErr = p; drawBar(); });
  bus.on('process:done', function () { st.emittedDone = true; });
  bus.on('process:error', function () { st.emittedErr = true; });
  bus.on('process:progress', function (p) { if (st.busy) onProgress(p); });

  function boot() {
    if (!LCMS.api || !LCMS.api.boot) {
      st.engine = 'error';
      st.bootErr = {code: 'E_INPUT', message_zh: '处理引擎的脚本未加载（src/bridge.js）。请确认文件夹已完整解压。'};
      drawBar();
      return;
    }
    st.engine = 'booting';
    drawBar();
    LCMS.api.boot().then(function (res) {
      var heard = st.engine === 'ready';  // the engine side announced it already
      st.engine = 'ready';
      st.bootErr = null;
      if (!heard) bus.emit('boot:ready', res || {});
      drawBar();
      loadMethods();
    }, function (err) {
      var heard = st.engine === 'error';
      st.engine = 'error';
      st.bootErr = err;
      if (!heard) bus.emit('boot:error', {message_zh: U.errorText(err), detail: U.errorDetail(err)});
      drawBar();
    });
  }

  function loadMethods() {
    return LCMS.api.methods().then(function (list) {
      st.methods = Array.isArray(list) ? list : [];
      var keep = U.storage.get(METHOD_KEY);
      var pick = st.methods.find(function (m) { return m.name === keep; }) || st.methods[0] || null;
      drawMethods();
      if (pick) selectMethod(pick.name);
      maybeAutorun();
    }, function (err) {
      showInlineError(els.method, '无法读取方法列表', err);
    });
  }

  function selectMethod(name) {
    var m = st.methods.find(function (x) { return x.name === name; });
    st.method = m || null;
    if (els.methodSel) els.methodSel.value = name;
    drawMethodInfo();
    if (!m) return Promise.resolve();
    U.storage.set(METHOD_KEY, m.name);
    st.settingsLoading = true;
    var token = st.methodToken = (st.methodToken || 0) + 1;   // a later choice wins over a slower answer
    if (LCMS.ui.settings) LCMS.ui.settings.clear('正在读取「' + (m.name || '') + '」的设置…');
    drawBar();
    return LCMS.api.settings(m.yaml).then(function (rows) {
      if (token !== st.methodToken) return;
      st.settingsLoading = false;
      if (LCMS.ui.settings) LCMS.ui.settings.render(rows);
      drawBar();
    }, function (err) {
      if (token !== st.methodToken) return;
      st.settingsLoading = false;
      if (LCMS.ui.settings) LCMS.ui.settings.render([]);
      showInlineError(document.getElementById('settings-root'), '无法读取该方法的设置', err);
      drawBar();
    });
  }

  // -------------------------------------------------------------- run file
  /** Read the chosen file (again) with the UV CSV, aliases and polarity chosen. The engine starts
   *  over on every opening: a result shown before is dropped (S.dropResults), so that nothing is
   *  exported from a result the engine no longer holds. `why` says what changed. Refused while
   *  processing runs (the inputs are disabled then). */
  function openFile(why) {
    if (!st.file) return Promise.resolve(null);
    if (!LCMS.api || !LCMS.api.openRun) return Promise.resolve(null);
    if (st.busy) return Promise.resolve(null);
    if (S.bundle) {
      S.dropResults((typeof why === 'string' && why ? why : '已重新读入数据文件') +
                    '：引擎已重新读入数据，原处理结果已清除，请重新处理。审阅记录保留。');
    }
    st.opening = true;
    st.openErr = null;
    drawInput();
    drawBar();
    var opts = {};
    if (st.uvFile) opts.uvCsv = st.uvFile;
    if (st.aliasText) opts.aliases = st.aliasText;
    if (st.polarity) opts.assumePolarity = st.polarity;
    var file = st.file;
    return LCMS.api.openRun(file, opts).then(function (info) {
      if (file !== st.file) return null;
      st.opening = false;
      S.runFile = file;
      var already = S.runInfo === info;
      S.setRun(info, file);
      if (!already) bus.emit('run:opened', {runInfo: info});
      drawInput();
      drawBar();
      return info;
    }, function (err) {
      if (file !== st.file) return null;
      st.opening = false;
      st.openErr = err;
      drawInput();
      drawBar();
      return null;
    });
  }

  // -------------------------------------------------------------- processing
  function canStart() {
    var why = [];
    if (st.engine !== 'ready') why.push(st.engine === 'error' ? '引擎启动失败' : '引擎尚未就绪');
    if (!st.file) why.push('未选择数据文件');
    else if (st.opening) why.push('正在读取数据文件');
    else if (!S.runInfo || st.openErr) why.push('数据文件未能读取');
    // run:closed: the restarted engine holds no run (the page still shows the one read before)
    else if (S.runClosed) why.push('需重新读入数据文件');
    if (!st.method) why.push('未选择方法');
    if (st.settingsLoading) why.push('正在读取设置');
    if (LCMS.ui.settings && LCMS.ui.settings.invalid().length) why.push('有设置值无效');
    if (st.busy) why.push('正在处理');
    return why;
  }

  function start() {
    if (canStart().length) return Promise.resolve(null);
    var setx = LCMS.ui.settings;
    // what the engine said of the settings last time no longer holds
    if (setx && setx.clearEngineErrors) setx.clearEngineErrors();
    var opts = Object.assign({methodYaml: st.method.yaml, overrides: setx ? setx.getOverrides() : {}},
                             setx ? setx.getRunOptions() : {});
    st.busy = true;
    st.err = null;
    st.started = Date.now();
    st.lastAt = st.started;
    st.lastText = '开始处理…';
    st.lastTextEn = '';   // a status of the page, not an engine text: no 原文 in the tooltip
    st.frac = null;
    st.fracApprox = false;
    st.emittedDone = false;
    st.emittedErr = false;
    timer = setInterval(drawProgress, 500);
    drawBar();
    drawInput();
    LCMS.ui.shell.setStatus('st-progress', '处理中…', 'busy');
    bus.emit('process:started', {method: st.method.name, overrides: opts.overrides});
    return LCMS.api.process(opts, onProgress).then(function (bundle) {
      finish();
      if (!bundle) throw {code: 'E_PY', message_zh: '处理没有返回结果'};
      var t = Date.now() - st.started;
      bundle._elapsed_ms = bundle._elapsed_ms || t;
      S.setBundle(bundle);
      if (!st.emittedDone) bus.emit('process:done', {bundle: bundle});
      var n = S.speciesText(bundle);
      LCMS.ui.shell.toast('处理完成：' + n + '，用时 ' + U.fmtTime(t), 'ok');
      st.lastText = '处理完成：' + n + '，用时 ' + U.fmtTime(t);
      st.lastTextEn = '';
      drawBar();
      drawInput();
      LCMS.ui.shell.show('results');
      return bundle;
    }).catch(function (err) {
      finish();
      st.err = err;
      if (err && err.code === 'E_CANCELLED') { st.lastText = '处理已取消'; st.lastTextEn = ''; }
      // settings the engine refused: each shown on its row (entries of a list on their own line)
      if (err && err.code === 'E_METHOD' && setx && setx.showEngineErrors) setx.showEngineErrors(err);
      if (!st.emittedErr) {
        bus.emit('process:error', {code: err && err.code, message_zh: U.errorText(err), detail: U.errorDetail(err),
                                   errors: err && err.detail && Array.isArray(err.detail.errors) ? err.detail.errors : null});
      }
      drawBar();
      drawInput();
      if (err && err.code === 'E_CANCELLED') {
        // the engine was restarted to cancel: it no longer holds an earlier result
        if (S.bundle) S.dropResults('处理已取消，处理引擎已重新启动：原处理结果已清除，请重新处理。审阅记录保留。');
        LCMS.ui.shell.toast('处理已取消', 'warn');
      }
      return null;
    });
  }
  function finish() {
    st.busy = false;
    clearInterval(timer);
    timer = null;
  }
  function cancel() {
    if (!st.busy || !LCMS.api.cancel) return;
    st.lastText = '正在取消…';
    st.lastTextEn = '';
    drawProgress();
    LCMS.api.cancel();
  }
  /** The engine's progress texts (English) in Chinese; an unknown text is shown as it is. */
  function progressZh(text) {
    var t = String(text || ''), m;
    if ((m = /^deconvolving region (\S+) \(([\d.]+)-([\d.]+) min\)/.exec(t))) return '正在反卷积区域 ' + m[1] + '（' + m[2] + '–' + m[3] + ' min）';
    if ((m = /^reading adduct evidence in region (\S+)/.exec(t))) return '正在读取区域 ' + m[1] + ' 的加合物证据';
    if (/^building the review views/.test(t)) return '正在准备审阅视图';
    return t;
  }
  LCMS.ui.process.progressZh = progressZh;

  function onProgress(p) {
    if (!p) return;
    if (typeof p === 'string') p = {text: p};
    st.lastAt = Date.now();
    if (p.text_zh || p.text) {
      st.lastText = p.text_zh || progressZh(p.text);
      st.lastTextEn = p.text || '';
    }
    if (p.n) st.frac = Math.max(0, Math.min(1, (p.i || 0) / p.n));
    else if (Array.isArray(p.rt) && S.runInfo && Array.isArray(S.runInfo.rt_range)) {
      // regions come in retention-time order: the start of the one being worked on says roughly
      // how far processing has come (shown as "约")
      var lo = S.runInfo.rt_range[0], hi = S.runInfo.rt_range[1];
      if (hi > lo) { st.frac = Math.max(st.frac || 0, Math.min(0.97, (p.rt[0] - lo) / (hi - lo))); st.fracApprox = true; }
    }
    if (p.stage) st.stage = p.stage;
    drawProgress();
  }

  // -------------------------------------------------------------- drawing
  function showInlineError(box, title, err) {
    if (!box) return;
    var detail = U.errorDetail(err);
    box.appendChild(h('div', {class: 'notice bad'}, h('strong', null, title + '：'), U.errorText(err),
      detail ? h('details', null, h('summary', {class: 'small'}, '详细信息（Details）'), h('pre', {class: 'mono small'}, detail)) : null));
  }

  function drawBar() {
    var bar = els.bar;
    if (!bar) return;
    U.clear(bar);
    var why = canStart();
    var go = h('button', {type: 'button', class: 'primary', id: 'btn-process', title: why.length ? why.join('；') : '开始处理（Ctrl+Enter）'}, '开始处理');
    go.disabled = why.length > 0;
    go.addEventListener('click', start);
    var stop = h('button', {type: 'button', id: 'btn-cancel', class: 'danger', title: '取消处理（处理引擎会重新启动）'}, '取消');
    stop.disabled = !st.busy;
    stop.addEventListener('click', cancel);
    var chips = h('span', {class: 'ready-list'},
      chip(st.engine === 'ready', st.engine === 'error', st.engine === 'ready' ? '引擎就绪' : st.engine === 'error' ? '引擎启动失败' : '引擎启动中' + bootFrac()),
      chip(!!(S.runInfo && st.file && !st.openErr && !st.opening && !S.runClosed), !!st.openErr || !!(S.runClosed && !st.opening),
           st.opening ? '正在读取数据' : st.file ? (st.openErr ? '数据读取失败' : S.runClosed ? '需重新读入数据' : '数据已读入') : '未选数据'),
      chip(!!st.method && !st.settingsLoading, false, st.method ? '方法：' + (st.method.title_zh || st.method.name) : '未选方法'));
    var prog = h('div', {class: 'prog', id: 'process-progress'});
    bar.appendChild(go);
    bar.appendChild(stop);
    bar.appendChild(prog);
    bar.appendChild(chips);
    drawProgress();
    if (st.engine === 'error' && st.bootErr) {
      var retry = h('button', {type: 'button', class: 'small'}, '重试启动');
      retry.addEventListener('click', boot);
      var box = h('div', {style: {flexBasis: '100%'}});
      showInlineError(box, '处理引擎启动失败', st.bootErr);
      box.firstChild.appendChild(retry);
      bar.appendChild(box);
    }
    if (st.err && !st.busy) {
      var eb = h('div', {style: {flexBasis: '100%'}});
      if (st.err.code === 'E_CANCELLED') eb.appendChild(h('div', {class: 'notice warn'}, '处理已取消。'));
      else {
        showInlineError(eb, '处理失败', st.err);
        if (st.err.code === 'E_POLARITY') eb.firstChild.appendChild(h('p', null, '请在左侧「未标极性的扫描按」中选择正离子或负离子后重新处理。'));
        if (st.err.code === 'E_MEM') eb.firstChild.appendChild(h('p', null, '请关闭其他标签页后重试，或用「分析时间窗」只处理一部分。'));
      }
      bar.appendChild(eb);
    }
  }
  function bootFrac() {
    var p = st.bootStage;
    return p && p.total ? ' ' + p.done + '/' + p.total : '';
  }
  function chip(ok, bad, text) {
    return h('span', {class: 'chip ' + (ok ? 'chip-ok' : bad ? 'chip-bad' : '')}, ok ? '✓ ' : bad ? '✗ ' : '… ', text);
  }

  // A hidden tab's timers run about once a minute: the processing goes on in the worker, and the
  // display catches up as soon as the page is shown again.
  document.addEventListener('visibilitychange', function () {
    if (document.visibilityState === 'visible' && st.busy) drawProgress();
  });

  function drawProgress() {
    var box = document.getElementById('process-progress');
    if (!box) return;
    U.clear(box);
    if (!st.busy && !st.lastText) {
      box.appendChild(h('div', {class: 'prog-text'}, '选好数据文件和方法后，点击「开始处理」。本页在后台时处理也会继续，但可能变慢；笔记本请接通电源。'));
      return;
    }
    var pb = h('div', {class: 'progress' + (st.busy && st.frac === null ? ' indet' : ''), role: 'progressbar',
                       'aria-valuemin': 0, 'aria-valuemax': 100, 'aria-valuenow': st.frac === null ? '' : Math.round(st.frac * 100)}, h('div'));
    if (st.frac !== null) pb.firstChild.style.width = (100 * st.frac).toFixed(1) + '%';
    if (!st.busy) pb.firstChild.style.width = st.err ? '0%' : '100%';
    box.appendChild(pb);
    var now = Date.now();
    var txt = st.busy
      ? '已用 ' + U.fmtTime(now - st.started) + (st.frac !== null ? ' · ' + (st.fracApprox ? '约 ' : '') + Math.round(st.frac * 100) + ' %' : '') +
        ' · 最近进度 ' + Math.round((now - st.lastAt) / 1000) + ' 秒前 · ' + st.lastText +
        (now - st.lastAt > 45000 ? '（一个区域可能要算几分钟，请稍候）' : '')
      : st.lastText;
    box.appendChild(h('div', {class: 'prog-text', id: 'process-progress-text',
                          title: st.lastText + (st.lastTextEn && st.lastTextEn !== st.lastText ? '\n原文：' + st.lastTextEn : '')}, txt));
    if (st.busy) LCMS.ui.shell.setStatus('st-progress', '处理中 ' + U.fmtTime(now - st.started) + ' · ' + st.lastText, 'busy');
  }

  var BUSY_TITLE = '处理期间不能更改输入（会使引擎重新读入数据）';
  // the "?" of an option: nothing on pages without the help panel (test harness pages)
  function helpBtn(id, label, opts) {
    var H = window.LCMS && window.LCMS.help;
    if (!H || typeof H.trigger !== 'function') return null;
    var o = opts || {};
    return H.trigger(id, {label: label, target: o.target || null, small: !!o.small});
  }
  // a file row; `id` is the file input's id and the help id of the row's "?"
  function filePick(label, accept, key, onPick, hint, id) {
    var inp = h('input', {type: 'file', accept: accept, id: id});
    var btn = h('button', {type: 'button', class: 'small', title: st.busy ? BUSY_TITLE : null}, st[key] ? '更换…' : '选择…');
    btn.disabled = st.busy;
    inp.disabled = st.busy;
    btn.addEventListener('click', function () { if (!st.busy) inp.click(); });
    inp.addEventListener('change', function () {
      var f = inp.files && inp.files[0];
      if (f && !st.busy) onPick(f);
      inp.value = '';
    });
    var rm = st[key] ? h('button', {type: 'button', class: 'small link'}, '移除') : null;
    if (rm) { rm.disabled = st.busy; rm.addEventListener('click', function () { if (!st.busy) onPick(null); }); }
    return h('div', {class: 'file-pick'}, h('span', {class: 'lbl'}, label), btn, inp,
      st[key] ? h('span', {class: 'fname', title: st[key].name}, st[key].name) : h('span', {class: 'hint'}, hint || '未选择'), rm,
      id ? helpBtn(id, label) : null);
  }

  function sizeText(b) {
    if (b === undefined || b === null) return '';
    if (b >= 1073741824) return U.fmt(b / 1073741824, '.2f') + ' GB';
    if (b >= 1048576) return U.fmt(b / 1048576, '.1f') + ' MB';
    return Math.max(1, Math.round(b / 1024)) + ' KB';
  }

  function drawInput() {
    var box = els.input;
    if (!box) return;
    U.clear(box);
    var main = h('input', {type: 'file', id: 'file-run', accept: '.mzML,.mzml,.mzMLb,.mzmlb,.xml,.h5'});
    main.disabled = st.busy;
    main.addEventListener('change', function () {
      var f = main.files && main.files[0];
      if (f) setRunFile(f);
      main.value = '';
    });
    var choose = h('button', {type: 'button', class: st.file ? '' : 'primary', id: 'btn-choose-run', title: st.busy ? BUSY_TITLE : null}, st.file ? '更换数据文件…' : '选择 mzML / mzMLb 文件…');
    choose.disabled = st.busy;
    choose.addEventListener('click', function () { if (!st.busy) main.click(); });
    var dz = h('div', {class: 'dropzone', id: 'dropzone'},
      choose, main, ' ',
      st.file ? h('span', null, h('strong', {class: 'fname'}, st.file.name), ' ', h('span', {class: 'muted'}, sizeText(st.file.size)))
        : h('span', null, '或把文件拖放到这里'),
      helpBtn('file-run', '数据文件'));
    dz.addEventListener('dragover', function (e) { e.preventDefault(); dz.classList.add('over'); });
    dz.addEventListener('dragleave', function () { dz.classList.remove('over'); });
    dz.addEventListener('drop', function (e) {
      e.preventDefault();
      dz.classList.remove('over');
      var f = e.dataTransfer && e.dataTransfer.files && e.dataTransfer.files[0];
      if (f && st.busy) { LCMS.ui.shell.toast('正在处理：处理结束或取消后再更换数据文件', 'warn'); return; }
      if (f) setRunFile(f);
    });
    box.appendChild(dz);
    if (st.busy) box.appendChild(h('p', {class: 'hint', id: 'input-locked'}, '正在处理：数据文件、UV 数据、名称别名和极性在处理结束（或取消）前不能更改。'));
    box.appendChild(h('p', {class: 'hint'}, '支持 mzML 和 mzMLb（gzip）。Thermo .raw、Waters .raw、Agilent .d 请先用 msconvert 转换（见「说明」）。'));

    box.appendChild(filePick('UV 数据（可选）', '.csv,.txt', 'uvFile', function (f) {
      st.uvFile = f; drawInput(); if (st.file) openFile(f ? '已更换 UV 数据' : '已移除另附的 UV 数据');
    }, '未选择：使用文件内的 UV 色谱（如有）', 'file-uv'));
    box.appendChild(filePick('名称别名（可选）', '.txt,.tsv,.csv', 'aliasFile', function (f) {
      st.aliasFile = f;
      if (!f) { st.aliasText = null; drawInput(); if (st.file) openFile('已移除名称别名'); return; }
      f.text().then(function (t) { st.aliasText = t; drawInput(); if (st.file) openFile('已更换名称别名'); });
    }, '每行「原文字=显示文字」；只在本页使用，不保存', 'file-alias'));

    var pol = h('select', {id: 'assume-polarity', title: st.busy ? BUSY_TITLE : null},
      h('option', {value: ''}, '按文件标注（默认）'), h('option', {value: 'positive'}, '正离子 positive'),
      h('option', {value: 'negative'}, '负离子 negative'));
    pol.value = st.polarity;
    pol.disabled = st.busy;
    pol.addEventListener('change', function () {
      if (st.busy) { pol.value = st.polarity; return; }
      st.polarity = pol.value;
      if (st.file) openFile('已更改未标极性扫描的解读');
    });
    box.appendChild(h('div', {class: 'file-pick'}, h('span', {class: 'lbl'}, '未标极性的扫描按'), pol,
      helpBtn('assume-polarity', '未标极性的扫描按')));
    drawRunInfo();
  }

  function setRunFile(f) {
    if (st.busy) return;
    st.file = f;
    openFile('已重新读入数据文件');
  }

  function drawRunInfo() {
    var box = document.getElementById('run-info');
    if (!box) return;
    U.clear(box);
    if (st.opening) { box.appendChild(h('p', {class: 'muted'}, '正在读取数据文件…')); return; }
    if (st.openErr) {
      showInlineError(box, '数据文件无法读取', st.openErr);
      if (st.openErr.code === 'E_POLARITY') box.lastChild.appendChild(h('p', null, '请在上方「未标极性的扫描按」中选择正离子或负离子。'));
      return;
    }
    var r = S.runInfo;
    if (!r || !st.file) return;
    if (S.runClosed) {
      // the engine was restarted and could not open the run again: the information below is the
      // one read before; processing needs the file read in again
      var again = h('button', {type: 'button', class: 'small primary', id: 'btn-run-reopen', title: '再次读入已选择的文件：' + (st.file.name || '')}, '重新读入数据文件');
      again.addEventListener('click', function () { openFile('处理引擎重新启动后重新读入数据'); });
      box.appendChild(h('div', {class: 'notice warn', id: 'run-closed-note'},
        '处理引擎重新启动后未能重新打开这个数据文件。下面是先前读入时的信息；处理前请重新读入。 ', again));
    }
    var pol = (r.polarities || []).map(function (p) { return p > 0 ? '正' : '负'; }).join(' / ') || '—';
    var dl = h('dl', {class: 'kv'},
      h('dt', null, '名称'), h('dd', null, r.name || '—'),
      h('dt', null, '扫描'), h('dd', null, (r.n_scans || 0) + ' 次 · MS 级别 ' + (r.ms_levels || []).join(', ') + ' · 极性 ' + pol),
      h('dt', null, '保留时间'), h('dd', {class: 'num'}, U.fmt((r.rt_range || [])[0], '.2f') + ' – ' + U.fmt((r.rt_range || [])[1], '.2f') + ' min'),
      h('dt', null, 'm/z 范围'), h('dd', {class: 'num'}, U.fmt((r.mz_range || [])[0], '.1f') + ' – ' + U.fmt((r.mz_range || [])[1], '.1f')),
      h('dt', null, '色谱'), h('dd', null, (r.chromatograms || []).map(function (c) { return c.name || c.key; }).join('、') || '—'),
      r.waters_functions && r.waters_functions.length ? h('dt', null, 'Waters 功能') : null,
      r.waters_functions && r.waters_functions.length ? h('dd', null, r.waters_functions.map(function (w) { return typeof w === 'object' ? JSON.stringify(w) : w; }).join('、')) : null,
      h('dt', null, '估计内存'), h('dd', null, r.estimated_mb ? (r.estimated_mb >= 1024 ? U.fmt(r.estimated_mb / 1024, '.2f') + ' GB' : Math.round(r.estimated_mb) + ' MB') : '—'));
    box.appendChild(h('div', {class: 'runinfo', id: 'run-info-card'}, dl));
    if (r.estimated_mb && r.estimated_mb > 3000) {
      box.appendChild(h('div', {class: 'notice bad'}, '这份数据估计需要约 ' + U.fmt(r.estimated_mb / 1024, '.1f') + ' GB 内存，超过浏览器单个引擎约 3 GB 的上限，可能无法处理。可在设置中用「分析时间窗」只处理一部分。'));
    } else if (r.estimated_mb && r.estimated_mb > 1500) {
      box.appendChild(h('div', {class: 'notice warn'}, '这份数据较大（估计 ' + U.fmt(r.estimated_mb / 1024, '.1f') + ' GB）。处理期间请关闭其他大标签页。'));
    }
    (r.notes_zh || []).forEach(function (n) { box.appendChild(h('div', {class: 'notice info'}, n)); });
    box.appendChild(h('p', {class: 'hint'}, '原始数据已读入：可以在「自由浏览」中查看色谱和质谱（处理期间也可以）。'));
  }

  function drawMethods() {
    var box = els.method;
    if (!box) return;
    U.clear(box);
    if (!st.methods.length) {
      box.appendChild(h('p', {class: 'hint'}, st.engine === 'ready' ? '没有可用的方法。' : '引擎启动后列出方法…'));
      return;
    }
    var sel = h('select', {id: 'method-select', 'aria-label': '方法'});
    st.methods.forEach(function (m) {
      sel.appendChild(h('option', {value: m.name}, (m.title_zh || m.title || m.name) + '（' + m.name + '）'));
    });
    sel.addEventListener('change', function () { selectMethod(sel.value); });
    els.methodSel = sel;
    box.appendChild(h('div', {class: 'field'}, h('span', {class: 'lbl'}, '方法'), sel, helpBtn('method-select', '方法')));
    box.appendChild(h('div', {id: 'method-info'}));
    if (st.method) sel.value = st.method.name;
  }
  function drawMethodInfo() {
    var box = document.getElementById('method-info');
    if (!box) return;
    U.clear(box);
    var m = st.method;
    if (!m) return;
    if (m.title && m.title_zh && m.title !== m.title_zh) box.appendChild(h('p', {class: 'hint'}, m.title));
    var pre = h('pre', {class: 'mono small', style: {maxHeight: '260px', overflow: 'auto', background: 'var(--panel)', padding: '6px'}}, m.yaml || '');
    box.appendChild(h('details', null, h('summary', {class: 'small'}, '查看方法文件（YAML）'), pre));
  }

  bus.on('settings:changed', function () { drawBar(); });
  bus.on('run:opened', function () { drawRunInfo(); drawBar(); });
  // the engine holds no run: 开始处理 waits for the file to be read in again
  bus.on('run:closed', function () { drawRunInfo(); drawBar(); });
  // a result cleared (data read in again, engine restarted): '处理完成：…' no longer holds
  bus.on('results:cleared', function () {
    if (st.busy || st.err || !st.lastText) return;
    st.lastText = '';
    st.lastTextEn = '';
    drawProgress();
  });

  // ?mock=1&autorun=1: open a stand-in file and process it at once (development and tests)
  var autorunDone = false;
  function maybeAutorun() {
    if (autorunDone || !LCMS.mock || !/[?&]autorun=1(?:&|$)/.test(location.search)) return;
    autorunDone = true;
    st.file = new File(['mock'], 'demo_run.mzML', {type: 'application/xml'});
    openFile().then(function () {
      var wait = function () {
        if (st.settingsLoading) return setTimeout(wait, 50);
        start();
      };
      wait();
    });
  }

  function init() {
    els.bar = document.getElementById('process-bar');
    els.input = document.getElementById('process-input');
    els.method = document.getElementById('process-method');
    drawBar();
    drawInput();
    drawMethods();
    document.addEventListener('keydown', function (e) {
      if ((e.ctrlKey || e.metaKey) && e.key === 'Enter' && LCMS.ui.shell.current === 'process') {
        e.preventDefault();
        start();
      }
    });
    boot();
  }
})();
