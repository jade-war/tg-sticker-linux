(function (MAN) {
  try {
    if (document.getElementById('qq-tg-sticker-host')) return 'exists';
    var host = document.createElement('div');
    host.id = 'qq-tg-sticker-host';
    host.style.cssText = 'position:fixed;right:0;bottom:0;z-index:2147483000;';
    var root = host.attachShadow({mode: 'open'});
    var packs = (MAN && MAN.packs) || [];
    var TAGS = (MAN && MAN.tags) || {};
    var ORDER_KEY = 'qq_tg_pack_order_v2';
    var RECENT_KEY = 'qq_tg_recent_v1';
    var HIDDEN_KEY = 'qq_tg_hidden_v3';
    var DEFAULT_HINT = '点一张贴纸 → 直接放进输入框（不会自动发送）';
    var style = [
      ':host{all:initial;',
      '--bg:#ffffff;--bg2:#f2f3f5;--bg3:#f6f7f8;--bg4:#fafbfc;',
      '--fg:#1a1a1a;--fg2:#444444;--muted:#8a8f99;--line:#e5e6e8;',
      '--cell:#f4f5f7;--cellHover:#e8f0fe;--active:#dbe8fd;',
      '--accent:#2aabee;--accent2:#1a73e8;--accentText:#1a73e8;',
      '--menuBg:#ffffff;--menuHover:#e8f0fe;--menuDanger:#d93025;',
      '--scroll:#c9ccd1;--toastBg:rgba(30,34,40,.92);--toastFg:#ffffff;',
      '--shadow:0 16px 48px rgba(0,0,0,.18);--shadowSoft:0 8px 24px rgba(0,0,0,.16)}',
      '@media (prefers-color-scheme: dark){',
      ':host{--bg:#17212b;--bg2:#0e1621;--bg3:#17212b;--bg4:#0e1621;',
      '--fg:#f5f5f5;--fg2:#c9d3dd;--muted:#708499;--line:#0f171f;',
      '--cell:#0e1621;--cellHover:#2b5278;--active:#2b5278;',
      '--accent2:#2aabee;--accentText:#6ab3f3;',
      '--menuBg:#202b36;--menuHover:#2b5278;--menuDanger:#ff8b8b;',
      '--scroll:#2b5278;--toastBg:rgba(14,22,33,.96);--toastFg:#e8eef4;',
      '--shadow:0 16px 48px rgba(0,0,0,.55);--shadowSoft:0 8px 24px rgba(0,0,0,.5)}}',
      '.fab{position:fixed;right:20px;bottom:100px;width:48px;height:48px;border-radius:50%;',
      'background:var(--accent);color:#fff;font:700 20px/48px "Segoe UI Emoji",system-ui,sans-serif;text-align:center;',
      'box-shadow:0 4px 16px rgba(42,171,238,.45);cursor:pointer;user-select:none;transition:transform .12s ease,background .12s ease}',
      '.fab:hover{background:#33b8f7;transform:scale(1.05)}',
      '.panel{position:fixed;right:20px;bottom:158px;width:530px;height:680px;display:none;',
      'flex-direction:column;background:var(--bg);border-radius:12px;overflow:hidden;',
      'box-shadow:var(--shadow);font:13px/1.4 -apple-system,"Segoe UI",system-ui,sans-serif;color:var(--fg)}',
      '.panel.open{display:flex}',
      '.hd{display:flex;align-items:center;gap:8px;padding:11px 14px 11px 28px;background:var(--bg3);border-bottom:1px solid var(--line);flex:0 0 auto}',
      '.hd .t{font-weight:600;font-size:14px;color:var(--fg)}',
      '.hd .n{color:var(--muted);font-size:12px}',
      '.hd .restore{cursor:pointer;color:var(--accentText);font-size:12px;padding:3px 8px;border-radius:8px}',
      '.hd .addBtn{margin-left:auto;cursor:pointer;color:var(--muted);font-size:16px;padding:2px 9px;border-radius:8px;font-weight:600}',
      '.hd .sync{cursor:pointer;color:var(--accentText);font-size:15px;padding:3px 8px;border-radius:8px;transition:background .12s,opacity .12s}',
      '.hd .sync:hover{background:var(--cellHover)}',
      '.hd .sync.off{opacity:.45}',
      '.hd .addBtn:hover{background:var(--cellHover);color:var(--fg)}',
      '.hd .restore:hover{background:var(--cellHover)}',
      '.hd .x{cursor:pointer;color:var(--muted);font-size:16px;padding:3px 8px;border-radius:8px;transition:background .12s}',
      '.hd .x:hover{background:var(--cellHover);color:var(--fg)}',
      '.menu{position:fixed;display:none;background:var(--menuBg);border:1px solid var(--line);border-radius:10px;padding:4px;z-index:99;box-shadow:var(--shadowSoft);min-width:150px}',
      '.menu.show{display:block}',
      '.menu .it{padding:7px 10px;border-radius:7px;color:var(--fg);font-size:12px;cursor:pointer;white-space:nowrap}',
      '.menu .it:hover{background:var(--menuHover)}',
      '.menu .it.danger{color:var(--menuDanger)}',
      '.menu .it.danger:hover{background:var(--menuHover)}',
      '.searchbar{flex:0 0 auto;display:flex;align-items:center;gap:8px;margin:8px 12px 2px;padding:0 10px;height:34px;border-radius:17px;background:var(--bg2)}',
      '.searchbar .ico{font-size:13px;color:var(--muted);flex:0 0 auto}',
      '.searchbar input{flex:1 1 auto;min-width:0;background:transparent;border:0;outline:0;color:var(--fg);font:13px system-ui,sans-serif}',
      '.searchbar input::placeholder{color:var(--muted)}',
      '.searchbar .clr{flex:0 0 auto;display:none;cursor:pointer;color:var(--muted);font-size:14px;padding:2px 4px;border-radius:8px}',
      '.searchbar .clr:hover{background:var(--cellHover);color:var(--fg)}',
      '.searchbar .acts{display:flex;align-items:center;gap:2px;flex:0 0 auto}',
      '.searchbar .act{font-size:13px;line-height:26px;width:26px;height:26px;border-radius:13px;text-align:center;cursor:pointer;opacity:.75;transition:background .12s,opacity .12s}',
      '.searchbar .act:hover{background:var(--cellHover);opacity:1}',
      '.searchbar .act.on{background:var(--active);opacity:1;box-shadow:0 0 0 1px var(--accent) inset}',
      '.scroll{flex:1 1 auto;overflow-y:auto;padding:6px 12px 12px}',
      '.scroll::-webkit-scrollbar{width:8px}',
      '.scroll::-webkit-scrollbar-thumb{background:var(--scroll);border-radius:4px}',
      '.scroll::-webkit-scrollbar-track{background:transparent}',
      '.sec{padding-top:8px}',
      '.sec-hd{display:flex;align-items:baseline;gap:8px;padding:8px 2px 6px;position:sticky;top:0;background:var(--bg);z-index:2}',
      '.sec-hd .cov{width:20px;height:20px;object-fit:contain;border-radius:4px;flex:0 0 auto}',
      '.sec-hd .nm{font-size:13px;font-weight:600;color:var(--fg)}',
      '.sec-hd .src{font-size:11px;color:var(--muted)}',
      '.sec-hd .cnt{font-size:11px;color:var(--muted);margin-left:auto}',
      '.grid{display:grid;grid-template-columns:repeat(auto-fill,minmax(86px,1fr));gap:8px}',
      '.cell{aspect-ratio:1;border-radius:10px;background:var(--cell);display:flex;align-items:center;justify-content:center;cursor:pointer;overflow:hidden;transition:background .12s,transform .12s;position:relative}',
      '.cell .tg{position:absolute;right:3px;bottom:2px;font-size:10px;line-height:1;opacity:.8;pointer-events:none;text-shadow:0 1px 2px rgba(0,0,0,.8)}',
      '.cell:hover{background:var(--cellHover);transform:scale(1.04)}',
      '.cell img{width:100%;height:100%;object-fit:contain}',
      '.empty{color:var(--muted);font-size:12px;padding:14px 2px}',
      '.resize{position:absolute;top:0;left:0;width:20px;height:20px;cursor:nwse-resize;z-index:70;border-top-left-radius:12px;opacity:.35}',
      '.resize:hover{opacity:.85}',
      '.resize:before{content:"";position:absolute;left:4px;top:4px;width:9px;height:9px;border-left:2px solid var(--muted);border-top:2px solid var(--muted);border-top-left-radius:6px}',
      '.resize:after{content:"";position:absolute;left:3px;top:9px;width:6px;height:6px;border-left:1px solid var(--muted);border-top:1px solid var(--muted)}',
      '.prog{position:absolute;left:12px;right:12px;bottom:74px;background:var(--bg2);border:1px solid var(--line);border-radius:10px;padding:8px 10px;display:none;z-index:60;box-shadow:var(--shadowSoft)}',
      '.prog.show{display:block}',
      '.prog .ptxt{font-size:12px;color:var(--fg);margin-bottom:6px;white-space:nowrap;overflow:hidden;text-overflow:ellipsis}',
      '.prog .pbar{height:5px;border-radius:3px;background:var(--line);overflow:hidden}',
      '.prog .pfill{height:100%;width:0;background:var(--accent);border-radius:3px;transition:width .2s ease}',
      '.bar{flex:0 0 auto;height:68px;display:flex;align-items:center;gap:8px;padding:0 12px;background:var(--bg2);border-top:1px solid var(--line);overflow-x:auto}',
      '.bar::-webkit-scrollbar{height:6px}',
      '.bar::-webkit-scrollbar-thumb{background:var(--scroll);border-radius:3px}',
      '.bar .bi{flex:0 0 48px;width:48px;height:48px;border-radius:12px;background:var(--cell);display:flex;align-items:center;justify-content:center;cursor:pointer;overflow:hidden;position:relative;transition:transform .1s,box-shadow .1s;user-select:none}',
      '.bar .bi:hover{transform:translateY(-2px)}',
      '.bar .bi img{width:40px;height:40px;object-fit:contain;pointer-events:none}',
      '.bar .bi.on{box-shadow:0 0 0 2px var(--accent) inset;background:var(--active)}',
      '.bar .bi.dragging{opacity:.6;z-index:10}',
      '.modal{position:absolute;inset:0;display:none;align-items:center;justify-content:center;background:rgba(0,0,0,.38);z-index:50}',
      '.modal.show{display:flex}',
      '.mbox{width:86%;background:var(--bg);border-radius:12px;padding:14px;box-shadow:var(--shadow)}',
      '.mtitle{font-size:13px;font-weight:600;color:var(--fg);margin-bottom:10px}',
      '.murl{width:100%;box-sizing:border-box;background:var(--bg2);border:1px solid var(--line);border-radius:8px;padding:8px 10px;color:var(--fg);outline:0;font:12px system-ui,sans-serif}',
      '.murl::placeholder{color:var(--muted)}',
      '.mbtns{display:flex;justify-content:flex-end;gap:8px;margin-top:12px;font-size:12px}',
      '.mbtns .mbtn{padding:6px 14px;border-radius:8px;cursor:pointer;color:var(--fg2);background:var(--bg2)}',
      '.mbtns .mbtn:hover{background:var(--cellHover)}',
      '.mbtns .mok{background:var(--accent);color:#fff}',
      '.mbtns .mok:hover{background:#33b8f7}',
      '.bigprev{position:fixed;z-index:2147483000;display:none;pointer-events:none;background:var(--bg2);border:1px solid var(--line);border-radius:12px;padding:6px;box-shadow:0 12px 36px rgba(0,0,0,.55)}',
      '.bigprev.show{display:block}',
      '.bigprev img{display:block;width:240px;height:240px;object-fit:contain}',
      '.toast{position:absolute;left:50%;bottom:86px;transform:translateX(-50%) translateY(8px);background:var(--toastBg);',
      'color:var(--toastFg);border-radius:10px;padding:7px 14px;font-size:12px;opacity:0;pointer-events:none;transition:opacity .18s,transform .18s;box-shadow:var(--shadowSoft);white-space:nowrap}',
      '.toast.show{opacity:1;transform:translateX(-50%) translateY(0)}'
    ].join('');
    root.innerHTML = '<style>' + style + '</style>' +
      '<div class="fab" title="TG 贴纸">😊</div>' +
      '<div class="panel">' +
        '<div class="hd"><span class="t">TG 贴纸</span><span class="n"></span><span class="addBtn" title="按链接添加贴纸包">＋</span><span class="sync off" title="同步 TG 账号贴纸（未授权）">⟳</span><span class="restore" title="恢复已删除分类" style="display:none">恢复</span><span class="x" title="收起">✕</span></div>' +
        '<div class="searchbar"><span class="ico">🔍</span><input type="text" placeholder="搜索贴纸 / 分类"><span class="acts"><span class="act" data-f="love" title="爱心相关">❤️</span><span class="act" data-f="like" title="点赞 / 赞同">👍</span><span class="act" data-f="dislike" title="反对 / 难受">👎</span><span class="act" data-f="party" title="庆祝 / 闪亮">🎉</span><span class="act" data-f="wave" title="挥手 / 打招呼">👋</span></span><span class="clr" title="清空">✕</span></div>' +
        '<div class="scroll"></div>' +
        '<div class="resize" title="拖动调整大小（双击还原）"></div>' +
        '<div class="prog"><div class="ptxt"></div><div class="pbar"><div class="pfill"></div></div></div>' +
        '<div class="bar"></div>' +
        '<div class="menu"></div><div class="toast"></div><div class="modal"><div class="mbox"><div class="mtitle">按链接添加贴纸包</div><input class="murl" placeholder="https://t.me/addstickers/xxx"><div class="mbtns"><span class="mbtn mcancel">取消</span><span class="mbtn mok">添加</span></div></div></div>' +
      '</div>';
    var fab = root.querySelector('.fab');
    var panel = root.querySelector('.panel');
    var scroller = root.querySelector('.scroll');
    var barEl = root.querySelector('.bar');
    var nEl = root.querySelector('.hd .n');
    var searchInput = root.querySelector('.searchbar input');
    var searchClear = root.querySelector('.searchbar .clr');
    var query = '';
    function applyQuery(v) {
      query = String(v || '');
      if (searchClear) searchClear.style.display = query ? 'block' : 'none';
      rebuildSections();
    }
    if (searchInput) {
      searchInput.addEventListener('input', function () { applyQuery(searchInput.value); });
      searchInput.addEventListener('keydown', function (ev) {
        if (ev.key === 'Escape') { searchInput.value = ''; applyQuery(''); }
      });
    }
    if (searchClear) searchClear.onclick = function () { if (searchInput) searchInput.value = ''; filterMode = ''; updateActives(); applyQuery(''); if (searchInput) searchInput.focus(); };
    var filterMode = '';
    var actEls = [].slice.call(root.querySelectorAll('.searchbar .act'));
    function updateActives() {
      actEls.forEach(function (el) { el.classList.toggle('on', el.dataset.f === filterMode); });
    }
    actEls.forEach(function (el) {
      el.addEventListener('click', function () {
        var f = el.dataset.f;
        filterMode = (filterMode === f ? '' : f);
        updateActives();
        rebuildSections();
      });
    });
    updateActives();
    var toastEl = root.querySelector('.toast');
    var sections = [];
    var barItems = [];
    var activePack = -1;
    var toastTimer = 0;
    nEl.textContent = '共 ' + (MAN.total || 0) + ' 张';

    function loadJSON(key, fallback) {
      try { var v = localStorage.getItem(key); return v ? JSON.parse(v) : fallback; } catch (e) { return fallback; }
    }
    function saveJSON(key, val) {
      try { localStorage.setItem(key, JSON.stringify(val)); } catch (e) {}
    }
    function loadOrder() {
      var saved = loadJSON(ORDER_KEY, null);
      var order = [];
      if (Array.isArray(saved)) saved.forEach(function (i) { if (typeof i === 'number' && i >= 0 && i < packs.length && order.indexOf(i) < 0) order.push(i); });
      for (var i = 0; i < packs.length; i++) if (order.indexOf(i) < 0) order.push(i);
      return order;
    }
    var order = loadOrder();
    var hidden = loadJSON(HIDDEN_KEY, []);
    if (!Array.isArray(hidden)) hidden = [];
    hidden = hidden.filter(function (n) { return typeof n === 'string'; });
    function visibleOrder() { return order.filter(function (pi) { return hidden.indexOf(packs[pi].name) < 0; }); }
    var recent = loadJSON(RECENT_KEY, []);
    if (!Array.isArray(recent)) recent = [];
    recent = recent.filter(function (p) { return typeof p === 'string'; });

    function mime(name) {
      var e = (name.split('.').pop() || '').toLowerCase();
      if (e === 'gif') return 'image/gif';
      if (e === 'webp') return 'image/webp';
      if (e === 'jpg' || e === 'jpeg') return 'image/jpeg';
      return 'image/png';
    }
    function toast(msg) {
      toastEl.textContent = msg;
      toastEl.classList.add('show');
      clearTimeout(toastTimer);
      toastTimer = setTimeout(function () { toastEl.classList.remove('show'); }, 2200);
    }
    var modalEl = root.querySelector('.modal');
    var murlEl = root.querySelector('.murl');
    function openAddModal() {
      modalEl.classList.add('show');
      setTimeout(function () { try { murlEl.focus(); } catch (e) {} }, 30);
    }
    function closeAddModal() { modalEl.classList.remove('show'); }
    function parseAddLinks(text) {
      var out = [], m, re = /t\.me\/addstickers\/[A-Za-z0-9_]+/g;
      while ((m = re.exec(text))) out.push(m[0]);
      if (!out.length) {
        text.split(/[\s,，;；]+/).forEach(function (t) { if (/^[A-Za-z0-9_]{3,64}$/.test(t)) out.push(t); });
      }
      return out;
    }
    function submitAdd() {
      var txt = (murlEl.value || '').trim();
      var urls = parseAddLinks(txt);
      if (!urls.length) { toast('请先粘贴贴纸包链接（可多个，用空格/换行分隔）'); return; }
      window.__tgAddQueue = (Array.isArray(window.__tgAddQueue) ? window.__tgAddQueue : []).concat(urls);
      var st = window.__tgAddStats || {done: 0, total: 0};
      st.total = (st.total || 0) + urls.length;
      window.__tgAddStats = st;
      closeAddModal();
      murlEl.value = '';
      toast(urls.length === 1 ? '已提交，正在下载并转换…' : ('已加入 ' + urls.length + ' 个，开始逐个下载…'));
    }
    var addBtnEl = root.querySelector('.hd .addBtn');
    if (addBtnEl) addBtnEl.onclick = openAddModal;
    if (modalEl) {
      root.querySelector('.mcancel').onclick = closeAddModal;
      root.querySelector('.mok').onclick = submitAdd;
      murlEl.addEventListener('keydown', function (ev) {
        if (ev.key === 'Enter') { ev.preventDefault(); submitAdd(); }
        else if (ev.key === 'Escape') closeAddModal();
      });
      modalEl.addEventListener('pointerdown', function (ev) {
        if (ev.target === modalEl) closeAddModal();
      });
    }
    window.__tgPanelToast = function (msg) { try { toast(msg); } catch (e) {} };
    var SIZE_KEY = 'qq_tg_panel_size_v1';
    var DEF_W = 530, DEF_H = 680;
    function clampSize(w, h) {
      var maxW = Math.max(360, Math.min(window.innerWidth - 24, 1200));
      var maxH = Math.max(300, window.innerHeight - 120);
      w = Math.max(360, Math.min(maxW, Math.round(w)));
      h = Math.max(300, Math.min(maxH, Math.round(h)));
      return {w: w, h: h};
    }
    function applySize(w, h) {
      var sz = clampSize(w, h);
      panel.style.width = sz.w + 'px';
      panel.style.height = sz.h + 'px';
      return sz;
    }
    (function initSize() {
      var saved = loadJSON(SIZE_KEY, null);
      if (saved && typeof saved.w === 'number' && typeof saved.h === 'number') applySize(saved.w, saved.h);
      else applySize(DEF_W, DEF_H);
    })();
    var resizeEl = root.querySelector('.resize');
    if (resizeEl) {
      var rz = {on: false, sx: 0, sy: 0, sw: 0, sh: 0};
      resizeEl.addEventListener('pointerdown', function (ev) {
        ev.preventDefault();
        ev.stopPropagation();
        rz.on = true; rz.sx = ev.clientX; rz.sy = ev.clientY;
        var r = panel.getBoundingClientRect();
        rz.sw = r.width; rz.sh = r.height;
        try { resizeEl.setPointerCapture(ev.pointerId); } catch (e) {}
      });
      resizeEl.addEventListener('pointermove', function (ev) {
        if (!rz.on) return;
        var w = rz.sw + (rz.sx - ev.clientX);
        var h = rz.sh + (rz.sy - ev.clientY);
        applySize(w, h);
      });
      function endResize(ev) {
        if (!rz.on) return;
        rz.on = false;
        saveJSON(SIZE_KEY, {w: parseInt(panel.style.width, 10), h: parseInt(panel.style.height, 10)});
        try { resizeEl.releasePointerCapture(ev.pointerId); } catch (e) {}
      }
      resizeEl.addEventListener('pointerup', endResize);
      resizeEl.addEventListener('pointercancel', endResize);
      resizeEl.addEventListener('dblclick', function (ev) {
        ev.preventDefault(); ev.stopPropagation();
        applySize(DEF_W, DEF_H);
        try { localStorage.removeItem(SIZE_KEY); } catch (e) {}
        toast('已还原默认大小');
      });
    }
    var bigPrev = document.createElement('div');
    bigPrev.className = 'bigprev';
    var bigImg = document.createElement('img');
    bigPrev.appendChild(bigImg);
    root.appendChild(bigPrev);
    function bigShow(im, ev) {
      if (!im || !im.src) return;
      bigImg.src = im.src;
      bigPrev.classList.add('show');
      bigMove(ev);
    }
    function bigMove(ev) {
      if (!bigPrev.classList.contains('show')) return;
      var pad = 14, w = 252, h = 252;
      var x = ev.clientX + pad, y = ev.clientY + pad;
      if (x + w > window.innerWidth - 8) x = ev.clientX - w - pad;
      if (y + h > window.innerHeight - 8) y = ev.clientY - h - pad;
      bigPrev.style.left = Math.max(4, x) + 'px';
      bigPrev.style.top = Math.max(4, y) + 'px';
    }
    function bigHide() { bigPrev.classList.remove('show'); }
    var progEl = root.querySelector('.prog');
    var progTxt = root.querySelector('.prog .ptxt');
    var progFill = root.querySelector('.prog .pfill');
    var lastAddId = 0;
    window.__tgPanelProgress = function (p) {
      if (!p || !progEl) return;
      progEl.classList.add('show');
      var st = window.__tgAddStats;
      var prefix = (st && st.total > 1) ? ('[' + Math.min(st.total, (st.done || 0) + 1) + '/' + st.total + '] ') : '';
      progTxt.textContent = prefix + (p.text || '处理中…');
      var pct = Math.max(0, Math.min(100, Number(p.pct) || 0));
      progFill.style.width = pct + '%';
    };
    window.__tgPanelProgressDone = function () {
      if (!progEl) return;
      progEl.classList.remove('show');
      if (progFill) progFill.style.width = '0%';
    };
    function pushRecent(path) {
      recent = [path].concat(recent.filter(function (p) { return p !== path; })).slice(0, 24);
      saveJSON(RECENT_KEY, recent);
    }
    var menuEl = root.querySelector('.menu');
    function hideMenu() { menuEl.classList.remove('show'); }
    function showMenu(x, y, packIndex, isRecent) {
      menuEl.innerHTML = '';
      function addItem(label, danger, fn) {
        var it = document.createElement('div');
        it.className = 'it' + (danger ? ' danger' : '');
        it.textContent = label;
        it.onclick = function (ev) { ev.stopPropagation(); hideMenu(); fn(); };
        menuEl.appendChild(it);
      }
      if (isRecent) {
        addItem('清空常用图', true, function () {
          recent = [];
          saveJSON(RECENT_KEY, recent);
          refreshRecent();
          toast('已清空常用图');
        });
      } else {
        var p = packs[packIndex];
        addItem('删除分类「' + (p ? p.name : '?') + '」', true, function () { deletePack(packIndex); });
      }
      menuEl.style.left = Math.round(x) + 'px';
      menuEl.style.top = Math.round(y) + 'px';
      menuEl.classList.add('show');
      var r = menuEl.getBoundingClientRect();
      if (r.right > window.innerWidth - 8) menuEl.style.left = (window.innerWidth - r.width - 8) + 'px';
      if (r.bottom > window.innerHeight - 8) menuEl.style.top = (window.innerHeight - r.height - 8) + 'px';
    }
    function updateRestoreBtn() {
      var b = root.querySelector('.hd .restore');
      if (b) { b.style.display = hidden.length ? 'inline-block' : 'none'; b.textContent = '恢复(' + hidden.length + ')'; }
    }
    function deletePack(packIndex) {
      var p = packs[packIndex];
      if (!p) return;
      if (hidden.indexOf(p.name) < 0) hidden.push(p.name);
      saveJSON(HIDDEN_KEY, hidden);
      rebuildSections();
      renderBar();
      updateRestoreBtn();
      toast('已从面板移除「' + p.name + '」，点顶部「恢复」可选择恢复或永久删除');
    }
    function packByName(name) {
      for (var i = 0; i < packs.length; i++) if (packs[i].name === name) return packs[i];
      return null;
    }
    function restoreOne(name) {
      hidden = hidden.filter(function (n) { return n !== name; });
      saveJSON(HIDDEN_KEY, hidden);
      rebuildSections();
      renderBar();
      updateRestoreBtn();
      toast('已恢复「' + name + '」');
    }
    function doPurge(name) {
      hideMenu();
      var p = packByName(name);
      if (!p) { toast('找不到这个分类'); return; }
      if (p.dir && p.sub) {
        window.__tgPurgeRequest = {id: Date.now(), name: name, dir: p.dir, sub: p.sub};
      } else {
        // 未分类：没有独立包目录，删除这些零散文件本身
        window.__tgPurgeRequest = {id: Date.now(), name: name, dir: '', sub: '', loose: true, files: (p.files || []).slice(0)};
      }
      toast('正在永久删除「' + name + '」…');
    }
    function confirmPurge(name) {
      var p = packByName(name);
      var extra = (p && !(p.dir && p.sub)) ? ('（会删除 ' + ((p.files || []).length) + ' 个零散文件）') : '？';
      menuEl.innerHTML = '';
      addMenuItem('确认永久删除「' + name + '」' + extra, true, function () { doPurge(name); });
      addMenuItem('取消', false, function () { hideMenu(); });
      menuEl.classList.add('show');
    }
    function openRestoreMenu() {
      if (!hidden.length) { hideMenu(); return; }
      menuEl.innerHTML = '';
      var title = document.createElement('div');
      title.className = 'it';
      title.style.cursor = 'default';
      title.style.color = 'var(--muted)';
      title.textContent = '已移除的分类（选择恢复 / 永久删除）';
      menuEl.appendChild(title);
      hidden.forEach(function (name) {
        addMenuItem('恢复「' + name + '」', false, function () { restoreOne(name); });
        addMenuItem('永久删除「' + name + '」', true, function () { confirmPurge(name); });
      });
      var rb = root.querySelector('.hd .restore');
      var r = rb ? rb.getBoundingClientRect() : {left: 200, top: 200, width: 0, height: 0};
      menuEl.style.left = Math.round(Math.min(window.innerWidth - 260, r.left)) + 'px';
      menuEl.style.top = Math.round(r.bottom + 4) + 'px';
      menuEl.classList.add('show');
      var mr = menuEl.getBoundingClientRect();
      if (mr.bottom > window.innerHeight - 8) menuEl.style.top = (window.innerHeight - mr.height - 8) + 'px';
    }
    function addMenuItem(label, danger, fn) {
      var it = document.createElement('div');
      it.className = 'it' + (danger ? ' danger' : '');
      it.textContent = label;
      it.onclick = function (ev) { ev.stopPropagation(); hideMenu(); fn(); };
      menuEl.appendChild(it);
    }
    function insertToEditor(path, name) {
      var ed = document.querySelector('.ProseMirror');
      if (!ed) { toast('找不到输入框'); return; }
      fetch('appimg://' + path).then(function (r) { return r.blob(); }).then(function (blob) {
        var file = new File([blob], name, {type: mime(name)});
        var dt = new DataTransfer();
        dt.items.add(file);
        var ev = new Event('paste', {bubbles: true, cancelable: true});
        Object.defineProperty(ev, 'clipboardData', {value: dt});
        ed.focus();
        ed.dispatchEvent(ev);
        toast('✅ 已放入输入框 · ' + name);
      }).catch(function (err) { toast('放入失败 · ' + String(err)); });
    }
    function makeGrid(files) {
      var g = document.createElement('div');
      g.className = 'grid';
      files.forEach(function (f) {
        var c = document.createElement('div');
        c.className = 'cell';
        var im = document.createElement('img');
        im.loading = 'lazy';
        im.src = 'appimg://' + f;
        im.draggable = false;
        c.appendChild(im);
        c.addEventListener('mouseenter', function (ev) { bigShow(im, ev); });
        c.addEventListener('mousemove', function (ev) { bigMove(ev); });
        c.addEventListener('mouseleave', bigHide);
        var tag = TAGS[f];
        if (tag) {
          var tg = document.createElement('span');
          tg.className = 'tg';
          tg.textContent = tag;
          c.appendChild(tg);
        }
        var name = f.split('/').pop();
        c.title = name;
        c.onclick = function () {
          insertToEditor(f, name);
          pushRecent(f);
          refreshRecent();
        };
        g.appendChild(c);
      });
      return g;
    }
    function makeSection(title, subtitle, files, packIndex, recentMode) {
      var sec = document.createElement('div');
      sec.className = 'sec';
      sec.dataset.pack = String(packIndex);
      var hd = document.createElement('div');
      hd.className = 'sec-hd';
      if (files && files.length) {
        var cov = document.createElement('img');
        cov.className = 'cov';
        cov.src = 'appimg://' + files[0];
        cov.draggable = false;
        hd.appendChild(cov);
      }
      var nm = document.createElement('span');
      nm.className = 'nm';
      nm.textContent = title;
      var src = document.createElement('span');
      src.className = 'src';
      src.textContent = subtitle || '';
      var cnt = document.createElement('span');
      cnt.className = 'cnt';
      cnt.textContent = files.length + ' 张';
      hd.appendChild(nm); hd.appendChild(src); hd.appendChild(cnt);
      hd.addEventListener('contextmenu', function (ev) {
        ev.preventDefault();
        ev.stopPropagation();
        showMenu(ev.clientX, ev.clientY, packIndex, packIndex < 0);
      });
      sec.appendChild(hd);
      if (files.length) {
        sec.appendChild(makeGrid(files));
      } else {
        var e = document.createElement('div');
        e.className = 'empty';
        e.textContent = '暂无常用图，点几张之后这里就会出现';
        sec.appendChild(e);
      }
      return sec;
    }
    function matchFile(f, q) {
      if (!q) return true;
      var name = (f.split('/').pop() || '').toLowerCase();
      if (name.indexOf(q) >= 0 || f.toLowerCase().indexOf(q) >= 0) return true;
      var tag = TAGS[f] || '';
      return !!tag && tag.indexOf(q) >= 0;
    }
    var CATALOG = {
      love: ['\u2764','\u2665','💕','💖','💗','💓','💞','💘','💝','💟','🥰','😘','🤗','💌'],
      like: ['👍','👌','💯','🙏','✅','👏','🙌','🫡','😊','🙂','😀','😌','🤩','😇'],
      dislike: ['👎','❌','💔','😠','😡','👿','🤮','☹','🙁','😞','😢','😭','😣','😖','😫','😕','😪','🥲','🙄'],
      party: ['🎉','🎊','🥳','✨','🌟','⭐','🔥','🎂','🍾','🎈','💃'],
      wave: ['👋','🙋','🙌','✋','🤚','👏','🤟','🤘','🤙']
    };
    var CAT_NAME = { love: '爱心', like: '点赞 / 赞同', dislike: '反对 / 难受', party: '庆祝 / 闪亮', wave: '挥手 / 打招呼' };
    function catPass(f, mode) {
      if (!mode) return true;
      var em = TAGS[f] || '';
      if (!em) return false;
      var list = CATALOG[mode] || [];
      for (var i = 0; i < list.length; i++) if (em.indexOf(list[i]) >= 0) return true;
      return false;
    }
    function addSec(title, sub, files, packIndex, recentMode) {
      var sec = makeSection(title, sub, files, packIndex, recentMode);
      sec.querySelector('.sec-hd .cnt').textContent = files.length + ' 张';
      scroller.appendChild(sec);
      sections.push({el: sec, pack: packIndex});
      return sec;
    }
    function rebuildSections() {
      scroller.innerHTML = '';
      sections = [];
      var q = query.trim().toLowerCase();
      var mode = filterMode;
      var matchedAny = false;
      var recentFiles = recent.filter(function (f) { return catPass(f, mode) && matchFile(f, q); });
      if (mode === '' && !q) {
        addSec('常用图', '按最近点击排序', recent.slice(), -1, true);
        matchedAny = true;
      } else if (recentFiles.length) {
        addSec('常用图', q ? ('匹配 ' + recentFiles.length + ' 张') : (CAT_NAME[mode] || ''), recentFiles, -1, true);
        matchedAny = true;
      }
      visibleOrder().forEach(function (pi) {
        var p = packs[pi];
        var packHit = q && ((p.name || '') + ' ' + (p.title || '')).toLowerCase().indexOf(q) >= 0;
        var files = p.files.filter(function (f) {
          if (!catPass(f, mode)) return false;
          return packHit ? true : matchFile(f, q);
        });
        if (!files.length) return;
        var sub2 = '';
        if (q && !packHit) sub2 = '匹配 ' + files.length + ' 张';
        else if (mode) sub2 = (CAT_NAME[mode] || '') + ' · ' + files.length + ' 张';
        addSec(p.title || p.name, sub2, files, pi);
        matchedAny = true;
      });
      if (!matchedAny) {
        var e = document.createElement('div');
        e.className = 'empty';
        e.style.padding = '24px 8px';
        e.textContent = mode ? ('没有「' + (CAT_NAME[mode] || mode) + '」相关的贴纸') : ('没有匹配「' + query + '」的贴纸或分类');
        scroller.appendChild(e);
      }
    }
    function refreshRecent() {
      var recSec = sections.find(function (s) { return s.pack === -1; });
      if (!recSec) return;
      var files = recent.slice(0, 24);
      var gridEl = recSec.el.querySelector('.grid');
      var emptyEl = recSec.el.querySelector('.empty');
      if (gridEl) gridEl.remove();
      if (emptyEl) emptyEl.remove();
      if (files.length) {
        var g = makeGrid(files);
        recSec.el.appendChild(g);
      } else {
        var e = document.createElement('div');
        e.className = 'empty';
        e.textContent = '暂无常用图，点几张之后这里就会出现';
        recSec.el.appendChild(e);
      }
      var cnt = recSec.el.querySelector('.sec-hd .cnt');
      if (cnt) cnt.textContent = files.length + ' 张';
    }
    function renderBar() {
      barEl.innerHTML = '';
      barItems = [];
      visibleOrder().forEach(function (pi) {
        var p = packs[pi];
        var bi = document.createElement('div');
        bi.className = 'bi';
        bi.dataset.pack = String(pi);
        if (p.files && p.files[0]) {
          var im = document.createElement('img');
          im.src = 'appimg://' + p.files[0];
          im.draggable = false;
          bi.appendChild(im);
        }
        bi.title = p.name + ' · ' + p.files.length + ' 张';
        bi.addEventListener('contextmenu', function (ev) {
          ev.preventDefault();
          ev.stopPropagation();
          showMenu(ev.clientX, ev.clientY, pi, false);
        });
        barEl.appendChild(bi);
        barItems.push(bi);
      });
      bindBarDrag();
      updateActive();
    }
    function updateActive() {
      barItems.forEach(function (bi) { bi.classList.toggle('on', parseInt(bi.dataset.pack, 10) === activePack); });
      var onEl = null;
      for (var i = 0; i < barItems.length; i++) {
        if (parseInt(barItems[i].dataset.pack, 10) === activePack) { onEl = barItems[i]; break; }
      }
      if (onEl && barEl) {
        var br = barEl.getBoundingClientRect(), ir = onEl.getBoundingClientRect();
        if (ir.left < br.left + 4) barEl.scrollLeft -= (br.left - ir.left + 8);
        else if (ir.right > br.right - 4) barEl.scrollLeft += (ir.right - br.right + 8);
      }
    }
    function scrollToPack(pi) {
      var sec = sections.find(function (s) { return s.pack === pi; });
      if (!sec) return;
      var top = scroller.scrollTop + (sec.el.getBoundingClientRect().top - scroller.getBoundingClientRect().top) - 8;
      scroller.scrollTop = Math.max(0, top);
      activePack = pi;
      updateActive();
    }
    // 点击 + 拖动排序（指针事件，拖动后保存顺序）
    function bindBarDrag() {
      var startX = 0, dragEl = null, dragIndex = -1, moved = false, width = 0;
      barEl.querySelectorAll('.bi').forEach(function (bi) {
        bi.addEventListener('pointerdown', function (ev) {
          if (ev.button !== 0) return;
          dragEl = bi;
          dragIndex = barItems.indexOf(bi);
          startX = ev.clientX;
          moved = false;
          width = bi.getBoundingClientRect().width + 8;
          try { bi.setPointerCapture(ev.pointerId); } catch (e) {}
        });
        bi.addEventListener('pointermove', function (ev) {
          if (!dragEl || dragEl !== bi) return;
          var dx = ev.clientX - startX;
          if (Math.abs(dx) > 4) moved = true;
          if (!moved) return;
          bi.classList.add('dragging');
          bi.style.transform = 'translateX(' + dx + 'px)';
        });
        bi.addEventListener('pointerup', function (ev) {
          if (!dragEl || dragEl !== bi) return;
          var dx = ev.clientX - startX;
          bi.classList.remove('dragging');
          bi.style.transform = '';
          var steps = Math.round(dx / width);
          var from = dragIndex;
          var to = Math.max(0, Math.min(order.length - 1, from + steps));
          if (moved) {
            var movedPack = order[from];
            order.splice(from, 1);
            order.splice(to, 0, movedPack);
            saveJSON(ORDER_KEY, order);
            rebuildSections();
            renderBar();
            toast('分类顺序已更新');
          } else {
            var piClick = parseInt(bi.dataset.pack, 10);
            if (query) {
              query = '';
              if (searchInput) searchInput.value = '';
              if (searchClear) searchClear.style.display = 'none';
              rebuildSections();
            }
            scrollToPack(piClick);
          }
          dragEl = null;
          dragIndex = -1;
          try { bi.releasePointerCapture(ev.pointerId); } catch (e) {}
        });
        bi.addEventListener('pointercancel', function () {
          if (dragEl) { dragEl.classList.remove('dragging'); dragEl.style.transform = ''; }
          dragEl = null; dragIndex = -1;
        });
      });
    }
    // 滚动时更新当前分类高亮
    scroller.addEventListener('scroll', function () {
      var scRect = scroller.getBoundingClientRect();
      var best = null;
      sections.forEach(function (s) {
        if (s.pack < 0) return;
        var r = s.el.getBoundingClientRect();
        if (r.top - scRect.top <= 130) best = s;
      });
      try { host.dataset.scrollDbg = String(scroller.scrollTop) + '|' + (best ? best.pack : 'none'); } catch (e) {}
      if (best && best.pack !== activePack) {
        activePack = best.pack;
        updateActive();
      }
    });
    if (barEl) {
      barEl.addEventListener('wheel', function (ev) {
        if (Math.abs(ev.deltaY) > Math.abs(ev.deltaX)) {
          barEl.scrollLeft += ev.deltaY;
          ev.preventDefault();
        }
      }, {passive: false});
    }
    fab.onclick = function () { panel.classList.toggle('open'); };
    root.querySelector('.hd .x').onclick = function () { panel.classList.remove('open'); };
    function chatKey() {
      var el = document.querySelector('.chat-header, .aio-title, [class*=chat-header], [class*=header-title]');
      var t = el && el.innerText ? el.innerText.replace(/\s+/g, ' ').trim() : '';
      if (!t) t = (document.title || '') + '|' + (location.hash || '');
      return t.slice(0, 120);
    }
    try { host.dataset.chat = chatKey(); } catch (e) {}
    var syncEl = root.querySelector('.hd .sync');
    if (syncEl) syncEl.onclick = function () {
      window.__tgSyncRequest = {id: Date.now()};
      toast('已请求同步 TG 账号贴纸…');
    };
    window.__tgSyncState = function (st) {
      if (!syncEl) return;
      var ok = st && st.authed;
      syncEl.classList.toggle('off', !ok);
      syncEl.title = ok ? '同步 TG 账号贴纸（已授权）' : '同步 TG 账号贴纸（未授权）';
    };
    var restoreBtn = root.querySelector('.hd .restore');
    if (restoreBtn) restoreBtn.onclick = function () { openRestoreMenu(); };
    function pathHas(el, ev) {
      try {
        var path = ev.composedPath ? ev.composedPath() : [];
        return path.indexOf(menuEl) >= 0;
      } catch (e) { return false; }
    }
    panel.addEventListener('pointerdown', function (ev) {
      if (pathHas(menuEl, ev)) return;
      if (menuEl.classList.contains('show')) hideMenu();
    }, true);
    document.addEventListener('pointerdown', function (ev) {
      if (pathHas(menuEl, ev)) return;
      if (menuEl.classList.contains('show')) hideMenu();
    }, true);
    rebuildSections();
    renderBar();
    updateRestoreBtn();
    var vo0 = visibleOrder();
    if (vo0.length) {
      activePack = vo0[0];
      updateActive();
    }
    document.documentElement.appendChild(host);
    return 'ok';
  } catch (e) {
    return 'err ' + e;
  }
})
