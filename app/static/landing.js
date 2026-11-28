/* CraftHearth — публичная страница мира.
   Живые данные: GET /api/state каждые 10 секунд. Без зависимостей. */
(function () {
  'use strict';

  var THEME_KEY = 'ch-theme';
  var POLL_MS = 10000;
  var MAX_CHIPS = 12;

  function $(sel, root) { return (root || document).querySelector(sel); }
  function $$(sel, root) { return Array.prototype.slice.call((root || document).querySelectorAll(sel)); }

  var els = {
    themeBtn: $('#themeBtn'),
    themeIcon: $('#themeIcon'),
    themeMeta: $('meta[name="theme-color"]'),
    brandName: $('.brand-name'),
    address: $('#addressValue'),
    addressLarge: $('#addressValueLarge'),
    proto: $('#protoBadge'),
    heroEdition: $('#heroEdition'),
    connectEdition: $('#connectEdition'),
    heroDesc: $('#heroDesc'),
    heroPill: $('#heroPill'),
    heroStatusText: $('#heroStatusText'),
    heroPlayers: $('#heroPlayers'),
    heroVersion: $('#heroVersion'),
    statStatus: $('#statStatus'),
    statPlayers: $('#statPlayers'),
    statVersion: $('#statVersion'),
    statEdition: $('#statEdition'),
    playerList: $('#playerList'),
    addrHint: $('#addrHint'),
    variantBedrock: $('#variantBedrock'),
    variantJava: $('#variantJava'),
    toast: $('#toast'),
    versionNodes: $$('.js-server-version'),
    discordSlots: $$('.discord-slot')
  };

  var currentAddress = '';
  var currentEngine = '';
  var state = null;

  /* ---------- тема ---------- */
  function themeMetaColor(theme) {
    if (els.themeMeta) els.themeMeta.setAttribute('content', theme === 'light' ? '#b9dff5' : '#0b1224');
  }

  function syncThemeUi() {
    var light = document.documentElement.dataset.theme === 'light';
    if (els.themeIcon) els.themeIcon.textContent = light ? '☀' : '☾';
    if (els.themeBtn) {
      els.themeBtn.setAttribute('aria-label', light ? 'Включить ночную тему' : 'Включить дневную тему');
      els.themeBtn.setAttribute('title', light ? 'Ночная тема' : 'Дневная тема');
    }
    themeMetaColor(light ? 'light' : 'dark');
  }

  if (els.themeBtn) {
    els.themeBtn.addEventListener('click', function () {
      var next = document.documentElement.dataset.theme === 'light' ? 'dark' : 'light';
      document.documentElement.dataset.theme = next;
      try { localStorage.setItem(THEME_KEY, next); } catch (e) {}
      syncThemeUi();
    });
  }

  syncThemeUi();

  /* ---------- утилиты ---------- */
  function setText(node, value) {
    if (node && node.textContent !== value) node.textContent = value;
  }

  function isReal(value) {
    var text = String(value == null ? '' : value).trim();
    return text !== '' && text !== '—' && text.indexOf('{{') === -1;
  }

  function plural(n, one, few, many) {
    var m10 = Math.abs(n) % 10;
    var m100 = Math.abs(n) % 100;
    if (m10 === 1 && m100 !== 11) return one;
    if (m10 >= 2 && m10 <= 4 && (m100 < 12 || m100 > 14)) return few;
    return many;
  }

  function engineName(engine) {
    if (engine === 'java') return 'Java Edition';
    if (engine === 'bedrock') return 'Bedrock Edition';
    return '';
  }

  function addressOf(data) {
    var srv = data.server || {};
    var host = String(data.public_host || '').trim();
    if (!host) return '';
    var port = data.port || srv.port;
    return port ? host + ':' + port : host;
  }

  /* ---------- тост ---------- */
  var toastTimer = null;

  function toast(message) {
    if (!els.toast) return;
    els.toast.textContent = message;
    els.toast.classList.add('is-visible');
    if (toastTimer) clearTimeout(toastTimer);
    toastTimer = setTimeout(function () {
      els.toast.classList.remove('is-visible');
    }, 2000);
  }

  /* ---------- копирование ---------- */
  function copyText(text) {
    if (navigator.clipboard && window.isSecureContext) {
      return navigator.clipboard.writeText(text);
    }
    return new Promise(function (resolve, reject) {
      var ta = document.createElement('textarea');
      ta.value = text;
      ta.setAttribute('readonly', '');
      ta.style.position = 'fixed';
      ta.style.top = '-1000px';
      ta.style.opacity = '0';
      document.body.appendChild(ta);
      ta.select();
      var ok = false;
      try { ok = document.execCommand('copy'); } catch (e) { ok = false; }
      document.body.removeChild(ta);
      if (ok) resolve(); else reject(new Error('copy failed'));
    });
  }

  function currentAddressText() {
    if (isReal(currentAddress)) return currentAddress;
    var fallback = els.address && isReal(els.address.textContent) ? els.address.textContent.trim() : '';
    return fallback;
  }

  $$('.js-copy').forEach(function (btn) {
    btn.addEventListener('click', function () {
      var text = currentAddressText();
      if (!text) {
        toast('Адрес пока неизвестен');
        return;
      }
      copyText(text).then(function () {
        toast('Скопировано');
      }).catch(function () {
        toast('Не удалось скопировать');
      });
    });
  });

  /* ---------- описание, Discord ---------- */
  function cleanEmptyBlocks() {
    $$('.js-description').forEach(function (node) {
      if (!node.textContent.trim()) node.hidden = true;
    });
    els.discordSlots.forEach(function (slot) {
      if (!slot.children.length && !slot.textContent.trim()) slot.hidden = true;
    });
  }

  function renderDiscord(url) {
    if (!url) return;
    els.discordSlots.forEach(function (slot) {
      if (slot.querySelector('a')) { slot.hidden = false; return; }
      var a = document.createElement('a');
      a.className = 'button';
      a.href = url;
      a.target = '_blank';
      a.rel = 'noopener noreferrer';
      a.textContent = 'Мы в Discord';
      slot.appendChild(a);
      slot.hidden = false;
    });
  }

  /* ---------- вариант подключения ---------- */
  function applyVariant(engine) {
    if (engine !== 'bedrock' && engine !== 'java') return;
    if (currentEngine === engine) return;
    currentEngine = engine;

    var bedrockOn = engine === 'bedrock';
    if (els.variantBedrock) {
      els.variantBedrock.hidden = !bedrockOn;
      els.variantBedrock.classList.toggle('is-active', bedrockOn);
    }
    if (els.variantJava) {
      els.variantJava.hidden = bedrockOn;
      els.variantJava.classList.toggle('is-active', !bedrockOn);
    }
  }

  function initialVariant() {
    var label = (document.body.getAttribute('data-engine-label') || '').toLowerCase();
    if (label.indexOf('java') !== -1) applyVariant('java');
    else applyVariant('bedrock');
  }

  /* ---------- отрисовка состояния ---------- */
  function setAddress(address, protocol) {
    currentAddress = address || '';
    var display = address && address.trim() ? address : 'Адрес скоро появится';
    setText(els.address, display);
    setText(els.addressLarge, display);
    $$('.inline-addr').forEach(function (node) {
      setText(node, address || 'адрес');
    });
    if (protocol && els.proto) {
      els.proto.textContent = protocol;
      els.proto.hidden = false;
    }
  }

  function setPill(mode, label) {
    if (!els.heroPill) return;
    els.heroPill.classList.remove('is-on', 'is-soft');
    if (mode === 'on') els.heroPill.classList.add('is-on');
    if (mode === 'soft') els.heroPill.classList.add('is-soft');
    setText(els.heroStatusText, label);
  }

  function renderPlayers(list) {
    if (!els.playerList) return;
    var names = (list || []).map(function (p) {
      return String((p && (p.name || p.id)) || '').trim();
    }).filter(Boolean).slice(0, MAX_CHIPS);

    if (!names.length) {
      els.playerList.hidden = true;
      els.playerList.innerHTML = '';
      return;
    }
    els.playerList.innerHTML = '';
    names.forEach(function (name) {
      var li = document.createElement('li');
      li.textContent = name;
      els.playerList.appendChild(li);
    });
    els.playerList.hidden = false;
  }

  function render(data) {
    state = data;
    var configured = !!data.configured;
    var srv = data.server || {};
    var engine = data.engine || srv.engine || '';
    var running = !!srv.running;
    var players = Array.isArray(srv.players) ? srv.players : [];
    var version = srv.version ? String(srv.version) : '';
    var edition = engineName(engine);

    if (edition) {
      setText(els.heroEdition, edition);
      setText(els.connectEdition, edition);
      setText(els.statEdition, edition);
    }

    applyVariant(engine);
    renderDiscord(data.discord_url || '');

    var address = addressOf(data);
    if (address) setAddress(address, data.protocol || srv.protocol || '');
    else if (!isReal(currentAddress)) setAddress('', '');

    setText(els.statVersion, version || '—');
    setText(els.heroVersion, version ? 'версия ' + version : 'версия —');
    els.versionNodes.forEach(function (node) { setText(node, version || 'та же, что на сервере'); });

    if (!configured) {
      setPill('soft', 'мир готовится');
      setText(els.statStatus, 'Готовится');
      setText(els.statPlayers, '—');
      setText(els.heroPlayers, 'скоро откроется');
      if (els.addrHint) els.addrHint.textContent = 'Мир ещё настраивают — адрес появится здесь.';
      renderPlayers([]);
      return;
    }

    if (running) {
      setPill('on', 'онлайн');
      setText(els.statStatus, 'В сети');
      setText(els.statPlayers, players.length ? String(players.length) : '0');
      setText(els.heroPlayers, players.length
        ? players.length + ' ' + plural(players.length, 'игрок', 'игрока', 'игроков')
        : 'пока никого — заходите первым');
      if (els.addrHint) els.addrHint.textContent = 'Сервер открыт: добавьте адрес в список серверов и заходите.';
      renderPlayers(players);
    } else {
      setPill('soft', 'оффлайн');
      setText(els.statStatus, 'Мир отдыхает');
      setText(els.statPlayers, '—');
      setText(els.heroPlayers, 'мир сейчас спит');
      if (els.addrHint) els.addrHint.textContent = 'Мир иногда отдыхает. Адрес не меняется — попробуйте позже.';
      renderPlayers([]);
    }
  }

  function fail() {
    setPill('soft', 'нет связи');
    setText(els.statStatus, 'Нет связи');
    setText(els.statPlayers, '—');
    setText(els.heroPlayers, 'данные обновятся сами');
    if (!isReal(currentAddress)) {
      setText(els.address, 'Адрес скоро появится');
      setText(els.addressLarge, 'Адрес скоро появится');
    }
  }

  /* ---------- опрос ---------- */
  var inFlight = false;

  function load() {
    if (document.hidden || inFlight) return;
    inFlight = true;
    fetch('/api/state', { credentials: 'same-origin', headers: { 'Accept': 'application/json' }, cache: 'no-store' })
      .then(function (res) {
        if (!res.ok) throw new Error('HTTP ' + res.status);
        return res.json();
      })
      .then(render)
      .catch(fail)
      .then(function () { inFlight = false; });
  }

  initialVariant();
  cleanEmptyBlocks();

  if (!els.address || !isReal(els.address.textContent)) {
    setAddress('', '');
  } else {
    currentAddress = els.address.textContent.trim();
  }

  load();
  setInterval(load, POLL_MS);
})();
