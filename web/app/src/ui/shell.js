/* lcmsdeconv web page: the frame. Tabs, status bar, toasts, engine notices and the error dialog,
 * deep links (#review, #doc:page#anchor), global shortcuts; starts the page modules once the
 * document is parsed.
 *
 * The 二维图 tab mounts LCMS.ui.heatmap.mountPage(#heatmap-root) on its first visit;
 * 'heatmap:show' {species_id?, kind?} switches to it (and zooms to the species), 'viewer:goto'
 * switches to 自由浏览. Engine notices (#notices): engine:stalled (继续等待 / 取消) until
 * engine:resumed or the call ends; run:closed and results:dropped (what was lost, that the
 * review is kept, and the way back).
 * The option help panel (ui/helppanel.js, LCMS.help) closes on Esc from the page only where Esc
 * means nothing else (below); its documentation links open here like any a[data-doc]. */
(function () {
  'use strict';

  var LCMS = window.LCMS;
  var U = LCMS.ui.util, bus = LCMS.bus, S = LCMS.store, h = U.h;

  var TABS = [
    {name: 'process', zh: '处理'},
    {name: 'results', zh: '结果'},
    {name: 'review', zh: '审阅'},
    {name: 'viewer', zh: '自由浏览'},
    {name: 'heatmap', zh: '二维图'},
    {name: 'export', zh: '报告与导出'},
    {name: 'compare', zh: '结果对比'},
    {name: 'docs', zh: '说明'}
  ];
  var shell = LCMS.ui.shell = {current: null, engine: 'idle', tabs: TABS};

  // ------------------------------------------------------------------ tabs
  function switchTo(name) {
    if (!TABS.some(function (t) { return t.name === name; })) return false;
    shell.current = name;
    TABS.forEach(function (t) {
      var tab = document.getElementById('tab-' + t.name);
      var pane = document.getElementById('pane-' + t.name);
      var on = t.name === name;
      if (tab) {
        tab.setAttribute('aria-selected', on ? 'true' : 'false');
        tab.tabIndex = on ? 0 : -1;
        tab.classList.toggle('active', on);
      }
      if (pane) pane.hidden = !on;
    });
    document.body.dataset.tab = name;
    if (!/^#doc:/.test(location.hash) && location.hash !== '#' + name) {
      try { history.replaceState(null, '', '#' + name); } catch (err) { /* file:// may refuse */ }
    }
    return true;
  }
  /** Show a tab; every module hears it as 'tab:show' {name}. */
  shell.show = function (name, extra) {
    bus.emit('tab:show', Object.assign({name: name}, extra || {}));
  };
  // registered at load time, so the tab is visible before later listeners (plots) run
  bus.on('tab:show', function (p) { if (p && p.name && p.name !== shell.current) switchTo(p.name); });
  bus.on('viewer:goto', function () { if (shell.current !== 'viewer') shell.show('viewer'); });

  // ------------------------------------------------------------------ 二维图
  // The map is made on the first visit of its tab (it reads the store and listens to the bus from
  // then on); the pane is visible by then, so it takes its size at once.
  var heatmap = shell.heatmap = {inst: null};
  function mountHeatmap() {
    if (heatmap.inst) return heatmap.inst;
    var el = document.getElementById('heatmap-root');
    var mod = LCMS.ui.heatmap;
    if (!el) return null;
    if (!mod || typeof mod.mountPage !== 'function') {
      if (!el.firstChild) {
        el.appendChild(h('div', {class: 'empty'}, '二维图模块未加载（src/ui/heatmap.js）。请确认文件夹已完整解压。'));
      }
      return null;
    }
    try {
      heatmap.inst = mod.mountPage(el);
    } catch (err) {
      console.error('heatmap', err);
      shell.showError('二维图无法显示', {message_zh: '二维图无法显示：' + U.errorText(err), detail: err && err.stack});
    }
    return heatmap.inst;
  }
  shell.mountHeatmap = mountHeatmap;
  bus.on('tab:show', function (p) { if (p && p.name === 'heatmap') mountHeatmap(); });
  // 「在二维图中查看」 (review panel) and other callers: the tab, zoomed to the species. A map made
  // just now has not heard this event (it listens from its mount on), so it is told here.
  // Keyboard focus follows into the map (the plot area, else its first control, else the tab):
  // the button that asked for it is in a pane that is hidden now.
  bus.on('heatmap:show', function (p) {
    var fresh = !heatmap.inst;
    var pane = document.getElementById('pane-heatmap');
    var ae = document.activeElement;
    var dlg = document.getElementById('error-dialog');
    var outside = !(dlg && dlg.open) && (!ae || ae === document.body || !(pane && pane.contains(ae)));
    if (shell.current !== 'heatmap') shell.show('heatmap'); else mountHeatmap();
    if (fresh && heatmap.inst && typeof heatmap.inst.focus === 'function') heatmap.inst.focus(p || {});
    if (outside && shell.current === 'heatmap') focusMap();
  });
  function focusMap() {
    var root = document.getElementById('heatmap-root');
    var t = root && (root.querySelector('.hm-plot[tabindex]') ||
                     root.querySelector('select, button:not([disabled]), input:not([disabled]), [tabindex="0"]'));
    if (!t) t = document.getElementById('tab-heatmap');
    if (t) t.focus({preventScroll: true});
  }

  function buildTabs() {
    var nav = document.getElementById('tabs');
    if (!nav) return;
    U.clear(nav);
    TABS.forEach(function (t, i) {
      var b = h('button', {type: 'button', role: 'tab', id: 'tab-' + t.name, class: 'tab',
                           'aria-controls': 'pane-' + t.name, 'aria-selected': 'false',
                           title: t.zh + '（Alt+' + (i + 1) + '）', dataset: {tab: t.name}}, t.zh);
      b.addEventListener('click', function () { shell.show(t.name); });
      nav.appendChild(b);
    });
    nav.addEventListener('keydown', function (e) {
      if (e.key !== 'ArrowRight' && e.key !== 'ArrowLeft') return;
      var i = TABS.findIndex(function (t) { return t.name === shell.current; });
      i = (i + (e.key === 'ArrowRight' ? 1 : TABS.length - 1)) % TABS.length;
      shell.show(TABS[i].name);
      document.getElementById('tab-' + TABS[i].name).focus();
      e.preventDefault();
    });
  }

  // ------------------------------------------------------------------ notices and errors
  // at most TOAST_MAX at a time, the oldest going first, so that a run of notices (a pin made
  // eight times by the key P) does not pile up over the plots; the same text again renews the one
  // shown instead of standing twice
  var TOAST_MAX = 3;
  shell.toast = function (text, kind, ms) {
    var box = document.getElementById('toasts');
    if (!box) return;
    Array.from(box.children).forEach(function (o) {
      if (o.textContent === String(text) && o.parentNode) o.parentNode.removeChild(o);
    });
    var el = h('div', {class: 'toast ' + (kind || 'info'), role: 'status'}, text);
    box.appendChild(el);
    while (box.children.length > TOAST_MAX) box.removeChild(box.firstChild);
    setTimeout(function () { el.classList.add('leaving'); }, (ms || 4000) - 300);
    setTimeout(function () { if (el.parentNode) el.parentNode.removeChild(el); }, ms || 4000);
  };
  LCMS.ui.toast = shell.toast;

  /** A modal error dialog: the Chinese message, and the code, English text and details below. */
  shell.showError = function (title, err) {
    var dlg = document.getElementById('error-dialog');
    if (!dlg) { console.error(title, err); return; }
    U.clear(dlg);
    var detail = U.errorDetail(err);
    var close = h('button', {type: 'button', class: 'primary'}, '关闭');
    dlg.appendChild(h('div', {class: 'dialog-body'},
      h('h3', null, title || '出错了'),
      h('p', {class: 'error-text'}, U.errorText(err)),
      detail ? h('details', null, h('summary', null, '详细信息（Details）'), h('pre', null, detail)) : null,
      err && err.doc ? h('p', {class: 'muted small'}, h('a', {href: '#doc:' + err.doc, dataset: {doc: err.doc}}, err.doc_label_zh || '查看说明'), '。') : null,
      err && err.code && !err.doc ? h('p', {class: 'muted small'}, '可在「说明」中查找错误代码 ', h('a', {href: '#doc:troubleshooting#' + String(err.code).toLowerCase(), dataset: {doc: 'troubleshooting#' + String(err.code).toLowerCase()}}, err.code), '。') : null,
      h('div', {class: 'dialog-actions'}, close)));
    close.addEventListener('click', function () { dlg.close ? dlg.close() : dlg.removeAttribute('open'); });
    // a documentation link in the dialog closes it on the way
    Array.from(dlg.querySelectorAll('a[data-doc]')).forEach(function (a) {
      a.addEventListener('click', function () { if (dlg.open && dlg.close) dlg.close(); });
    });
    if (dlg.showModal) { if (!dlg.open) dlg.showModal(); } else dlg.setAttribute('open', '');
    close.focus();
  };
  LCMS.ui.showError = shell.showError;

  /** A small yes/no question in the page's own dialog; resolves true or false. */
  shell.ask = function (title, text, yes, no) {
    return new Promise(function (resolve) {
      var dlg = document.getElementById('error-dialog');
      U.clear(dlg);
      var by = h('button', {type: 'button', class: 'primary'}, yes || '确定');
      var bn = h('button', {type: 'button'}, no || '取消');
      dlg.appendChild(h('div', {class: 'dialog-body'}, h('h3', null, title), h('p', null, text),
        h('div', {class: 'dialog-actions'}, bn, by)));
      function done(v) { dlg.close(); resolve(v); }
      by.addEventListener('click', function () { done(true); });
      bn.addEventListener('click', function () { done(false); });
      dlg.addEventListener('cancel', function onc() { dlg.removeEventListener('cancel', onc); resolve(false); });
      dlg.showModal();
      by.focus();
    });
  };

  // ------------------------------------------------------------------ engine notices
  // A band under the top bar (#notices), one line per kind ('stall', 'closed', 'dropped'), with
  // its own buttons; the same kind replaces its line. Calm colours: info for a quiet engine,
  // warn for what was lost.
  /** Show a notice: {kind: 'info'|'warn'|'bad', text, sub?, detail?, doc?: {href, label},
   *  actions: [{label, id?, primary?, title?, onClick}], closable?}. Returns its element. */
  shell.notice = function (key, o) {
    var box = document.getElementById('notices');
    o = o || {};
    shell.clearNotice(key);
    if (!box) return null;
    var el = h('div', {class: 'engine-notice notice ' + (o.kind || 'info'), id: 'notice-' + key,
                       role: o.kind === 'info' ? 'status' : 'alert', dataset: {notice: key}});
    var body = h('div', {class: 'en-body'}, h('div', {class: 'en-text'}, o.text || ''),
      o.sub ? h('div', {class: 'en-sub small'}, o.sub) : null,
      o.detail ? h('details', {class: 'small'}, h('summary', null, '详细信息（Details）'), h('pre', {class: 'mono'}, o.detail)) : null);
    if (o.doc) body.appendChild(h('div', {class: 'small'}, h('a', {href: '#doc:' + o.doc.href, dataset: {doc: o.doc.href}}, o.doc.label)));
    var acts = h('div', {class: 'en-actions'});
    (o.actions || []).forEach(function (a) {
      var b = h('button', {type: 'button', class: 'small' + (a.primary ? ' primary' : ''), id: a.id || null, title: a.title || null}, a.label);
      b.addEventListener('click', function () { a.onClick(b); });
      acts.appendChild(b);
    });
    if (o.closable !== false) {
      var x = h('button', {type: 'button', class: 'small link en-close', title: '关闭这条提示', 'aria-label': '关闭这条提示'}, '×');
      x.addEventListener('click', function () { shell.clearNotice(key); });
      acts.appendChild(x);
    }
    el.appendChild(body);
    el.appendChild(acts);
    box.appendChild(el);
    return el;
  };
  shell.clearNotice = function (key) {
    var el = document.getElementById('notice-' + key);
    if (el && el.parentNode) el.parentNode.removeChild(el);
  };

  function progressZh(text) {
    var P = LCMS.ui.process;
    return P && typeof P.progressZh === 'function' ? P.progressZh(text) : text;
  }
  /** Stop what the engine does: processing through the 处理 page's own cancel; any other call
   *  (an export, a start) by restarting the engine, which then no longer holds the result. */
  function cancelEngine() {
    var P = LCMS.ui.process;
    if (P && P.busy && typeof P.cancel === 'function') { P.cancel(); return; }
    if (!LCMS.api || typeof LCMS.api.cancel !== 'function') return;
    var had = !!S.bundle;
    LCMS.api.cancel();
    if (had) S.dropResults('已取消，处理引擎已重新启动：原处理结果已清除，请重新处理。' + (S.KEPT_ZH || ''));
  }

  // the engine has said nothing for a long time (bridge.js counts only while the page is shown)
  var OP_ZH = {process: '处理', open_run: '读取数据文件', boot: '启动', export: '导出', final_results: '计算最终结果',
               target: '计算样品信息', match_target: '比对样品信息', settings: '读取设置', methods: '读取方法',
               target_rows: '解析粘贴的序列表', target_library: '读取修饰库'};
  bus.on('engine:stalled', function (p) {
    p = p || {};
    var min = Math.max(1, Math.round((p.counted_ms || p.quiet_ms || 0) / 60000));
    var last = p.last_text ? progressZh(p.last_text) : '';
    shell.notice('stall', {
      kind: 'info',
      text: p.message_zh || ('处理引擎已有约 ' + min + ' 分钟没有回应，可能已停止响应。可以继续等待，或取消后重新开始。'),
      sub: [(p.op ? '正在进行：' + (OP_ZH[p.op] || p.op) : ''),
            (last ? '最后的进度：' + last + (last !== p.last_text ? '（' + p.last_text + '）' : '') : ''),
            '大文件的个别步骤可能需要很长时间；页面在后台时不计时。'].filter(Boolean).join(' · '),
      closable: false,
      actions: [
        {label: '继续等待', id: 'notice-stall-wait', primary: true, title: '从现在起重新计时；若仍长时间没有回应，会再次提示',
         onClick: function () {
           if (LCMS.api && typeof LCMS.api.keepWaiting === 'function') LCMS.api.keepWaiting();
           shell.clearNotice('stall');
         }},
        {label: '取消', id: 'notice-stall-cancel', title: '停止当前操作（处理引擎会重新启动；审阅记录保留）',
         onClick: function () { shell.clearNotice('stall'); cancelEngine(); }}
      ]
    });
  });
  bus.on('engine:resumed', function () {
    if (!document.getElementById('notice-stall')) return;
    shell.clearNotice('stall');
    shell.toast('处理引擎已恢复响应', 'ok', 3000);
  });
  ['process:done', 'process:error', 'boot:ready', 'boot:error', 'results:dropped', 'run:closed'].forEach(function (n) {
    bus.on(n, function () { shell.clearNotice('stall'); });
  });

  // results:dropped: the engine restarted after running out of memory (or a failure of Pyodide)
  bus.on('results:dropped', function (p) {
    p = p || {};
    var mem = p.code === 'E_MEM' || p.reason === 'E_MEM';
    shell.notice('dropped', {
      kind: 'warn',
      text: (p.message_zh || (mem ? '内存不足，处理引擎已重新启动。之前的处理结果已清除。' : '处理引擎发生严重错误，已重新启动。之前的处理结果已清除。')) +
            ' ' + (S.KEPT_ZH || ''),
      doc: mem ? {href: 'troubleshooting#e_mem', label: '内存不足时怎么办'} : {href: 'troubleshooting#e_py', label: '关于内部错误'},
      actions: [{label: '去「处理」页', id: 'notice-dropped-process', onClick: function () { shell.show('process'); }}]
    });
  });
  // run:closed: the restarted engine could not open the run again. When the same restart came
  // from running out of memory (or a failure of Pyodide), this notice replaces the results:dropped
  // one and keeps its reason and its documentation link first (S.runClosed.cause, set by the store).
  bus.on('run:closed', function (p) {
    p = p || {};
    shell.clearNotice('dropped');
    var cause = S.runClosed && S.runClosed.cause;
    var lead = '';
    if (cause) {
      var d = S.dropped || {};
      lead = (d.message_zh || (cause === 'E_MEM' ? '内存不足，处理引擎已重新启动。之前的处理结果已清除。'
                                                  : '处理引擎发生严重错误，已重新启动。之前的处理结果已清除。')) +
             ' 重新启动后数据文件也未能重新打开，请重新选择文件。';
    }
    var P = LCMS.ui.process;
    var file = P && P.state && P.state.file;
    var acts = [];
    if (file && typeof P.openFile === 'function') {
      acts.push({label: '重新读入数据文件', id: 'notice-closed-reopen', primary: true, title: '再次读入已选择的文件：' + (file.name || ''),
                 onClick: function (b) {
                   b.disabled = true;
                   P.openFile('处理引擎重新启动后重新读入数据').then(function (info) {
                     if (info) shell.clearNotice('closed'); else b.disabled = false;
                   }, function () { b.disabled = false; });
                 }});
    }
    acts.push({label: '去「处理」页', id: 'notice-closed-process', onClick: function () { shell.show('process'); }});
    shell.notice('closed', {
      kind: 'warn',
      text: (lead || p.message_zh || '处理引擎已重新启动，但数据文件未能重新打开，请重新选择文件。') +
            '「自由浏览」和「二维图」仍可查看已读入的数据；处理需要先重新读入文件。' + (S.KEPT_ZH || ''),
      detail: p.detail ? String(p.detail) : '',
      doc: cause === 'E_MEM' ? {href: 'troubleshooting#e_mem', label: '内存不足时怎么办'}
        : cause === 'fatal' ? {href: 'troubleshooting#e_py', label: '关于内部错误'} : null,
      actions: acts
    });
    setStatus('st-run', '数据：需重新读入', 'warn', '处理引擎中已没有打开的数据文件（' + (cause || p.after || 'restart') + '）');
    updateRunChip();
  });
  bus.on('run:opened', function () { shell.clearNotice('closed'); shell.clearNotice('dropped'); });
  bus.on('process:done', function () { shell.clearNotice('dropped'); });

  // boot:warning (the assets could not be checked, the raw-data view was not updated, ...): a
  // toast, unless it is the first half of run:closed (always emitted right after it)
  var pendingWarning = null;
  bus.on('boot:warning', function (p) {
    pendingWarning = p || {};
    var mine = pendingWarning;
    setTimeout(function () {
      if (pendingWarning !== mine) return;
      pendingWarning = null;
      shell.toast(mine.message_zh || '处理引擎给出了一条警告', 'warn', 8000);
    }, 0);
  });
  bus.on('run:closed', function () { pendingWarning = null; });

  // ------------------------------------------------------------------ status bar
  function setStatus(id, text, kind, title) {
    var el = document.getElementById(id);
    if (!el) return;
    el.textContent = text;
    el.className = 'st' + (kind ? ' st-' + kind : '');
    if (title) el.title = title; else el.removeAttribute('title');
  }
  shell.setStatus = setStatus;

  bus.on('boot:progress', function (p) {
    shell.engine = 'booting';
    var frac = p && p.total ? ' ' + p.done + '/' + p.total : '';
    setStatus('st-engine', '引擎：正在启动' + frac + (p && p.stage ? '（' + p.stage + '）' : ''), 'busy');
  });
  bus.on('boot:ready', function (p) {
    shell.engine = 'ready';
    var v = (p && p.versions) || {};
    var title = Object.keys(v).map(function (k) { return k + ' ' + v[k]; }).join('\n');
    setStatus('st-engine', '引擎：就绪' + (v.lcmsdeconv ? '（lcmsdeconv ' + v.lcmsdeconv + '）' : ''), 'ok', title);
  });
  bus.on('boot:error', function (p) {
    shell.engine = 'error';
    setStatus('st-engine', '引擎：启动失败', 'bad', (p && (p.message_zh + '\n' + (p.detail || ''))) || '');
  });
  bus.on('run:opened', function (p) {
    var r = p && p.runInfo;
    if (!r) return;
    setStatus('st-run', '数据：' + (r.name || r.file || '') + ' · ' + (r.n_scans || 0) + ' 次扫描', null,
              'RT ' + U.fmt((r.rt_range || [])[0], '.2f') + '–' + U.fmt((r.rt_range || [])[1], '.2f') + ' min');
    updateMemory();
    updateRunChip();
  });
  bus.on('process:done', function (p) {
    var b = p && p.bundle;
    setStatus('st-progress', '处理完成：' + S.speciesText(b || {species: {}}), 'ok');
    updateRunChip();
    updateMemory();
  });
  bus.on('results:cleared', function (p) {
    setStatus('st-progress', '需重新处理（原结果已清除）', 'warn', (p && p.reason_zh) || '');
    updateRunChip();
  });
  bus.on('process:error', function (p) {
    setStatus('st-progress', p && p.code === 'E_CANCELLED' ? '处理已取消' : '处理失败：' + U.errorText(p), p && p.code === 'E_CANCELLED' ? 'warn' : 'bad');
  });

  function updateMemory() {
    var parts = [];
    var r = S.runInfo;
    if (r && r.estimated_mb) parts.push('估计内存 ' + (r.estimated_mb >= 1024 ? U.fmt(r.estimated_mb / 1024, '.1f') + ' GB' : Math.round(r.estimated_mb) + ' MB'));
    var pm = window.performance && performance.memory;
    if (pm && pm.usedJSHeapSize) parts.push('页面 ' + Math.round(pm.usedJSHeapSize / 1048576) + ' MB');
    setStatus('st-mem', parts.join(' · '), null,
              '估计内存是处理这份数据所需的浏览器内存（不含页面本身）。处理期间请关闭其他大标签页，并保持本页在前台。');
  }
  shell.updateMemory = updateMemory;

  function updateStorageStatus() {
    if (U.storage.ok === false) {
      setStatus('st-store', '浏览器存储不可用：审阅不会自动保存，请手动保存审阅文件', 'bad',
                '原因 reason: ' + U.storage.reason);
    } else {
      setStatus('st-store', '审阅草稿自动保存在本机浏览器', null,
                '每次修改后自动保存到本浏览器（按数据指纹区分），再次打开同一数据时恢复。正式记录请用「保存审阅文件」。');
    }
  }
  bus.on('storage:status', updateStorageStatus);

  function updateRunChip() {
    var chip = document.getElementById('run-chip');
    if (!chip) return;
    var r = S.runInfo;
    chip.textContent = r ? (r.name || r.file) + (S.runClosed ? ' · 需重新读入' : S.bundle ? ' · ' + S.speciesText(S.bundle, true) : S.stale ? ' · 需重新处理' : ' · 未处理') : '未打开数据';
    chip.title = r ? (S.runClosed ? S.runClosed.message_zh
      : S.bundle ? '方法：' + ((S.bundle.method && S.bundle.method.name) || '—') + '\n' + S.speciesText(S.bundle)
      : S.stale ? S.stale.reason_zh : '') : '';
  }
  function updateSaveState() {
    var el = document.getElementById('save-state');
    if (!el) return;
    var n = Object.keys(S.review.decisions).length + S.review.notes.length;
    if (!S.runInfo) { el.textContent = ''; el.className = 'chip'; return; }
    if (S.dirty) {
      el.textContent = '● 审阅未保存到文件';
      el.className = 'chip chip-warn';
      el.title = U.storage.ok === false ? '浏览器存储不可用，请用 Ctrl+S 保存审阅文件' : '草稿已自动保存在本机浏览器；Ctrl+S 保存审阅文件';
    } else if (S.savedAt) {
      el.textContent = '审阅已保存 ' + U.clock(S.savedAt);
      el.className = 'chip chip-ok';
      el.title = '';
    } else {
      el.textContent = n ? '审阅草稿（本机）' : '尚无审阅记录';
      el.className = 'chip';
      el.title = '';
    }
  }
  bus.on('review:changed', updateSaveState);
  bus.on('review:saved', updateSaveState);
  bus.on('review:changed', function (p) {
    if (p && p.restored && S.restored) {
      shell.toast('已恢复本机保存的审阅草稿：' + S.restored.count + ' 条结论、' + S.restored.notes + ' 条标注' +
                  (S.restored.pins ? '、' + S.restored.pins + ' 张对比谱图' : '') +
                  (S.restored.pinsDropped ? '；' + S.restored.pinsDropped + ' 条对比谱图的定义无效，已忽略' : ''),
                  S.restored.pinsDropped ? 'warn' : 'ok', 6000);
    }
  });
  // after a new processing: review entries follow their species by mass and retention time
  bus.on('review:rematched', function (rm) {
    if (!rm || rm.seen) return;
    rm.seen = true;
    if (rm.unmatched) {
      shell.toast(rm.unmatched + ' 项审阅结论或标注未能对应到本次结果中的物种，已单独保留（见「结果」页）', 'warn', 8000);
    } else if (rm.moved && rm.moved.length) {
      shell.toast(rm.moved.length + ' 项审阅结论或标注已按质量和保留时间对应到新的物种编号', 'ok', 6000);
    }
  });

  // ------------------------------------------------------------------ deep links
  function routeHash() {
    var hsh = decodeURIComponent(location.hash || '');
    if (/^#doc:/.test(hsh)) {
      if (LCMS.ui.docs && LCMS.ui.docs.open) LCMS.ui.docs.open(hsh.slice(5));
      else shell.show('docs');
      return true;
    }
    var name = hsh.replace(/^#/, '');
    if (TABS.some(function (t) { return t.name === name; })) { shell.show(name); return true; }
    return false;
  }
  window.addEventListener('hashchange', routeHash);
  // links written as <a data-doc="page#anchor"> open the documentation in place
  document.addEventListener('click', function (e) {
    var a = e.target && e.target.closest ? e.target.closest('a[data-doc]') : null;
    if (!a) return;
    e.preventDefault();
    if (LCMS.ui.docs && LCMS.ui.docs.open) LCMS.ui.docs.open(a.dataset.doc);
  });

  // ------------------------------------------------------------------ shortcuts
  // Esc and the option help panel: the panel handles Esc pressed inside it. From the page, Esc
  // closes it only where Esc means nothing else: not with the error dialog open (the dialog
  // closes first), not when a control took it (defaultPrevented: a plot's menu or note prompt),
  // and, while the panel is docked, only from a "?" button or with the focus nowhere (a field,
  // a plot or the 2D map keep their own Esc). Over the page the rest is inert: Esc closes it.
  // From a "?" the focus stays on that "?" (it need not be the one that opened the panel).
  function helpEsc(e) {
    var H = LCMS.help;
    if (e.key !== 'Escape' || e.ctrlKey || e.altKey || e.metaKey || e.defaultPrevented || e.isComposing) return false;
    if (!H || typeof H.isOpen !== 'function' || !H.isOpen()) return false;
    if (document.querySelector('dialog[open]')) return false;
    var t = e.target;
    var onQ = !!(t && t.closest && t.closest('[data-help]'));
    if (!onQ && t && t !== document.body && t !== document.documentElement && H.docked()) return false;
    e.preventDefault();
    H.close({restoreFocus: !onQ});
    return true;
  }
  document.addEventListener('keydown', function (e) {
    if (helpEsc(e)) return;
    if (e.altKey && !e.ctrlKey && !e.metaKey && /^Digit[1-9]$/.test(e.code) && Number(e.code.slice(5)) <= TABS.length) {
      shell.show(TABS[Number(e.code.slice(5)) - 1].name);
      e.preventDefault();
      return;
    }
    if ((e.ctrlKey || e.metaKey) && !e.altKey && (e.key === 's' || e.key === 'S')) {
      e.preventDefault();
      if (LCMS.ui.exporter && LCMS.ui.exporter.saveReview) LCMS.ui.exporter.saveReview();
      return;
    }
    // N on the free viewer: a note at the cursor of the plot (the plot code asks for the text)
    if (shell.current === 'viewer' && !e.ctrlKey && !e.metaKey && !e.altKey && (e.key === 'n' || e.key === 'N') &&
        !U.isTyping(e) && LCMS.bus.has && LCMS.bus.has('note:new')) {
      e.preventDefault();
      LCMS.bus.emit('note:new', {scope: 'viewer'});
    }
  });

  // saved plot images (the plot code writes the file; this only reports it)
  // (kind "svg"/"png" = a picture, "csv" = the plotted data; saved_as = the name the save dialog gave)
  LCMS.bus.on('plot:exported', function (p) {
    p = p || {};
    shell.toast((p.kind === 'csv' ? '已导出数据：' : '已保存图片：') + (p.saved_as || p.filename || ''), 'ok');
  });
  // the save dialog closed without saving: nothing was written
  LCMS.bus.on('plot:export-cancelled', function () { shell.toast('已取消，未保存文件', 'info', 2500); });
  LCMS.bus.on('plot:export-error', function (p) {
    p = p || {};
    shell.toast(p.message_zh || (p.kind === 'csv' ? '数据导出失败' : '图片导出失败'), 'error', 8000);
  });

  // ------------------------------------------------------------------ appearance (light / dark)
  // A compact 外观 choice in the top bar: 跟随系统 · 浅色 · 深色 (LCMS.ui.theme keeps and applies it).
  function buildThemePicker() {
    var T = LCMS.ui.theme;
    var box = document.querySelector('.topbar-right');
    if (!T || !box || document.getElementById('theme-select')) return;
    var sel = h('select', {id: 'theme-select', 'aria-label': '外观：跟随系统、浅色或深色'},
      T.CHOICES.map(function (c) { return h('option', {value: c}, T.LABELS_ZH[c]); }));
    var wrap = h('label', {class: 'theme-pick'}, h('span', null, '外观'), sel);
    box.appendChild(wrap);
    // its "?" (option help panel) beside the label, not inside it
    if (LCMS.help && typeof LCMS.help.trigger === 'function') {
      box.appendChild(LCMS.help.trigger('theme-select', {label: '外观', target: wrap}));
    }
    function sync() {
      sel.value = T.get();
      var sys = sel.querySelector('option[value="system"]');
      if (sys) sys.textContent = T.LABELS_ZH.system + '（' + (T.systemDark() ? '深色' : '浅色') + '）';
      wrap.title = '页面外观：跟随系统（按操作系统的浅色/深色设置）、浅色或深色。只改变屏幕显示；' +
        '导出的图片和报告始终为白底浅色样式，便于插入报告。' +
        (T.storageOk() === false ? '\n浏览器存储不可用：这一选择在关闭页面后不会保留，下次打开时跟随系统。' : '');
    }
    sel.addEventListener('change', function () { T.set(sel.value); sync(); });
    bus.on('theme:changed', sync);
    // the 跟随系统（…） label also follows a system change while 浅色 or 深色 is chosen
    try {
      var mq = window.matchMedia ? window.matchMedia('(prefers-color-scheme: dark)') : null;
      if (mq && mq.addEventListener) mq.addEventListener('change', sync);
      else if (mq && mq.addListener) mq.addListener(sync);
    } catch (err) { /* no media queries: the label keeps its first value */ }
    sync();
    shell.themeSelect = sel;
  }

  // ------------------------------------------------------------------ operation guide
  // 「操作说明」 in the top bar, before 外观: the overlay of ui/tour.js (also ? and F1, handled there)
  function buildTourButton() {
    var T = LCMS.tour;
    var box = document.querySelector('.topbar-right');
    if (!T || !box || document.getElementById('tour-open')) return;
    // an open book stands for the label where the top bar is short of room (app.css)
    var NS = 'http://www.w3.org/2000/svg';
    var icon = document.createElementNS(NS, 'svg');
    icon.setAttribute('viewBox', '0 0 16 16');
    icon.setAttribute('class', 'tour-open-icon');
    icon.setAttribute('aria-hidden', 'true');
    var path = document.createElementNS(NS, 'path');
    path.setAttribute('d', 'M1.5 3.5c2.2-.9 4.4-.9 6.5.6 2.1-1.5 4.3-1.5 6.5-.6v9c-2.2-.9-4.4-.9-6.5.6-2.1-1.5-4.3-1.5-6.5-.6z M8 4.1v9');
    icon.appendChild(path);
    var b = h('button', {type: 'button', id: 'tour-open', class: 'small tour-open', title: '操作说明（? 或 F1）',
                         'aria-label': '操作说明', 'aria-haspopup': 'dialog', 'aria-controls': 'tour',
                         'aria-expanded': 'false', 'aria-keyshortcuts': 'F1'},
              icon, h('span', {class: 'tour-open-label'}, '操作说明'));
    b.addEventListener('click', function () { LCMS.tour.toggle({from: b}); });
    box.insertBefore(b, box.querySelector('label.theme-pick'));
  }

  // ------------------------------------------------------------------ start
  function start() {
    buildTabs();
    buildThemePicker();
    buildTourButton();
    updateStorageStatus();
    updateSaveState();
    setStatus('st-privacy', '离线运行 · 页面禁止外部连接', 'ok',
              '数据只在本机浏览器内处理；页面的安全策略禁止任何外部网络连接。');
    if (LCMS.mock) {
      var m = document.getElementById('mock-flag');
      if (m) { m.hidden = false; }
    }
    ['settings', 'sample', 'process', 'runchrom', 'filters', 'results', 'exporter', 'compare', 'docs'].forEach(function (k) {
      var mod = LCMS.ui[k];
      if (mod && typeof mod.init === 'function') {
        try { mod.init(); } catch (err) { console.error('init ' + k, err); }
      }
    });
    if (!routeHash()) shell.show('process');
    setInterval(updateMemory, 5000);
    bus.emit('ui:ready', {});
  }
  if (document.readyState === 'loading') document.addEventListener('DOMContentLoaded', start);
  else setTimeout(start, 0);
})();
