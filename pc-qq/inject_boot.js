// QQ 启动时自动加载的后台逻辑：TG 贴纸面板 + 按链接添加/永久删除桥接
(function(){
  if (globalThis.__tgBootRunner) return;
  globalThis.__tgBootRunner = 1;
  var fs, e, osmod;
  try { fs = process.mainModule.require('fs'); e = process.mainModule.require('electron'); osmod = process.mainModule.require('os'); } catch (err) { return; }
  var QQ_DIR = ((process.env.HOME || (osmod && osmod.homedir && osmod.homedir()) || '') + '/.config/QQ');
  var L = function(s){ try{ fs.appendFileSync(QQ_DIR + '/inject.log', '[boot] ' + String(s) + '\n'); }catch(x){} };
  try {
    var CODE = fs.readFileSync(QQ_DIR + '/tg_panel.js','utf8');
    var MAN_PATH = QQ_DIR + '/tg_stickers.json';
    var REQ_PATH = QQ_DIR + '/tg_add_request.json';
    var STAT_PATH = QQ_DIR + '/tg_add_status.json';
    var PROG_PATH = QQ_DIR + '/tg_add_progress.json';
    var SYNC_STATE_PATH = QQ_DIR + '/tg_sync_state.json';
    try { if (fs.existsSync(STAT_PATH)) fs.unlinkSync(STAT_PATH); } catch(x){}
    try { if (fs.existsSync(PROG_PATH)) fs.unlinkSync(PROG_PATH); } catch(x){}
    try { e.webContents.getAllWebContents().forEach(function(w){ w.executeJavaScript('window.__tgAddQueue=[]; window.__tgAddActive=false; window.__tgAddStats=null; window.__tgAddRequest=null; return 1;').catch(function(){}); }); } catch(x){}
    function getWc(){ return e.webContents.getAllWebContents().filter(function(w){ return w.id === 2; })[0]; }
    try {
      var PRIV = fs.readFileSync(QQ_DIR + '/privacy.js', 'utf8');
      e.app.on('web-contents-created', function(ev, wc){
        wc.on('did-finish-load', function(){
          if (wc.id !== 2) return;
          setTimeout(function(){ try { wc.executeJavaScript(PRIV).catch(function(){}); } catch(x){} }, 600);
        });
      });
      var _wc0 = getWc && getWc();
      if (_wc0) { try { _wc0.executeJavaScript(PRIV).catch(function(){}); } catch(x){} }
    } catch(x) { L('privacy boot err ' + x); }
    function build(man){
      var w = getWc(); if (!w) return;
      var src = '(function(){ try{ var old=document.getElementById("qq-tg-sticker-host"); if(old) old.remove(); var r=(' + CODE + ')(' + man + '); return String(r); }catch(err){ return "err "+err; } })()';
      w.executeJavaScript(src).then(function(r){ L('build=' + r); }).catch(function(err){ L('build err ' + err); });
    }
    function toast(w, msg){ try { w.executeJavaScript('window.__tgPanelToast && window.__tgPanelToast(' + JSON.stringify(msg) + ')').catch(function(){}); } catch(x){} }
    var HL = '(function(){ try{' +
      'var h=document.getElementById("qq-tg-sticker-host"); if(!h) return "nohost";' +
      'var sh=h.shadowRoot; if(!sh) return "noshadow";' +
      'var sc=sh.querySelector(".scroll"); if(!sc) return "noscroll";' +
      'var scRect=sc.getBoundingClientRect(); var best=-1;' +
      '[].slice.call(sh.querySelectorAll(".sec")).forEach(function(s){ var p=parseInt(s.dataset.pack,10); if(!(p>=0)) return; var r=s.getBoundingClientRect(); if(r.top-scRect.top<=130) best=p; });' +
      'if(best>=0 && h.dataset.activePack!==String(best)){' +
      ' h.dataset.activePack=String(best);' +
      ' [].slice.call(sh.querySelectorAll(".bar .bi")).forEach(function(b){ b.classList.toggle("on", b.dataset.pack===String(best)); });' +
      '}' +
      'return String(best);' +
      '}catch(err){ return "err "+err; } })()';
    function pickAddQueue(w){
      w.executeJavaScript('(function(){ if(window.__tgAddActive) return null; var q=window.__tgAddQueue; if(!q || !q.length) return null; var url=q.shift(); window.__tgAddActive=true; return {url:url}; })()').then(function(req){
        if (req && req.url) {
          var rid = Date.now();
          try { fs.writeFileSync(REQ_PATH, JSON.stringify({id: rid, url: req.url, action: 'add'})); L('add request -> watcher: ' + JSON.stringify({id: rid, url: req.url})); } catch(x){ L('req write err ' + x); }
        }
      }).catch(function(){});
    }
    var PICK_PURGE = '(function(){ if(window.__tgPurgeRequest){ var r=window.__tgPurgeRequest; window.__tgPurgeRequest=null; return r; } return null; })()';
    var PICK_SYNC = '(function(){ if(window.__tgSyncRequest){ var r=window.__tgSyncRequest; window.__tgSyncRequest=null; return r; } return null; })()';
    function writeSyncReq(w){
      w.executeJavaScript(PICK_SYNC).then(function(req){
        if (req && req.id) {
          try { fs.writeFileSync(REQ_PATH, JSON.stringify({id: req.id, action: 'sync'})); L('sync request -> watcher'); } catch(x){ L('sync req err ' + x); }
        }
      }).catch(function(){});
    }
    function handleSyncState(w){
      try {
        if (!fs.existsSync(SYNC_STATE_PATH)) return;
        var raw = fs.readFileSync(SYNC_STATE_PATH, 'utf8');
        if (raw === globalThis.__lastSyncStateRaw) return;
        globalThis.__lastSyncStateRaw = raw;
        var st = JSON.parse(raw);
        w.executeJavaScript('window.__tgSyncState && window.__tgSyncState(' + JSON.stringify({authed: !!st.authed, ts: st.ts || 0}) + ')').catch(function(){});
      } catch(x) {}
    }
    function writeReq(w, pick, action){
      w.executeJavaScript(pick).then(function(req){
        if (req && (req.url || (action === 'purge' && req.dir) || (action === 'purge' && req.loose))) {
          req.action = action;
          try { fs.writeFileSync(REQ_PATH, JSON.stringify(req)); L(action + ' request -> watcher: ' + JSON.stringify(req)); } catch(x){ L('req write err ' + x); }
        }
      }).catch(function(){});
    }
    function handleProgress(w){
      try {
        if (!fs.existsSync(PROG_PATH)) return;
        var pr = JSON.parse(fs.readFileSync(PROG_PATH,'utf8'));
        if (!pr || !pr.id) return;
        w.executeJavaScript('window.__tgPanelProgress && window.__tgPanelProgress(' + JSON.stringify({text: pr.text || '', pct: pr.pct || 0, phase: pr.phase || '', cur: pr.cur || 0, total: pr.total || 0}) + ')').catch(function(){});
      } catch(x) {}
    }
    function handleStatus(w){
      try {
        if (!fs.existsSync(STAT_PATH)) return;
        var st = JSON.parse(fs.readFileSync(STAT_PATH, 'utf8'));
        try { fs.unlinkSync(STAT_PATH); } catch(x){}
        L('status: ' + JSON.stringify(st));
        try { w.executeJavaScript('window.__tgPanelProgressDone && window.__tgPanelProgressDone()').catch(function(){}); } catch(x){}
        try { w.executeJavaScript('(function(){ window.__tgAddActive=false; if(window.__tgAddStats) window.__tgAddStats.done=(window.__tgAddStats.done||0)+1; return 1; })()').catch(function(){}); } catch(x){}
        try { if (fs.existsSync(PROG_PATH)) fs.unlinkSync(PROG_PATH); } catch(x){}
        if (st.state === 'ok') {
          if (st.action === 'purge') {
            var nm = st.name || '';
            w.executeJavaScript('(function(){ try{ var k="qq_tg_hidden_v3"; var a=JSON.parse(localStorage.getItem(k)||"[]"); a=a.filter(function(n){return n!==' + JSON.stringify(nm) + ';}); localStorage.setItem(k,JSON.stringify(a)); }catch(e){} return 1; })()').then(function(){
              build(fs.readFileSync(MAN_PATH,'utf8'));
              setTimeout(function(){ toast(getWc(), '🗑 已永久删除「' + nm + '」'); }, 500);
            }).catch(function(){ build(fs.readFileSync(MAN_PATH,'utf8')); });
          } else if (st.action === 'sync') {
            build(fs.readFileSync(MAN_PATH,'utf8'));
            setTimeout(function(){ toast(getWc(), '✅ TG 同步完成：' + (st.packs || 0) + ' 套贴纸包'); }, 500);
          } else {
            build(fs.readFileSync(MAN_PATH,'utf8'));
            setTimeout(function(){ toast(getWc(), '✅ 已添加「' + st.name + '」+' + st.added + ' 张'); }, 500);
          }
        } else {
          var failPrefix = st.action === 'purge' ? '永久删除失败：' : (st.action === 'sync' ? '同步失败：' : '添加失败：');
          toast(w, failPrefix + (st.error || '未知错误'));
        }
      } catch(x) { L('status err ' + x); }
    }
    try { build(fs.readFileSync(MAN_PATH,'utf8')); } catch(x){ L('initial build err ' + x); }
    globalThis.__tgPanelTimer = setInterval(function(){
      try {
        var w=getWc(); if(!w) return;
        w.executeJavaScript('!!document.getElementById("qq-tg-sticker-host")').then(function(ex){
          if(!ex){ try { build(fs.readFileSync(MAN_PATH,'utf8')); } catch(x){} return; }
          w.executeJavaScript(HL).catch(function(){});
        }).catch(function(){});
        handleProgress(w);
        pickAddQueue(w);
        writeReq(w, PICK_PURGE, 'purge');
        writeSyncReq(w);
        handleSyncState(w);
        handleStatus(w);
      } catch(x){}
    }, 800);
    L('boot runner installed');
  } catch(err){ L('fatal ' + err); }
})();
