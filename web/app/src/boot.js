/*
 * Asset loader of the offline lcmsdeconv page (classic script, works from file://).
 *
 * Loads assets/manifest.js and then every chunk script; each chunk calls
 *   LCMS_ASSET("<build id>", "<asset id>", <part>, <parts>, <gz 0|1>, "<base64>")
 * The parts are decoded, checked against the manifest's SHA-256 with crypto.subtle and kept as
 * Blobs (gzip-compressed where the manifest says so) for the session.
 *
 *   LCMS.assets.ready              Promise, settles when every asset is loaded and checked
 *   LCMS.assets.load()             starts loading (done at once unless the page has ?mock=1)
 *   LCMS.assets.bytes(name)        Promise<Uint8Array>, the raw (decompressed) bytes
 *   LCMS.assets.blob(name, type)   Promise<Blob>, the raw bytes as a Blob
 *   LCMS.assets.text(name)         Promise<string>
 *   LCMS.assets.stored(name)       {id, name, kind, gz, blob} as stored (for the workers)
 *   LCMS.assets.manifest()         the manifest
 * A name is an asset id or its file name. Events on LCMS.bus: boot:progress {stage, done, total},
 * boot:error {message_zh, detail}, boot:warning {message_zh}.
 */
(function () {
  'use strict';

  var LCMS = window.LCMS = window.LCMS || {};
  LCMS.bus = LCMS.bus || makeBus();

  function makeBus() {
    var m = new Map();
    return {
      on: function (name, fn) { if (!m.has(name)) m.set(name, new Set()); m.get(name).add(fn); },
      off: function (name, fn) { if (m.has(name)) m.get(name).delete(fn); },
      emit: function (name, payload) {
        if (!m.has(name)) return;
        Array.from(m.get(name)).forEach(function (fn) {
          try { fn(payload); } catch (e) { setTimeout(function () { throw e; }); }
        });
      }
    };
  }
  function emit(name, payload) { LCMS.bus.emit(name, payload); }

  var MSG_UNZIP = '请先把压缩包完整解压到一个文件夹，再双击其中的 index.html。';
  var M = null;
  var parts = {};       // id -> [Uint8Array]
  var store = {};       // id -> {id, name, kind, gz, blob}
  var byName = {};      // file name -> id
  var foreign = 0;
  var decodeErrors = [];
  var started = null;
  var stats = { files: 0, chunk_bytes: 0, script_ms: null, verify_ms: null, total_ms: null, verified: null };

  function decodeB64(b64) {
    if (typeof Uint8Array.fromBase64 === 'function') return Uint8Array.fromBase64(b64);
    var s = atob(b64), u = new Uint8Array(s.length);
    for (var i = 0; i < s.length; i++) u[i] = s.charCodeAt(i);
    return u;
  }

  window.LCMS_ASSET = function (build, id, part, nparts, gz, b64) {
    if (!M || build !== M.build) { foreign++; return; }
    try {
      (parts[id] = parts[id] || [])[part] = decodeB64(b64);
    } catch (e) {
      decodeErrors.push({ id: id, part: part, error: String(e && e.name || e) });
    }
  };

  function loadScript(src) {
    return new Promise(function (resolve) {
      var s = document.createElement('script');
      s.src = src;
      s.onload = function () { s.remove(); resolve(true); };
      s.onerror = function () { s.remove(); resolve(false); };
      document.head.appendChild(s);
    });
  }
  function hex(buf) {
    var u = new Uint8Array(buf), s = '';
    for (var i = 0; i < u.length; i++) s += (u[i] < 16 ? '0' : '') + u[i].toString(16);
    return s;
  }
  function canHash() { return !!(window.crypto && crypto.subtle && typeof crypto.subtle.digest === 'function'); }
  function fail(message_zh, detail) {
    var err = { code: 'E_ASSETS', message: detail || message_zh, message_zh: message_zh, detail: detail || '' };
    emit('boot:error', { message_zh: message_zh, detail: detail || '' });
    throw err;
  }

  function load() {
    if (started) return started;
    var t0 = performance.now();
    started = loadScript('assets/manifest.js').then(function (ok) {
      M = window.LCMS_MANIFEST || null;
      if (!ok || !M) fail('缺少文件 assets/manifest.js。' + MSG_UNZIP, 'manifest missing');
      var files = [];
      Object.keys(M.assets).sort().forEach(function (id) {
        var a = M.assets[id];
        byName[a.name] = id;
        a.parts.forEach(function (p) { files.push(p.file); });
      });
      stats.files = files.length;
      stats.chunk_bytes = M.chunk_bytes_total;
      var done = 0, missing = [];
      emit('boot:progress', { stage: 'assets', done: 0, total: files.length, text_zh: '正在加载资源文件…' });
      var timer;
      var all = Promise.all(files.map(function (f) {
        return loadScript(f).then(function (loaded) {
          if (!loaded) missing.push(f);
          done++;
          emit('boot:progress', { stage: 'assets', done: done, total: files.length, text_zh: '正在加载资源文件…' });
        });
      }));
      var timeout = new Promise(function (resolve) {
        timer = setTimeout(function () { resolve('timeout'); }, 120000);
      });
      return Promise.race([all, timeout]).then(function (r) {
        clearTimeout(timer);
        stats.script_ms = Math.round(performance.now() - t0);
        if (foreign) fail('文件夹中混有不同版本的文件，请删除旧文件夹后重新解压。', foreign + ' chunks of another build');
        if (missing.length) fail('缺少文件 ' + missing[0] + '。' + MSG_UNZIP, missing.join(', '));
        if (r === 'timeout') fail('资源文件加载超时。' + MSG_UNZIP, 'script load timeout');
        if (decodeErrors.length) {
          var d = decodeErrors[0];
          if (/RangeError/.test(d.error)) fail('内存不足，请关闭其他标签页后重试。', JSON.stringify(decodeErrors.slice(0, 5)));
          fail('文件 ' + partFile(d.id, d.part) + ' 无法解码，请重新复制整个文件夹。', JSON.stringify(decodeErrors.slice(0, 5)));
        }
        return verify(t0);
      });
    }).then(function () {
      stats.total_ms = Math.round(performance.now() - t0);
      return { build: M.build, version: M.version, stats: stats };
    });
    LCMS.assets.ready = started;
    started.catch(function () { /* reported through boot:error */ });
    return started;
  }

  function partFile(id, i) {
    var a = M.assets[id], p = a && a.parts[i];
    return p ? p.file : String(id);
  }

  // every part against its own hash, so that a damaged file is named
  function verify(t0) {
    var ids = Object.keys(M.assets).sort();
    var hashing = canHash();
    stats.verified = hashing;
    if (!hashing) {
      emit('boot:warning', { message_zh: '当前打开方式不是安全来源（普通 http 地址），浏览器不提供校验功能，资源文件的完整性未经校验。请双击 index.html 或用 HTTPS 打开。' });
    }
    var t1 = performance.now();
    var n = 0;
    var chain = Promise.resolve();
    ids.forEach(function (id) {
      chain = chain.then(function () {
        var a = M.assets[id], ps = parts[id] || [];
        for (var i = 0; i < a.parts.length; i++) {
          if (!ps[i]) fail('文件 ' + a.parts[i].file + ' 已损坏或不完整，请重新复制整个文件夹。', 'part not registered: ' + a.parts[i].file);
        }
        var check = hashing ? Promise.all(a.parts.map(function (p, k) {
          return crypto.subtle.digest('SHA-256', ps[k]).then(function (h) { return hex(h) === p.sha256 ? null : p.file; });
        })) : Promise.resolve([]);
        return check.then(function (bad) {
          bad = bad.filter(Boolean);
          if (bad.length) fail('文件 ' + bad[0] + ' 已损坏，请重新复制整个文件夹。', 'SHA-256 mismatch: ' + bad.join(', '));
          store[id] = {
            id: id, name: a.name, kind: a.kind, gz: !!a.gz, size: a.size,
            blob: new Blob(ps, { type: 'application/octet-stream' })
          };
          delete parts[id];
          n++;
          emit('boot:progress', { stage: 'verify', done: n, total: ids.length, text_zh: '正在校验资源文件…' });
        });
      });
    });
    return chain.then(function () {
      stats.verify_ms = Math.round(performance.now() - t1);
    });
  }

  function lookup(name) {
    var id = store[name] ? name : byName[name];
    var s = id && store[id];
    if (!s) throw { code: 'E_ASSETS', message: 'no asset ' + name, message_zh: '缺少资源 ' + name, detail: '' };
    return s;
  }
  function gunzip(blob) {
    return new Response(blob.stream().pipeThrough(new DecompressionStream('gzip'))).arrayBuffer();
  }
  function rawBuffer(name) {
    return load().then(function () {
      var s = lookup(name);
      return s.gz ? gunzip(s.blob) : s.blob.arrayBuffer();
    });
  }

  LCMS.assets = {
    ready: null,
    load: load,
    manifest: function () { return M; },
    stats: function () { return stats; },
    has: function (name) { return !!(store[name] || store[byName[name]]); },
    stored: function (name) { return lookup(name); },
    bytes: function (name) { return rawBuffer(name).then(function (b) { return new Uint8Array(b); }); },
    blob: function (name, type) {
      return load().then(function () {
        var s = lookup(name);
        if (!s.gz && !type) return s.blob;
        return rawBuffer(name).then(function (b) { return new Blob([b], { type: type || '' }); });
      });
    },
    text: function (name) { return rawBuffer(name).then(function (b) { return new TextDecoder().decode(b); }); }
  };

  var params = new URLSearchParams(location.search);
  if (params.get('mock') !== '1' && !window.LCMS_NO_AUTOLOAD) load();
  else LCMS.assets.ready = new Promise(function (resolve, reject) {
    LCMS.assets.load = function () { var p = load(); p.then(resolve, reject); return p; };
  });
})();
