(function(){
  try {
    if (window.__tgPrivacy) return JSON.stringify({already:true});
    var KEEP = '';   // 遮罩时保留的聊天名（默认空 = 不保留）
    var on = false;  // 默认关闭；可在面板里切换或 Ctrl+Shift+P
    try { if (localStorage.getItem('tg_privacy_on') === '0') on = false; } catch(e) {}

    var style = document.createElement('style');
    style.id = 'tg-privacy-style';
    style.textContent = [
      '.recent-contact-item{transition:filter .18s ease !important;}',
      'html.tg-priv-on .recent-contact-item[data-tg-priv5="1"]{visibility:hidden !important;pointer-events:none !important;}',
      'html.tg-hist-on .message-container[data-tg-hist5="1"]{visibility:hidden !important;}',
      'html.tg-hist-on .item__info [data-tg-prev5="1"]{visibility:hidden !important;}',
      '.aio{transition:filter .18s ease !important;}',
      'html.tg-priv-on .aio[data-tg-priv5="1"]{filter:blur(20px) saturate(.15) brightness(.9) !important;pointer-events:none !important;}',
      '#tg-priv-toast{position:fixed;left:50%;top:18px;transform:translateX(-50%);z-index:2147483000;background:rgba(20,26,34,.92);color:#fff;font:13px/1.4 -apple-system,"Segoe UI",system-ui,sans-serif;padding:8px 16px;border-radius:10px;opacity:0;transition:opacity .18s ease;pointer-events:none;box-shadow:0 8px 24px rgba(0,0,0,.35)}',
      '#tg-priv-toast.show{opacity:1}'
    ].join('');
    (document.head || document.documentElement).appendChild(style);

    var toastEl = document.getElementById('tg-priv-toast');
    if (!toastEl) { toastEl = document.createElement('div'); toastEl.id = 'tg-priv-toast'; document.body.appendChild(toastEl); }
    var toastTimer = 0;
    function toast(msg){
      try {
        toastEl.textContent = msg; toastEl.classList.add('show');
        clearTimeout(toastTimer);
        toastTimer = setTimeout(function(){ toastEl.classList.remove('show'); }, 1600);
      } catch(e) {}
    }

    function rowName(el){
      var n = el.querySelector('.main-info');
      return n ? (n.textContent || '').trim() : '';
    }
    function chatTitle(){
      var h = document.querySelector('.chat-header');
      if (!h) return '';
      return (h.innerText || '').replace(/\n/g, ' ').trim();
    }
    function apply(){
      try {
        document.documentElement.classList.toggle('tg-priv-on', on);
        document.documentElement.classList.toggle('tg-hist-on', histOn);
      } catch(e) {}
      var rows = document.querySelectorAll('.recent-contact-item');
      for (var i = 0; i < rows.length; i++) {
        var el = rows[i];
        var hide = on && rowName(el) !== KEEP;
        if (hide) { if (el.getAttribute('data-tg-priv5') !== '1') el.setAttribute('data-tg-priv5','1'); }
        else { if (el.hasAttribute('data-tg-priv5')) el.removeAttribute('data-tg-priv5'); }
      }
      applyHistory();
      var aio = document.querySelector('.aio');
      if (aio) {
        var title = chatTitle();
        var hideChat = on && title.indexOf(KEEP) < 0;
        if (hideChat) { if (aio.getAttribute('data-tg-priv5') !== '1') aio.setAttribute('data-tg-priv5','1'); }
        else { if (aio.hasAttribute('data-tg-priv5')) aio.removeAttribute('data-tg-priv5'); }
      }
    }
    function set(v){ on = !!v; histOn = on; try { localStorage.setItem('tg_privacy_on', on ? '1' : '0'); localStorage.setItem('tg_history_on', on ? '1' : '0'); } catch(e) {} apply(); toast(on ? '隐私遮罩：开（列表+历史消息）' : '隐私遮罩：关（全部恢复）'); return on; }
    function toggle(){ return set(!on); }

    document.addEventListener('keydown', function(ev){
      if (ev.ctrlKey && ev.shiftKey && (ev.key === 'P' || ev.key === 'p')) toggle();
      if (ev.ctrlKey && ev.shiftKey && (ev.key === 'G' || ev.key === 'g')) setHist(!histOn);
    }, true);

    // ---- 历史聊天记录：隐藏所有旧消息；只显示"最后一条自己发的消息"（方便录发送贴纸） ----
    var histOn = on;
    try { if (on && localStorage.getItem('tg_history_on') === '0') histOn = false; if (!on) histOn = false; } catch(e) {}
    function hideMsg(m){ if (m && m.getAttribute('data-tg-hist5') !== '1') m.setAttribute('data-tg-hist5','1'); }
    function unhideMsg(m){ if (m && m.hasAttribute('data-tg-hist5')) m.removeAttribute('data-tg-hist5'); }
    function allMsgs(){ return [].slice.call(document.querySelectorAll('.message-container')); }
    function applyHistory(){
      var ms = allMsgs();
      var last = ms.length ? ms[ms.length - 1] : null;
      for (var i = 0; i < ms.length; i++) {
        var m = ms[i];
        var show = false;
        if (!histOn) show = true;
        else if (m === last && m.classList && m.classList.contains('message-container--self')) show = true;
        if (show) unhideMsg(m); else hideMsg(m);
      }
      if (!histOn) {
        var prevs = document.querySelectorAll('.item__info [data-tg-prev5]');
        for (var j = 0; j < prevs.length; j++) prevs[j].removeAttribute('data-tg-prev5');
        return;
      }
      var rows = document.querySelectorAll('.recent-contact-item');
      for (var r = 0; r < rows.length; r++) {
        var info = rows[r].querySelector('.item__info');
        if (!info) continue;
        for (var k = 0; k < info.children.length; k++) {
          var ch = info.children[k];
          if (ch.classList && ch.classList.contains('item__title')) continue;
          if (ch.getAttribute('data-tg-prev5') !== '1') ch.setAttribute('data-tg-prev5','1');
        }
      }
    }
    function setHist(v){ histOn = !!v; try { localStorage.setItem('tg_history_on', histOn ? '1' : '0'); } catch(e) {} applyHistory(); toast(histOn ? '聊天记录：历史消息已隐藏' : '聊天记录：全部显示'); return histOn; }
    function scrollListTop(){
      try { var el = document.querySelector('.recent-contact-list') || document.querySelector('.viewport-list'); if (el) el.scrollTop = 0; } catch(e) {}
    }

    var mo = new MutationObserver(function(){ apply(); });
    try { mo.observe(document.body, { childList: true, subtree: true }); } catch(e) {}
    setInterval(apply, 1000);

    window.__tgPrivacy = {
      apply: apply, set: set, toggle: toggle, toast: toast,
      setHist: setHist,
      state: function(){ return { on: on, hist: histOn, chat: chatTitle() }; }
    };
    apply();
    scrollListTop();
    setTimeout(function(){ apply(); scrollListTop(); }, 300);
    setTimeout(function(){ apply(); scrollListTop(); }, 1200);
    setTimeout(function(){ apply(); scrollListTop(); }, 2500);
    return JSON.stringify({ ok: true, on: on, chat: chatTitle() });
  } catch(e) { return JSON.stringify({ err: String(e) }); }
})()
