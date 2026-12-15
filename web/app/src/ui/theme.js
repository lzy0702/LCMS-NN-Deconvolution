/* lcmsdeconv web page: light and dark appearance (LCMS.ui.theme).
 *
 * Loaded as the first script of the page's <head> (the page's security policy allows no inline
 * script), so <html data-theme="light|dark"> is set before the first paint and the page never
 * flashes in the wrong colours. The choice is "system" (default: follows the operating system's
 * light/dark setting and its changes), "light" or "dark"; it is kept per browser in localStorage
 * under "lcms.theme". Every storage access is guarded: where the browser refuses storage
 * (file:// under some policies, private windows) the page works and follows the system.
 *
 *   LCMS.ui.theme.get()          -> "system" | "light" | "dark"   (the choice)
 *   LCMS.ui.theme.set(choice)    -> the resolved theme; stores the choice, applies it, and emits
 *                                   bus 'theme:changed' {theme, resolved}
 *   LCMS.ui.theme.resolved()     -> "light" | "dark"   (what the page shows now)
 *   LCMS.ui.theme.storageOk()    -> false when the browser refused the stored choice
 *   LCMS.ui.theme.token(name)    -> the current value of a CSS colour token, e.g. token("--plot-ink")
 *
 * 'theme:changed' is also emitted when the system setting changes while the choice is "system",
 * and when another tab of the page changes the choice. Switching never reloads the page.
 *
 * Printing (Ctrl+P) uses the light theme whatever the choice: browsers leave out backgrounds on
 * paper, so the dark theme's light text would vanish. The page switches to light on 'beforeprint'
 * (emitting 'theme:changed' {theme, resolved: "light", print: true}, so the plots redraw on white)
 * and back on 'afterprint'; app.css applies its dark values on screen only, for print paths that
 * send no such events.
 */
(function () {
  'use strict';

  var LCMS = window.LCMS = window.LCMS || {};
  LCMS.ui = LCMS.ui || {};

  var KEY = 'lcms.theme';
  var CHOICES = ['system', 'light', 'dark'];
  var LABELS_ZH = {system: '跟随系统', light: '浅色', dark: '深色'};
  var root = document.documentElement;
  var mq = null;
  try { mq = window.matchMedia ? window.matchMedia('(prefers-color-scheme: dark)') : null; } catch (err) { mq = null; }
  var storageOk = null;

  function valid(v) { return CHOICES.indexOf(v) >= 0 ? v : 'system'; }
  function readChoice() {
    try {
      var v = window.localStorage.getItem(KEY);
      storageOk = true;
      return valid(v);
    } catch (err) {
      storageOk = false;
      return 'system';
    }
  }
  function writeChoice(v) {
    try {
      window.localStorage.setItem(KEY, v);
      storageOk = true;
      return true;
    } catch (err) {
      storageOk = false;
      return false;
    }
  }
  function systemDark() { return !!(mq && mq.matches); }
  var printing = false;
  function resolve(choice) {
    if (printing) return 'light';
    return choice === 'dark' || (choice === 'system' && systemDark()) ? 'dark' : 'light';
  }

  var choice = readChoice();
  var current = null;

  function apply() {
    var r = resolve(choice);
    if (root.getAttribute('data-theme') !== r) root.setAttribute('data-theme', r);
    root.setAttribute('data-theme-choice', choice);
    root.style.colorScheme = r;   // native controls, scrollbars and pickers follow at once
    current = r;
    return r;
  }
  function emit() {
    var bus = LCMS.bus;
    var payload = {theme: choice, resolved: current};
    if (printing) payload.print = true;
    if (bus && typeof bus.emit === 'function') bus.emit('theme:changed', payload);
  }
  function update() {
    var before = current + '|' + root.getAttribute('data-theme-choice');
    apply();
    if (before !== current + '|' + choice) emit();
  }

  apply();

  if (mq) {
    var onSystem = function () { if (choice === 'system') update(); };
    if (mq.addEventListener) mq.addEventListener('change', onSystem);
    else if (mq.addListener) mq.addListener(onSystem);
  }
  // the choice made in another tab of the page
  window.addEventListener('storage', function (e) {
    if (e.key !== KEY) return;
    choice = valid(e.newValue);
    update();
  });
  // printed pages are light (see the note at the top)
  window.addEventListener('beforeprint', function () { printing = true; update(); });
  window.addEventListener('afterprint', function () { printing = false; update(); });

  LCMS.ui.theme = {
    KEY: KEY,
    CHOICES: CHOICES.slice(),
    LABELS_ZH: LABELS_ZH,
    get: function () { return choice; },
    set: function (c) {
      if (CHOICES.indexOf(c) < 0) throw new Error('未知的外观 (unknown theme): ' + c);
      choice = c;
      writeChoice(c);
      update();
      return current;
    },
    resolved: function () { return current; },
    storageOk: function () { return storageOk; },
    systemDark: systemDark,
    token: function (name) {
      try { return getComputedStyle(root).getPropertyValue(name).trim(); } catch (err) { return ''; }
    },
  };
})();
