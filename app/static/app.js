'use strict';
/* CraftHearth — панель управления сервером Minecraft.
   Без зависимостей и сборки. Пароль и токен в localStorage не хранятся:
   авторизация живёт в HttpOnly cookie ch_session. */
(function () {
  var $ = function (sel, root) { return (root || document).querySelector(sel); };
  var $$ = function (sel, root) { return Array.prototype.slice.call((root || document).querySelectorAll(sel)); };

  var THEME_KEY = 'ch-theme';
  var ENGINE_LABEL = { bedrock: 'Bedrock Edition', java: 'Java Edition' };

  var state = {
    data: null,
    tab: 'overview',
    settings: null,
    players: null,
    backups: null,
    tasks: null,
    versions: null,
    consoleLines: [],
    consoleLastLine: null,
    loaded: {}
  };

  var timers = { overview: null, console: null };
  var loginBound = false;

  /* ---------------- базовые утилиты ---------------- */

  function esc(value) {
    return String(value == null ? '' : value).replace(/[&<>"']/g, function (ch) {
      return { '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[ch];
    });
  }

  function ApiError(message, status) {
    this.name = 'ApiError';
    this.message = message;
    this.status = status || 0;
  }
  ApiError.prototype = Object.create(Error.prototype);

  async function api(path, options) {
    var opts = Object.assign({ credentials: 'same-origin', headers: {} }, options || {});
    if (opts.body !== undefined && typeof opts.body !== 'string') {
      opts.headers['Content-Type'] = 'application/json';
      opts.body = JSON.stringify(opts.body);
    }
    var res;
    try {
      res = await fetch(path, opts);
    } catch (e) {
      throw new ApiError('Нет связи с панелью. Проверьте, что сервер запущен.', 0);
    }
    var data = null;
    var ct = res.headers.get('content-type') || '';
    if (ct.indexOf('application/json') !== -1) {
      try { data = await res.json(); } catch (e) { data = null; }
    }
    if (!res.ok) {
      if (res.status === 401) showLogin();
      throw new ApiError((data && data.error) || httpText(res.status), res.status);
    }
    return data || {};
  }

  function httpText(code) {
    if (code === 400) return 'Некорректный запрос.';
    if (code === 401) return 'Нужен вход в панель.';
    if (code === 404) return 'Не найдено.';
    if (code >= 500) return 'Ошибка на сервере. Подробности — в журнале.';
    return 'Запрос не выполнен (' + code + ').';
  }

  function fmtBytes(bytes) {
    var n = Number(bytes);
    if (!isFinite(n) || n <= 0) return '0 Б';
    var units = ['Б', 'КБ', 'МБ', 'ГБ', 'ТБ'];
    var i = Math.floor(Math.log(n) / Math.log(1024));
    i = Math.max(0, Math.min(units.length - 1, i));
    var v = n / Math.pow(1024, i);
    return (i === 0 ? Math.round(v) : v.toFixed(v >= 10 ? 1 : 2).replace('.', ',')) + ' ' + units[i];
  }

  function fmtPct(v) {
    var n = Number(v);
    return (isFinite(n) ? Math.round(n) : 0) + '%';
  }

  function toMs(ts) {
    if (ts == null || ts === '') return 0;
    if (typeof ts === 'number') return ts < 1e11 ? ts * 1000 : ts;
    var parsed = Date.parse(ts);
    return isNaN(parsed) ? 0 : parsed;
  }

  function fmtDateTime(ts) {
    var ms = toMs(ts);
    if (!ms) return '—';
    try {
      return new Intl.DateTimeFormat('ru-RU', {
        day: '2-digit', month: '2-digit', year: '2-digit', hour: '2-digit', minute: '2-digit'
      }).format(new Date(ms));
    } catch (e) {
      return new Date(ms).toLocaleString();
    }
  }

  function fmtTime(ts) {
    var ms = toMs(ts);
    if (!ms) return '—';
    try {
      return new Intl.DateTimeFormat('ru-RU', { hour: '2-digit', minute: '2-digit', second: '2-digit' }).format(new Date(ms));
    } catch (e) {
      return new Date(ms).toLocaleTimeString();
    }
  }

  function toast(message, kind) {
    var wrap = $('#toasts');
    if (!wrap) return;
    var node = document.createElement('div');
    node.className = 'toast ' + (kind === 'err' ? 'err' : kind === 'ok' ? 'ok' : '');
    node.innerHTML = '<span class="t-icon" aria-hidden="true">' + (kind === 'err' ? '⚠' : '✓') + '</span>' +
      '<span class="t-text">' + esc(message) + '</span>';
    wrap.appendChild(node);
    setTimeout(function () {
      node.style.opacity = '0';
      node.style.transition = 'opacity .2s ease';
      setTimeout(function () { node.remove(); }, 220);
    }, kind === 'err' ? 6000 : 3200);
  }

  function confirmAction(title, text, okLabel) {
    var dlg = $('#confirmDialog');
    if (!dlg || typeof dlg.showModal !== 'function') {
      return Promise.resolve(window.confirm(title + '\n\n' + text));
    }
    $('#confirmTitle').textContent = title;
    $('#confirmText').textContent = text;
    var ok = $('#confirmOk');
    ok.textContent = okLabel || 'Подтвердить';
    return new Promise(function (resolve) {
      function done(result) {
        ok.removeEventListener('click', onOk);
        $('#confirmCancel').removeEventListener('click', onCancel);
        dlg.removeEventListener('close', onClose);
        if (dlg.open) dlg.close();
        resolve(result);
      }
      function onOk() { done(true); }
      function onCancel() { done(false); }
      function onClose() { done(false); }
      ok.addEventListener('click', onOk);
      $('#confirmCancel').addEventListener('click', onCancel);
      dlg.addEventListener('close', onClose);
      dlg.showModal();
    });
  }

  function copyText(text) {
    if (navigator.clipboard && window.isSecureContext) {
      return navigator.clipboard.writeText(text);
    }
    return new Promise(function (resolve, reject) {
      try {
        var ta = document.createElement('textarea');
        ta.value = text;
        ta.setAttribute('readonly', '');
        ta.style.position = 'fixed';
        ta.style.top = '-1000px';
        document.body.appendChild(ta);
        ta.select();
        document.execCommand('copy');
        ta.remove();
        resolve();
      } catch (e) { reject(e); }
    });
  }

  function emptyState(icon, title, text) {
    return '<div class="empty"><div class="empty-icon" aria-hidden="true">' + icon + '</div>' +
      '<div class="empty-title">' + esc(title) + '</div>' +
      '<div class="empty-text">' + esc(text) + '</div></div>';
  }

  function errorCard(err, retryAttr) {
    return '<div class="card pad"><div class="stack">' +
      '<p class="form-error">' + esc(err && err.message ? err.message : 'Не удалось загрузить данные.') + '</p>' +
      (retryAttr ? '<div><button class="btn" type="button" data-retry="' + esc(retryAttr) + '">Повторить</button></div>' : '') +
      '</div></div>';
  }

  /* ---------------- тема ---------------- */

  function applyThemeLabel() {
    var btn = $('#themeBtn');
    if (!btn) return;
    var dark = document.documentElement.dataset.theme !== 'light';
    btn.textContent = dark ? '☾' : '☀';
    btn.title = dark ? 'Переключить на светлую тему' : 'Переключить на тёмную тему';
    btn.setAttribute('aria-label', btn.title);
  }

  function initTheme() {
    var btn = $('#themeBtn');
    applyThemeLabel();
    if (!btn) return;
    btn.addEventListener('click', function () {
      var next = document.documentElement.dataset.theme === 'light' ? 'dark' : 'light';
      document.documentElement.dataset.theme = next;
      try { localStorage.setItem(THEME_KEY, next); } catch (e) { /* приватный режим */ }
      applyThemeLabel();
    });
  }

  /* ---------------- вход ---------------- */

  function showLogin() {
    var screen = $('#loginScreen');
    if (!screen) return;
    screen.hidden = false;
    var pwd = $('#loginPassword');
    if (pwd) setTimeout(function () { pwd.focus(); }, 40);
  }

  function hideLogin() {
    var screen = $('#loginScreen');
    if (screen) screen.hidden = true;
  }

  function initLogin() {
    if (loginBound) return;
    loginBound = true;
    var form = $('#loginForm');
    if (!form) return;
    form.addEventListener('submit', async function (ev) {
      ev.preventDefault();
      var err = $('#loginError');
      var btn = $('#loginBtn');
      var pwd = $('#loginPassword');
      err.hidden = true;
      btn.disabled = true;
      btn.textContent = 'Входим…';
      try {
        await api('/api/login', { method: 'POST', body: { password: pwd.value } });
        pwd.value = '';
        hideLogin();
        await boot(true);
        toast('Вы вошли в панель', 'ok');
      } catch (e) {
        err.textContent = e.status === 401 ? 'Неверный пароль. Попробуйте ещё раз.' : e.message;
        err.hidden = false;
        pwd.select();
      } finally {
        btn.disabled = false;
        btn.textContent = 'Войти';
      }
    });
  }

  /* ---------------- шапка ---------------- */

  function renderHeader(d) {
    var s = d.server || {};
    var name = d.name || s.label || 'CraftHearth';
    var brand = $('#brandName');
    if (brand) brand.textContent = name;
    var sub = $('#brandSub');
    if (sub) sub.textContent = (ENGINE_LABEL[d.engine] || 'Сервер') + (d.port ? ' · порт ' + d.port : '');
    document.title = name + ' — панель';

    var dot = $('#statusDot');
    var text = $('#statusText');
    if (dot) dot.className = 'dot ' + (s.running ? 'on' : 'off');
    if (text) {
      if (s.running) {
        var n = (s.players || []).length;
        text.textContent = 'В сети' + (n ? ' · ' + n + (n === 1 ? ' игрок' : n < 5 ? ' игрока' : ' игроков') : '');
      } else {
        text.textContent = 'Офлайн';
      }
    }
    var chip = $('#versionChip');
    if (chip) {
      if (s.version) {
        chip.hidden = false;
        chip.textContent = 'v' + s.version;
      } else {
        chip.hidden = true;
      }
    }
  }

  function setBanner(visible) {
    var b = $('#netBanner');
    if (b) b.hidden = !visible;
  }

  /* ---------------- вкладки ---------------- */

  function initTabs() {
    $$('.tab').forEach(function (tab) {
      tab.addEventListener('click', function () { switchTab(tab.dataset.tab); });
    });
    $$('.wstep.done').forEach(function () { /* заглушка для других страниц */ });
  }

  function switchTab(name) {
    if (!name || state.tab === name) return;
    state.tab = name;
    $$('.tab').forEach(function (t) {
      var on = t.dataset.tab === name;
      t.classList.toggle('active', on);
      t.setAttribute('aria-selected', on ? 'true' : 'false');
    });
    $$('.panel-section').forEach(function (p) {
      p.classList.toggle('active', p.dataset.panel === name);
    });
    stopTimers();
    if (name === 'overview') {
      loadOverview();
      timers.overview = setInterval(function () { loadOverview(true); }, 5000);
    } else if (name === 'console') {
      loadConsole(true);
      timers.console = setInterval(function () { loadConsole(false); }, 3000);
    } else if (name === 'settings') {
      loadSettings();
    } else if (name === 'players') {
      loadPlayers();
    } else if (name === 'backups') {
      loadBackups();
    } else if (name === 'tasks') {
      loadTasks();
    } else if (name === 'updates') {
      loadVersions();
    }
  }

  function stopTimers() {
    if (timers.overview) { clearInterval(timers.overview); timers.overview = null; }
    if (timers.console) { clearInterval(timers.console); timers.console = null; }
  }

  /* ---------------- состояние / обзор ---------------- */

  async function fetchState() {
    var d = await api('/api/state');
    state.data = d;
    state.loaded.overview = true;
    return d;
  }

  async function loadOverview(silent) {
    try {
      var d = await fetchState();
      setBanner(false);
      renderHeader(d);
      if (!silent || state.tab === 'overview') renderOverview(d);
    } catch (e) {
      if (e.status === 401) { showLogin(); return; }
      setBanner(true);
      if (!silent) {
        var body = $('#overviewBody');
        if (body) body.innerHTML = errorCard(e, 'overview');
        bindRetry();
      }
    }
  }

  function serverAddress(d) {
    var host = d.public_host || (d.server && d.server.host) || '';
    var port = d.port || (d.server && d.server.port) || '';
    return host ? host + (port ? ':' + port : '') : 'адрес не задан';
  }

  function renderOverview(d) {
    var body = $('#overviewBody');
    if (!body) return;
    var s = d.server || {};
    var r = d.resources || {};
    var mem = r.memory || {};
    var disk = r.disk || {};
    var players = s.players || [];
    var events = d.events || [];
    var addr = serverAddress(d);
    var running = !!s.running;

    var statusText = running ? (s.installed === false ? 'Устанавливается…' : 'Работает') : (s.installed ? 'Остановлен' : 'Не установлен');
    var html = '';

    html += '<div class="card">' +
      '<div class="card-head"><div><div class="card-title">Сервер</div>' +
      '<div class="card-sub">' + esc(ENGINE_LABEL[d.engine] || d.engine || 'Minecraft') + (d.protocol ? ' · ' + esc(d.protocol) : '') + '</div></div>' +
      '<div class="card-actions"><span class="chip">' + esc(s.label || d.name || 'мир') + '</span>' +
      (d.tasks ? '<span class="chip">Задач: ' + esc(d.tasks) + '</span>' : '') + '</div></div>' +
      '<div class="card-body stack">' +
      '<div class="grid three">' +
      '<div class="stat"><div class="stat-label">Состояние</div><div class="stat-value">' +
      '<span class="dot ' + (running ? 'on' : 'off') + '" aria-hidden="true"></span> ' + esc(statusText) + '</div>' +
      '<div class="stat-note">' + (s.version ? 'Версия ' + esc(s.version) : 'Версия не установлена') + '</div></div>' +
      '<div class="stat"><div class="stat-label">Игроки онлайн</div><div class="stat-value">' + players.length + '</div>' +
      '<div class="stat-note">' + (running ? 'Сервер принимает подключения' : 'Сервер выключен') + '</div></div>' +
      '<div class="stat"><div class="stat-label">Адрес</div><div class="stat-value mono" style="font-size:17px;overflow-wrap:anywhere">' + esc(addr) + '</div>' +
      '<div class="stat-note">' + esc(d.protocol || '') + '</div></div>' +
      '</div>' +
      '<div class="row-actions" id="serverActions">' +
      '<button class="btn primary" type="button" data-act="start"' + (running ? ' disabled' : '') + '>Запустить</button>' +
      '<button class="btn" type="button" data-act="restart"' + (running ? '' : ' disabled') + '>Перезапустить</button>' +
      '<button class="btn danger" type="button" data-act="stop"' + (running ? '' : ' disabled') + '>Остановить</button>' +
      '<button class="btn ghost" type="button" data-copy="' + esc(addr) + '">Скопировать адрес</button>' +
      '</div></div></div>';

    html += '<div class="card"><div class="card-head"><div><div class="card-title">Ресурсы сервера</div>' +
      '<div class="card-sub">Текущая нагрузка на машину</div></div></div><div class="card-body stack">' +
      metric('CPU', fmtPct(r.cpu), Number(r.cpu) || 0, 'общая загрузка процессора') +
      metric('Память', fmtBytes(mem.used) + ' из ' + fmtBytes(mem.total), Number(mem.percent) || 0, fmtPct(mem.percent) + ' занято') +
      metric('Диск', fmtBytes(disk.used) + ' из ' + fmtBytes(disk.total), Number(disk.percent) || 0,
        disk.free != null ? 'свободно ' + fmtBytes(disk.free) : fmtPct(disk.percent) + ' занято') +
      sparkline(d.load || []) +
      '</div></div>';

    html += '<div class="grid two">';

    html += '<div class="card"><div class="card-head"><div><div class="card-title">Игроки онлайн</div>' +
      '<div class="card-sub">' + (players.length ? players.length + ' сейчас в игре' : 'Никого нет в игре') + '</div></div></div>';
    if (players.length) {
      html += '<div class="list">' + players.map(function (p) {
        var pname = typeof p === 'string' ? p : (p.name || p.id || 'игрок');
        return '<div class="list-item"><span class="avatar">' + esc(String(pname).slice(0, 2)) + '</span>' +
          '<div class="item-main"><div class="item-name">' + esc(pname) + '</div>' +
          (p && p.id ? '<div class="item-meta mono">' + esc(p.id) + '</div>' : '') + '</div></div>';
      }).join('') + '</div>';
    } else {
      html += emptyState('☺', 'Пока никого', running ? 'Как только кто-то зайдёт, он появится здесь.' : 'Запустите сервер, чтобы принимать игроков.');
    }
    html += '</div>';

    html += '<div class="card"><div class="card-head"><div><div class="card-title">Последние события</div>' +
      '<div class="card-sub">Что происходило с сервером</div></div>' +
      '<div class="card-actions"><button class="btn ghost small" type="button" data-act="overview-refresh">Обновить</button></div></div>';
    if (events.length) {
      html += '<div class="card-body"><div class="events">' + events.slice(0, 20).map(function (ev) {
        var kind = String(ev.kind || 'info');
        var safeKind = /^[a-z-]+$/i.test(kind) ? kind : 'info';
        return '<div class="event"><span class="event-time">' + esc(fmtTime(ev.ts)) + '</span>' +
          '<span class="event-kind ' + esc(safeKind) + '">' + esc(eventLabel(kind)) + '</span>' +
          '<span class="event-msg">' + esc(ev.message || '') + '</span></div>';
      }).join('') + '</div></div>';
    } else {
      html += emptyState('◷', 'Событий пока нет', 'Здесь появятся запуски, бэкапы и обновления.');
    }
    html += '</div>';

    html += '</div>';

    body.innerHTML = html;
    bindOverview();
  }

  function eventLabel(kind) {
    var labels = {
      backup: 'бэкап', restore: 'восстановление', restart: 'перезапуск', start: 'запуск',
      stop: 'остановка', update: 'обновление', install: 'установка', error: 'ошибка',
      command: 'команда', player: 'игрок', login: 'вход', setup: 'настройка', info: 'событие'
    };
    var key = String(kind || '').toLowerCase();
    return labels[key] || key || 'событие';
  }

  function metric(name, value, percent, note) {
    var p = Math.max(0, Math.min(100, Math.round(percent || 0)));
    var cls = p >= 90 ? 'bad' : p >= 75 ? 'warn' : '';
    return '<div class="metric"><div class="metric-top"><span class="name">' + esc(name) + '</span>' +
      '<span class="val">' + esc(value) + '</span></div>' +
      '<div class="bar" role="presentation"><div class="bar-fill ' + cls + '" style="width:' + p + '%"></div></div>' +
      '<div class="hint">' + esc(note) + '</div></div>';
  }

  function sparkline(load) {
    var blocks = '▁▂▃▄▅▆▇█';
    var nums = (load || []).map(Number).filter(function (n) { return isFinite(n); }).slice(-72);
    if (!nums.length) {
      return '<div class="hint">График нагрузки появится после нескольких измерений.</div>';
    }
    var max = Math.max.apply(null, nums);
    var min = Math.min.apply(null, nums);
    var range = max - min || 1;
    var line = nums.map(function (n) {
      var idx = Math.round(((n - min) / range) * (blocks.length - 1));
      return blocks[idx];
    }).join('');
    return '<div class="metric"><div class="metric-top"><span class="name">Нагрузка</span>' +
      '<span class="val">' + (nums.length > 1 ? 'макс ' + Math.round(max) : '') + '</span></div>' +
      '<div class="spark" aria-label="График нагрузки">' + esc(line) + '</div>' +
      '<div class="hint">Последние ' + nums.length + ' измерений</div></div>';
  }

  function bindOverview() {
    var actions = $('#serverActions');
    if (actions) {
      actions.addEventListener('click', async function (ev) {
        var btn = ev.target.closest('[data-act]');
        if (!btn || btn.disabled) return;
        var act = btn.dataset.act;
        if (act === 'stop') {
          var ok = await confirmAction('Остановить сервер?', 'Все игроки будут отключены. Несохранённый прогресс мира может потеряться.', 'Остановить');
          if (!ok) return;
        }
        if (act === 'restart') {
          var ok2 = await confirmAction('Перезапустить сервер?', 'Игроки будут отключены на время перезапуска.', 'Перезапустить');
          if (!ok2) return;
        }
        var map = { start: 'Сервер запускается…', stop: 'Сервер останавливается…', restart: 'Сервер перезапускается…' };
        $$('.btn', actions).forEach(function (b) { b.disabled = true; });
        try {
          await api('/api/server/' + act, { method: 'POST' });
          toast(map[act] || 'Готово', 'ok');
          setTimeout(function () { loadOverview(true); }, 1200);
          setTimeout(function () { loadOverview(true); }, 4000);
        } catch (e) {
          toast(e.message, 'err');
          loadOverview(true);
        }
      });
    }
    $$('[data-copy]').forEach(function (btn) {
      btn.addEventListener('click', function () {
        copyText(btn.dataset.copy).then(function () { toast('Адрес скопирован', 'ok'); })
          .catch(function () { toast('Не удалось скопировать. Выделите адрес вручную.', 'err'); });
      });
    });
    var refresh = $('[data-act="overview-refresh"]');
    if (refresh) refresh.addEventListener('click', function () { loadOverview(); });
    bindRetry();
  }

  function bindRetry() {
    $$('[data-retry]').forEach(function (btn) {
      if (btn.dataset.bound) return;
      btn.dataset.bound = '1';
      btn.addEventListener('click', function () {
        var kind = btn.dataset.retry;
        if (kind === 'overview') loadOverview();
        else if (kind === 'settings') loadSettings();
        else if (kind === 'players') loadPlayers();
        else if (kind === 'backups') loadBackups();
        else if (kind === 'tasks') loadTasks();
        else if (kind === 'updates') loadVersions();
      });
    });
  }

  /* ---------------- консоль ---------------- */

  function initConsoleForm() {
    var form = $('#consoleForm');
    if (!form) return;
    form.addEventListener('submit', async function (ev) {
      ev.preventDefault();
      var input = $('#consoleInput');
      var cmd = input.value.trim();
      if (!cmd) return;
      var btn = form.querySelector('button[type="submit"]');
      btn.disabled = true;
      try {
        await api('/api/console', { method: 'POST', body: { command: cmd } });
        appendConsole([{ text: '> ' + cmd, sys: true }]);
        input.value = '';
        setTimeout(function () { loadConsole(false); }, 700);
      } catch (e) {
        toast(e.message, 'err');
      } finally {
        btn.disabled = false;
        input.focus();
      }
    });
  }

  function appendConsole(lines) {
    var log = $('#consoleLog');
    if (!log) return;
    var atBottom = log.scrollHeight - log.scrollTop - log.clientHeight < 48;
    lines.forEach(function (line) {
      var div = document.createElement('div');
      div.className = 'log-line' + (line.sys ? ' sys' : '');
      div.textContent = line.text;
      log.appendChild(div);
    });
    while (log.childNodes.length > 2000) log.removeChild(log.firstChild);
    if (atBottom) log.scrollTop = log.scrollHeight;
  }

  async function loadConsole(scroll) {
    var log = $('#consoleLog');
    if (!log) return;
    try {
      var data = await api('/api/console?lines=200');
      var lines = (data.lines || []).map(function (l) { return typeof l === 'string' ? l : String(l); });
      if (!lines.length) {
        if (!log.dataset.ready) {
          log.innerHTML = '<div class="log-line sys">Журнал пуст — сервер ещё ничего не выводил.</div>';
          log.dataset.ready = '1';
        }
        return;
      }
      var last = lines[lines.length - 1];
      var start = 0;
      if (state.consoleLastLine != null) {
        var idx = lines.lastIndexOf(state.consoleLastLine);
        start = idx === -1 ? Math.max(0, lines.length - 1) : idx + 1;
      } else {
        log.innerHTML = '';
      }
      var fresh = lines.slice(start);
      if (fresh.length) appendConsole(fresh.map(function (t) { return { text: t }; }));
      state.consoleLastLine = last;
      state.consoleLines = lines;
      log.dataset.ready = '1';
      if (scroll) log.scrollTop = log.scrollHeight;
    } catch (e) {
      if (e.status === 401) { showLogin(); return; }
      if (!log.dataset.ready) {
        log.innerHTML = '<div class="log-line sys">Не удалось загрузить журнал: ' + esc(e.message) + '</div>';
      }
    }
  }

  function initConsoleButtons() {
    var reload = $('[data-act="console-reload"]');
    if (reload) reload.addEventListener('click', function () { state.consoleLastLine = null; loadConsole(true); });
    var clear = $('[data-act="console-clear"]');
    if (clear) {
      clear.addEventListener('click', function () {
        var log = $('#consoleLog');
        if (!log) return;
        log.innerHTML = '<div class="log-line sys">Вид очищен. Новые строки появятся ниже.</div>';
        log.dataset.ready = '1';
      });
    }
  }

  /* ---------------- настройки ---------------- */

  async function loadSettings() {
    var body = $('#settingsBody');
    if (!body) return;
    try {
      var data = await api('/api/settings');
      state.settings = data;
      renderSettings(data);
    } catch (e) {
      if (e.status === 401) { showLogin(); return; }
      body.innerHTML = errorCard(e, 'settings');
      bindRetry();
    }
  }

  function isTrue(v) {
    if (typeof v === 'boolean') return v;
    return /^(1|true|on|yes)$/i.test(String(v == null ? '' : v).trim());
  }

  function fieldHtml(item, value) {
    var key = item.key;
    var type = item.type || 'str';
    var id = 'set-' + key.replace(/[^\w-]/g, '_');
    var hint = item.help ? '<div class="hint">' + esc(item.help) + '</div>' : '';
    var label = '<label for="' + esc(id) + '">' + esc(item.label || key) + '</label>';
    var control = '';

    if (type === 'bool') {
      return '<div class="field"><div class="field-head"><label for="' + esc(id) + '">' + esc(item.label || key) + '</label></div>' +
        '<label class="switch"><input type="checkbox" id="' + esc(id) + '" data-key="' + esc(key) + '" data-type="bool"' +
        (isTrue(value) ? ' checked' : '') + '><span class="track" aria-hidden="true"></span>' +
        '<span class="switch-text">' + (isTrue(value) ? 'Включено' : 'Выключено') + '</span></label>' + hint + '</div>';
    }

    if (type === 'choice') {
      var choices = Array.isArray(item.choices) ? item.choices : [];
      var opts = choices.map(function (c) {
        var cv = typeof c === 'object' && c !== null ? (c.value != null ? c.value : c.key) : c;
        var cl = typeof c === 'object' && c !== null ? (c.label || c.value) : c;
        return '<option value="' + esc(cv) + '"' + (String(cv) === String(value) ? ' selected' : '') + '>' + esc(cl) + '</option>';
      }).join('');
      if (!choices.some(function (c) {
        var cv = typeof c === 'object' && c !== null ? (c.value != null ? c.value : c.key) : c;
        return String(cv) === String(value);
      })) {
        opts = '<option value="' + esc(value) + '" selected>' + esc(value) + '</option>' + opts;
      }
      control = '<div class="select-wrap"><select class="select" id="' + esc(id) + '" data-key="' + esc(key) + '" data-type="choice">' + opts + '</select></div>';
    } else if (type === 'int') {
      control = '<input class="input" id="' + esc(id) + '" type="number" inputmode="numeric" data-key="' + esc(key) + '" data-type="int"' +
        (item.min != null ? ' min="' + esc(item.min) + '"' : '') +
        (item.max != null ? ' max="' + esc(item.max) + '"' : '') +
        ' value="' + esc(value == null ? '' : value) + '">';
    } else {
      control = '<input class="input" id="' + esc(id) + '" type="text" data-key="' + esc(key) + '" data-type="str" value="' + esc(value == null ? '' : value) + '">';
    }
    return '<div class="field">' + label + control + hint + '</div>';
  }

  function renderSettings(data) {
    var body = $('#settingsBody');
    if (!body) return;
    var schema = data.schema || [];
    var props = data.props || {};
    var panel = data.panel || {};
    if (!schema.length) {
      body.innerHTML = errorCard({ message: 'Сервер не вернул список настроек.' }, 'settings');
      bindRetry();
      return;
    }
    var groups = '';
    var warnings = [];
    schema.forEach(function (item) {
      var value = props[item.key];
      groups += fieldHtml(item, value);
      if (item.key === 'server-port' && value != null && String(value) !== String(state.data && state.data.port)) {
        warnings.push('Порт в свойствах сервера (' + value + ') отличается от порта панели. После смены порта перезапустите сервер.');
      }
    });

    body.innerHTML = '<form class="stack" id="settingsForm" novalidate>' +
      '<div class="card"><div class="card-head"><div><div class="card-title">Свойства сервера</div>' +
      '<div class="card-sub">' + esc(ENGINE_LABEL[data.engine] || data.engine || '') + ' · изменения применяются после перезапуска</div></div>' +
      '<div class="card-actions"><button class="btn ghost small" type="button" data-act="settings-reload">Обновить</button></div></div>' +
      '<div class="card-body"><div class="form-grid">' + groups + '</div>' +
      (warnings.length ? '<div class="notice warn" style="margin-top:16px"><span class="n-icon">⚠</span><span>' + esc(warnings.join(' ')) + '</span></div>' : '') +
      '</div></div>' +

      '<div class="card"><div class="card-head"><div><div class="card-title">Панель</div>' +
      '<div class="card-sub">Название мира и адрес, который видят игроки</div></div></div>' +
      '<div class="card-body"><div class="form-grid">' +
      '<div class="field"><label for="panelName">Название мира</label>' +
      '<input class="input" id="panelName" type="text" data-panel="name" value="' + esc(panel.name || '') + '">' +
      '<div class="hint">Показывается в шапке панели и на странице для игроков.</div></div>' +
      '<div class="field"><label for="panelHost">Публичный адрес</label>' +
      '<input class="input" id="panelHost" type="text" data-panel="public_host" value="' + esc(panel.public_host || '') + '" placeholder="play.example.com">' +
      '<div class="field"><label for="panelDescription">Описание для игроков</label>' +
      '<textarea class="input" id="panelDescription" rows="3" data-panel="description" placeholder="Пара слов о мире">' + esc(panel.description || '') + '</textarea>' +
      '<p class="help">Показывается на публичной странице для игроков.</p></div>' +
      '<div class="field"><label for="panelDiscord">Discord</label>' +
      '<input class="input" id="panelDiscord" type="url" data-panel="discord_url" value="' + esc(panel.discord_url || '') + '" placeholder="https://discord.gg/...">' +
      '<p class="help">Необязательно. Ссылка появится на странице для игроков.</p></div>' +
      '<div class="hint">Домен или IP, по которому игроки подключаются к серверу.</div></div>' +
      '</div></div></div>' +

      '<div class="row-actions"><button class="btn primary" type="submit" id="settingsSave">Сохранить настройки</button>' +
      '<span class="hint">Пароль администратора здесь не меняется.</span></div>' +
      '<p class="form-error" id="settingsError" hidden></p>' +
      '</form>';

    var form = $('#settingsForm');
    $$('.switch input', form).forEach(function (cb) {
      cb.addEventListener('change', function () {
        var t = cb.parentNode.querySelector('.switch-text');
        if (t) t.textContent = cb.checked ? 'Включено' : 'Выключено';
      });
    });
    var reload = $('[data-act="settings-reload"]', body);
    if (reload) reload.addEventListener('click', loadSettings);
    form.addEventListener('submit', function (ev) { ev.preventDefault(); saveSettings(form); });
  }

  async function saveSettings(form) {
    var err = $('#settingsError');
    var btn = $('#settingsSave');
    err.hidden = true;
    var props = {};
    var bad = null;
    $$('[data-key]', form).forEach(function (input) {
      var key = input.dataset.key;
      var type = input.dataset.type;
      if (type === 'bool') {
        props[key] = !!input.checked;
      } else if (type === 'int') {
        var raw = input.value.trim();
        var num = Number(raw);
        if (raw === '' || !isFinite(num) || Math.floor(num) !== num) {
          bad = bad || ('Поле «' + key + '» должно быть целым числом.');
          return;
        }
        props[key] = num;
      } else {
        props[key] = input.value;
      }
    });
    if (bad) {
      err.textContent = bad;
      err.hidden = false;
      return;
    }
    var panel = {
      name: $('#panelName', form).value.trim(),
      public_host: $('#panelHost', form).value.trim(),
      description: ($('#panelDescription', form) || {}).value ? $('#panelDescription', form).value.trim() : '',
      discord_url: ($('#panelDiscord', form) || {}).value ? $('#panelDiscord', form).value.trim() : ''
    };
    btn.disabled = true;
    btn.textContent = 'Сохраняем…';
    try {
      await api('/api/settings', { method: 'PUT', body: { props: props, panel: panel } });
      toast('Настройки сохранены', 'ok');
      await loadOverview(true);
      renderHeader(state.data || {});
      await loadSettings();
    } catch (e) {
      err.textContent = e.message;
      err.hidden = false;
    } finally {
      btn.disabled = false;
      btn.textContent = 'Сохранить настройки';
    }
  }

  /* ---------------- игроки ---------------- */

  function entryName(e) {
    if (e == null) return '';
    if (typeof e === 'string') return e;
    return e.name || e.id || String(e);
  }

  function entryXuid(e) {
    if (e && typeof e === 'object') return e.xuid || e.id || '';
    return '';
  }

  async function loadPlayers() {
    var body = $('#playersBody');
    if (!body) return;
    try {
      var data = await api('/api/players');
      state.players = data;
      renderPlayers(data);
    } catch (e) {
      if (e.status === 401) { showLogin(); return; }
      body.innerHTML = errorCard(e, 'players');
      bindRetry();
    }
  }

  function renderPlayers(data) {
    var body = $('#playersBody');
    if (!body) return;
    var engine = (state.data && state.data.engine) || 'java';
    var bedrock = engine === 'bedrock';
    var online = data.online || [];
    var allow = data.allow || [];
    var priv = data.privileged || [];
    var banned = data.banned || [];

    var html = '';

    html += '<div class="card"><div class="card-head"><div><div class="card-title">Игроки онлайн</div>' +
      '<div class="card-sub">' + (online.length ? online.length + ' в игре' : 'Сейчас никого') + '</div></div>' +
      '<div class="card-actions"><button class="btn ghost small" type="button" data-act="players-reload">Обновить</button></div></div>';
    if (online.length) {
      html += '<div class="list">' + online.map(function (p) {
        var nm = entryName(p);
        return '<div class="list-item"><span class="avatar">' + esc(String(nm).slice(0, 2)) + '</span>' +
          '<div class="item-main"><div class="item-name">' + esc(nm) + '</div>' +
          (entryXuid(p) ? '<div class="item-meta mono">' + esc(entryXuid(p)) + '</div>' : '') + '</div>' +
          '<div class="item-actions">' +
          '<button class="btn small" type="button" data-player-act="op" data-name="' + esc(nm) + '" data-xuid="' + esc(entryXuid(p)) + '">Дать OP</button>' +
          '<button class="btn small danger" type="button" data-player-act="kick" data-name="' + esc(nm) + '">Кикнуть</button>' +
          '</div></div>';
      }).join('') + '</div>';
    } else {
      html += emptyState('☺', 'Никого нет в игре', 'Список обновится при следующей загрузке вкладки.');
    }
    html += '</div>';

    html += '<div class="card"><div class="card-head"><div><div class="card-title">Допуск на сервер</div>' +
      '<div class="card-sub">Кому разрешено подключаться' + (bedrock ? ' · для Bedrock нужен XUID' : '') + '</div></div></div>' +
      '<div class="card-body"><form class="row-actions" id="allowForm" autocomplete="off">' +
      '<input class="input" id="allowName" type="text" placeholder="Ник игрока" aria-label="Ник игрока" style="flex:1 1 200px;width:auto">' +
      (bedrock ? '<input class="input" id="allowXuid" type="text" placeholder="XUID" aria-label="XUID" style="flex:0 1 200px;width:auto">' : '') +
      '<button class="btn primary" type="submit">Разрешить</button></form>' +
      '<p class="form-error" id="allowError" hidden style="margin-top:10px"></p></div>';
    if (allow.length) {
      html += '<div class="list">' + allow.map(function (e) {
        var nm = entryName(e);
        var isOp = priv.some(function (p) { return entryName(p).toLowerCase() === nm.toLowerCase(); });
        return '<div class="list-item"><div class="item-main"><div class="item-name">' + esc(nm) + '</div>' +
          (entryXuid(e) ? '<div class="item-meta mono">' + esc(entryXuid(e)) + '</div>' : '') + '</div>' +
          '<div class="item-actions">' +
          (isOp ? '<span class="chip accent">OP</span>'
            : '<button class="btn small" type="button" data-player-act="op" data-name="' + esc(nm) + '" data-xuid="' + esc(entryXuid(e)) + '">Дать OP</button>') +
          '<button class="btn small danger" type="button" data-player-act="unallow" data-name="' + esc(nm) + '">Убрать</button>' +
          '</div></div>';
      }).join('') + '</div>';
    } else {
      html += emptyState('✚', 'Список допуска пуст', 'Добавьте ники игроков, которым можно заходить.');
    }
    html += '</div>';

    html += '<div class="grid two">';

    html += '<div class="card"><div class="card-head"><div><div class="card-title">Операторы</div>' +
      '<div class="card-sub">Могут использовать команды</div></div></div>';
    if (priv.length) {
      html += '<div class="list">' + priv.map(function (e) {
        var nm = entryName(e);
        return '<div class="list-item"><div class="item-main"><div class="item-name">' + esc(nm) + '</div></div>' +
          '<div class="item-actions"><button class="btn small danger" type="button" data-player-act="deop" data-name="' + esc(nm) + '">Снять OP</button></div></div>';
      }).join('') + '</div>';
    } else {
      html += emptyState('★', 'Операторов нет', 'Выдайте OP игроку из списка допуска.');
    }
    html += '</div>';

    html += '<div class="card"><div class="card-head"><div><div class="card-title">Забанены</div>' +
      '<div class="card-sub">Не могут подключаться</div></div></div>';
    if (banned.length) {
      html += '<div class="list">' + banned.map(function (e) {
        var nm = entryName(e);
        return '<div class="list-item"><div class="item-main"><div class="item-name">' + esc(nm) + '</div></div>' +
          '<div class="item-actions"><button class="btn small" type="button" data-player-act="unban" data-name="' + esc(nm) + '">Разбанить</button></div></div>';
      }).join('') + '</div>';
    } else {
      html += emptyState('✓', 'Никто не забанен', 'Хорошие новости.');
    }
    html += '</div>';

    html += '</div>';

    body.innerHTML = html;
    bindPlayers(bedrock);
  }

  function bindPlayers(bedrock) {
    var reload = $('[data-act="players-reload"]');
    if (reload) reload.addEventListener('click', loadPlayers);

    $$('[data-player-act]').forEach(function (btn) {
      btn.addEventListener('click', async function () {
        var act = btn.dataset.playerAct;
        var name = btn.dataset.name;
        var xuid = btn.dataset.xuid || '';
        if (act === 'kick') {
          var ok = await confirmAction('Кикнуть игрока?', name + ' будет отключён от сервера.', 'Кикнуть');
          if (!ok) return;
        }
        if (act === 'deop') {
          var ok2 = await confirmAction('Снять права оператора?', name + ' больше не сможет использовать команды.', 'Снять OP');
          if (!ok2) return;
        }
        var body = { action: act, name: name };
        if (xuid) body.xuid = xuid;
        btn.disabled = true;
        try {
          await api('/api/players', { method: 'POST', body: body });
          toast('Готово: ' + act + ' ' + name, 'ok');
          await loadPlayers();
        } catch (e) {
          toast(e.message, 'err');
          btn.disabled = false;
        }
      });
    });

    var form = $('#allowForm');
    if (!form) return;
    form.addEventListener('submit', async function (ev) {
      ev.preventDefault();
      var err = $('#allowError');
      err.hidden = true;
      var name = $('#allowName').value.trim();
      var xuidInput = $('#allowXuid');
      var xuid = xuidInput ? xuidInput.value.trim() : '';
      if (!name) {
        err.textContent = 'Введите ник игрока.';
        err.hidden = false;
        return;
      }
      if (bedrock && !xuid) {
        err.textContent = 'Для Bedrock нужен XUID игрока — его видно в логах после первой попытки входа.';
        err.hidden = false;
        return;
      }
      var body = { action: 'allow', name: name };
      if (xuid) body.xuid = xuid;
      var btn = form.querySelector('button[type="submit"]');
      btn.disabled = true;
      try {
        await api('/api/players', { method: 'POST', body: body });
        toast(name + ' добавлен в допуск', 'ok');
        await loadPlayers();
      } catch (e) {
        err.textContent = e.message;
        err.hidden = false;
        btn.disabled = false;
      }
    });
  }

  /* ---------------- бэкапы ---------------- */

  async function loadBackups() {
    var body = $('#backupsBody');
    if (!body) return;
    try {
      var data = await api('/api/backups');
      state.backups = data;
      renderBackups(data);
    } catch (e) {
      if (e.status === 401) { showLogin(); return; }
      body.innerHTML = errorCard(e, 'backups');
      bindRetry();
    }
  }

  function renderBackups(data) {
    var body = $('#backupsBody');
    if (!body) return;
    var list = (data.backups || []).slice().sort(function (a, b) { return toMs(b.mtime) - toMs(a.mtime); });

    var html = '<div class="card"><div class="card-head"><div><div class="card-title">Резервные копии</div>' +
      '<div class="card-sub">' + (list.length ? list.length + ' ' + plural(list.length, 'копия', 'копии', 'копий') : 'Пока нет ни одной копии') + '</div></div>' +
      '<div class="card-actions"><button class="btn ghost small" type="button" data-act="backups-reload">Обновить</button></div></div>' +
      '<div class="card-body"><form class="row-actions" id="backupForm" autocomplete="off">' +
      '<input class="input" id="backupName" type="text" placeholder="Имя копии (необязательно)" aria-label="Имя копии" style="flex:1 1 240px;width:auto">' +
      '<button class="btn primary" type="submit" id="backupCreate">Создать копию</button>' +
      '<span class="hint">Создание может занять несколько минут — прогресс виден в консоли.</span>' +
      '</form><p class="form-error" id="backupError" hidden style="margin-top:10px"></p></div>';

    if (list.length) {
      html += '<div class="list">' + list.map(function (b) {
        return '<div class="list-item"><span class="avatar" aria-hidden="true">▤</span>' +
          '<div class="item-main"><div class="item-name" title="' + esc(b.name) + '">' + esc(b.name) + '</div>' +
          '<div class="item-meta">' + esc(fmtBytes(b.size)) + ' · ' + esc(fmtDateTime(b.mtime)) + '</div></div>' +
          '<div class="item-actions">' +
          '<button class="btn small" type="button" data-backup-act="restore" data-name="' + esc(b.name) + '">Восстановить</button>' +
          '<button class="btn small danger" type="button" data-backup-act="delete" data-name="' + esc(b.name) + '">Удалить</button>' +
          '</div></div>';
      }).join('') + '</div>';
    } else {
      html += emptyState('▤', 'Копий пока нет', 'Создайте первую копию перед обновлением или крупными изменениями.');
    }
    html += '</div>';

    body.innerHTML = html;

    var reload = $('[data-act="backups-reload"]');
    if (reload) reload.addEventListener('click', loadBackups);

    var form = $('#backupForm');
    form.addEventListener('submit', async function (ev) {
      ev.preventDefault();
      var err = $('#backupError');
      var btn = $('#backupCreate');
      err.hidden = true;
      btn.disabled = true;
      btn.textContent = 'Создаём…';
      try {
        var nameInput = $('#backupName');
        var payload = {};
        if (nameInput.value.trim()) payload.name = nameInput.value.trim();
        await api('/api/backups', { method: 'POST', body: payload });
        toast('Копия создаётся — следите за консолью', 'ok');
        nameInput.value = '';
        setTimeout(loadBackups, 1500);
      } catch (e) {
        err.textContent = e.message;
        err.hidden = false;
      } finally {
        btn.disabled = false;
        btn.textContent = 'Создать копию';
      }
    });

    $$('[data-backup-act]').forEach(function (btn) {
      btn.addEventListener('click', async function () {
        var act = btn.dataset.backupAct;
        var name = btn.dataset.name;
        if (act === 'restore') {
          var ok = await confirmAction('Восстановить копию?', 'Текущий мир будет заменён копией «' + name + '». Сервер должен быть остановлен, иначе восстановление может не удаться.', 'Восстановить');
          if (!ok) return;
        } else {
          var ok2 = await confirmAction('Удалить копию?', 'Копия «' + name + '» будет удалена безвозвратно.', 'Удалить');
          if (!ok2) return;
        }
        btn.disabled = true;
        try {
          if (act === 'restore') {
            await api('/api/backups/restore', { method: 'POST', body: { name: name } });
            toast('Восстановление запущено', 'ok');
          } else {
            await api('/api/backups?name=' + encodeURIComponent(name), { method: 'DELETE' });
            toast('Копия удалена', 'ok');
          }
          await loadBackups();
        } catch (e) {
          toast(e.message, 'err');
          btn.disabled = false;
        }
      });
    });
  }

  /* ---------------- задачи ---------------- */

  async function loadTasks() {
    var body = $('#tasksBody');
    if (!body) return;
    try {
      var data = await api('/api/tasks');
      state.tasks = data;
      renderTasks(data);
    } catch (e) {
      if (e.status === 401) { showLogin(); return; }
      body.innerHTML = errorCard(e, 'tasks');
      bindRetry();
    }
  }

  function plural(n, one, few, many) {
    var m10 = n % 10;
    var m100 = n % 100;
    if (m10 === 1 && m100 !== 11) return one;
    if (m10 >= 2 && m10 <= 4 && (m100 < 10 || m100 >= 20)) return few;
    return many;
  }

  function fmtInterval(min) {
    var n = Number(min) || 0;
    if (n < 60) return 'каждые ' + n + ' мин';
    if (n % 60 === 0) {
      var h = n / 60;
      return 'каждые ' + h + ' ' + plural(h, 'час', 'часа', 'часов');
    }
    return 'каждые ' + n + ' мин';
  }

  function taskArgsText(args) {
    if (args == null) return '';
    if (typeof args === 'string') return args;
    if (Array.isArray(args)) return args.join(' ');
    if (typeof args === 'object') {
      if (!Object.keys(args).length) return '';
      return args.command || args.text || JSON.stringify(args);
    }
    return String(args);
  }

  function renderTasks(data) {
    var body = $('#tasksBody');
    if (!body) return;
    var list = data.tasks || [];

    var html = '<div class="card"><div class="card-head"><div><div class="card-title">Задачи по расписанию</div>' +
      '<div class="card-sub">' + (list.length ? list.length + ' ' + plural(list.length, 'задача', 'задачи', 'задач') : 'Расписание пустое') + '</div></div>' +
      '<div class="card-actions"><button class="btn ghost small" type="button" data-act="tasks-reload">Обновить</button></div></div>';

    if (list.length) {
      html += '<div class="list">' + list.map(function (t) {
        var kindLabel = t.kind === 'backup' ? 'Бэкап' : t.kind === 'restart' ? 'Перезапуск' : 'Команда';
        var meta = [fmtInterval(t.every_minutes), t.wait_empty ? 'ждёт пустой сервер' : null,
          t.last_run ? 'последний запуск ' + fmtDateTime(t.last_run) : 'ещё не запускалась'].filter(Boolean).join(' · ');
        var argText = taskArgsText(t.args);
        return '<div class="list-item"><div class="item-main">' +
          '<div class="item-name">' + esc(t.name || kindLabel) + ' <span class="chip">' + esc(kindLabel) + '</span></div>' +
          '<div class="item-meta">' + esc(meta) + (argText ? ' · ' + esc(argText) : '') + '</div></div>' +
          '<div class="item-actions">' +
          '<span class="chip' + (t.enabled ? ' accent' : '') + '">' + (t.enabled ? 'включена' : 'выключена') + '</span>' +
          '<button class="btn small danger" type="button" data-task-del="' + esc(t.id) + '" data-name="' + esc(t.name || kindLabel) + '">Удалить</button>' +
          '</div></div>';
      }).join('') + '</div>';
    } else {
      html += emptyState('◷', 'Задач нет', 'Настройте автоматические бэкапы или перезапуск по ночам.');
    }

    html += '<div class="card-body" style="border-top:1px solid var(--line)"><form id="taskForm" class="stack" novalidate>' +
      '<div class="card-title">Новая задача</div>' +
      '<div class="form-grid">' +
      '<div class="field"><label for="taskKind">Тип</label><div class="select-wrap"><select class="select" id="taskKind">' +
      '<option value="backup">Бэкап</option><option value="restart">Перезапуск</option><option value="command">Команда</option>' +
      '</select></div><div class="hint">Бэкап сохраняет мир, перезапуск — мягко перезапускает сервер.</div></div>' +
      '<div class="field"><label for="taskEvery">Интервал, минут</label>' +
      '<input class="input" id="taskEvery" type="number" min="1" step="1" value="60" required>' +
      '<div class="hint">Как часто выполнять задачу.</div></div>' +
      '<div class="field"><label for="taskName">Название (необязательно)</label>' +
      '<input class="input" id="taskName" type="text" placeholder="Ночной бэкап"></div>' +
      '<div class="field" id="taskArgsField" hidden><label for="taskCommand">Команда</label>' +
      '<input class="input" id="taskCommand" type="text" placeholder="say Сервер перезапустится через 5 минут" spellcheck="false">' +
      '<div class="hint">Без ведущего слэша.</div></div>' +
      '</div>' +
      '<label class="switch"><input type="checkbox" id="taskWaitEmpty" checked><span class="track" aria-hidden="true"></span>' +
      '<span class="switch-text">Ждать, пока на сервере не останется игроков</span></label>' +
      '<p class="form-error" id="taskError" hidden></p>' +
      '<div class="row-actions"><button class="btn primary" type="submit" id="taskCreate">Создать задачу</button></div>' +
      '</form></div></div>';

    body.innerHTML = html;

    var reload = $('[data-act="tasks-reload"]');
    if (reload) reload.addEventListener('click', loadTasks);

    var kind = $('#taskKind');
    kind.addEventListener('change', function () {
      $('#taskArgsField').hidden = kind.value !== 'command';
    });

    $$('[data-task-del]').forEach(function (btn) {
      btn.addEventListener('click', async function () {
        var ok = await confirmAction('Удалить задачу?', '«' + btn.dataset.name + '» больше не будет выполняться.', 'Удалить');
        if (!ok) return;
        btn.disabled = true;
        try {
          await api('/api/tasks?id=' + encodeURIComponent(btn.dataset.taskDel), { method: 'DELETE' });
          toast('Задача удалена', 'ok');
          await loadTasks();
        } catch (e) {
          toast(e.message, 'err');
          btn.disabled = false;
        }
      });
    });

    $('#taskForm').addEventListener('submit', async function (ev) {
      ev.preventDefault();
      var err = $('#taskError');
      var btn = $('#taskCreate');
      err.hidden = true;
      var every = Number($('#taskEvery').value);
      if (!isFinite(every) || every < 1 || Math.floor(every) !== every) {
        err.textContent = 'Интервал должен быть целым числом минут (не меньше 1).';
        err.hidden = false;
        return;
      }
      var payload = {
        kind: kind.value,
        every_minutes: every,
        wait_empty: $('#taskWaitEmpty').checked
      };
      var name = $('#taskName').value.trim();
      if (name) payload.name = name;
      if (kind.value === 'command') {
        var cmd = $('#taskCommand').value.trim();
        if (!cmd) {
          err.textContent = 'Введите команду для задачи.';
          err.hidden = false;
          return;
        }
        payload.args = cmd;
      }
      btn.disabled = true;
      btn.textContent = 'Создаём…';
      try {
        await api('/api/tasks', { method: 'POST', body: payload });
        toast('Задача создана', 'ok');
        await loadTasks();
      } catch (e) {
        err.textContent = e.message;
        err.hidden = false;
      } finally {
        btn.disabled = false;
        btn.textContent = 'Создать задачу';
      }
    });
  }

  /* ---------------- обновления ---------------- */

  async function loadVersions() {
    var body = $('#updatesBody');
    if (!body) return;
    try {
      var data = await api('/api/versions');
      state.versions = data;
      renderVersions(data);
    } catch (e) {
      if (e.status === 401) { showLogin(); return; }
      body.innerHTML = errorCard(e, 'updates');
      bindRetry();
    }
  }

  function renderVersions(data) {
    var body = $('#updatesBody');
    if (!body) return;
    var current = state.data && state.data.server && state.data.server.version || '—';
    var available = data.available || '';
    var upToDate = available && String(available) === String(current);
    var engine = ENGINE_LABEL[data.engine] || data.engine || '';

    var html = '<div class="card"><div class="card-head"><div><div class="card-title">Обновления сервера</div>' +
      '<div class="card-sub">' + esc(engine) + '</div></div>' +
      '<div class="card-actions"><button class="btn ghost small" type="button" data-act="updates-reload">Проверить снова</button></div></div>' +
      '<div class="card-body stack">' +
      '<div class="grid two">' +
      '<div class="stat"><div class="stat-label">Установлена</div><div class="stat-value mono" style="font-size:20px">' + esc(current) + '</div>' +
      '<div class="stat-note">Текущая версия сервера</div></div>' +
      '<div class="stat"><div class="stat-label">Доступна</div><div class="stat-value mono" style="font-size:20px">' + esc(available || 'неизвестно') + '</div>' +
      '<div class="stat-note">' + (upToDate ? 'Обновление не нужно' : available ? 'Можно обновить' : 'Не удалось получить список версий') + '</div></div>' +
      '</div>';

    if (data.error) {
      html += '<div class="notice warn"><span class="n-icon">⚠</span><span>' + esc(data.error) + '</span></div>';
    }

    html += '<div class="row-actions">' +
      '<button class="btn primary" type="button" id="installUpdate"' + (available ? '' : ' disabled') + '>' +
      (upToDate ? 'Переустановить ' + esc(current) : 'Установить ' + esc(available || 'версию')) + '</button>' +
      '<span class="hint">Установка идёт в фоне: прогресс виден в консоли и событиях. Перед обновлением сделайте бэкап.</span>' +
      '</div>' +
      '<div class="field" style="max-width:320px"><label for="customVersion">Другая версия</label>' +
      '<input class="input" id="customVersion" type="text" placeholder="например, ' + esc(available || '1.21.4') + '"></div>' +
      '<p class="form-error" id="updateError" hidden></p>' +
      '</div></div>';

    body.innerHTML = html;

    var reload = $('[data-act="updates-reload"]');
    if (reload) reload.addEventListener('click', loadVersions);

    $('#installUpdate').addEventListener('click', async function () {
      var custom = $('#customVersion').value.trim();
      var version = custom || available || '';
      var ok = await confirmAction('Установить сервер?',
        version ? 'Будет установлена версия ' + version + '. Сервер перезапустится, игроки будут отключены.' : 'Сервер будет обновлён до последней версии.',
        'Установить');
      if (!ok) return;
      var err = $('#updateError');
      err.hidden = true;
      var btn = $('#installUpdate');
      btn.disabled = true;
      btn.textContent = 'Запускаем установку…';
      try {
        var payload = version ? { version: version } : {};
        await api('/api/update', { method: 'POST', body: payload });
        toast('Установка запущена — следите за консолью', 'ok');
        setTimeout(function () { loadVersions(); loadOverview(true); }, 2000);
      } catch (e) {
        err.textContent = e.message;
        err.hidden = false;
        btn.disabled = false;
        btn.textContent = 'Повторить установку';
      }
    });
  }

  /* ---------------- запуск ---------------- */

  async function boot(afterLogin) {
    initLogin();
    try {
      var d = await fetchState();
      if (d.configured === false) {
        location.replace('/setup.html');
        return;
      }
      hideLogin();
      setBanner(false);
      renderHeader(d);
      if (state.tab === 'overview') {
        renderOverview(d);
        stopTimers();
        timers.overview = setInterval(function () { loadOverview(true); }, 5000);
      }
    } catch (e) {
      if (e.status === 401) {
        showLogin();
        return;
      }
      setBanner(true);
      var body = $('#overviewBody');
      if (body) body.innerHTML = errorCard(e, 'overview');
      bindRetry();
    }
  }

  function initGlobalButtons() {
    var logout = $('#logoutBtn');
    if (logout) {
      logout.addEventListener('click', async function () {
        logout.disabled = true;
        try {
          await api('/api/logout', { method: 'POST' });
        } catch (e) { /* выходим в любом случае */ }
        stopTimers();
        state.data = null;
        state.consoleLastLine = null;
        showLogin();
        logout.disabled = false;
        toast('Вы вышли из панели', 'ok');
      });
    }
    window.addEventListener('online', function () { loadOverview(true); });
    document.addEventListener('visibilitychange', function () {
      if (!document.hidden && state.tab === 'overview') loadOverview(true);
    });
  }

  function start() {
    initTheme();
    initTabs();
    initConsoleForm();
    initConsoleButtons();
    initGlobalButtons();
    boot();
  }

  if (document.readyState === 'loading') {
    document.addEventListener('DOMContentLoaded', start);
  } else {
    start();
  }

  // Экспорт для отладки в консоли браузера (без секретов).
  window.CraftHearth = { reload: function () { loadOverview(); }, state: state };
})();
