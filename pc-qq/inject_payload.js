(function(){
  var QQ_DIR = (function(){
    var h = process.env.HOME || '';
    try { if (!h) h = (process.mainModule ? process.mainModule.require('os') : require('os')).homedir(); } catch (e) {}
    return (h || '') + '/.config/QQ';
  })();
  var B = QQ_DIR + '/inject.log';
  var fs = null;
  try {
    fs = process.mainModule ? process.mainModule.require('fs') : ((typeof require !== 'undefined') ? require('fs') : null);
  } catch (e) {}
  function L(s) {
    try { process.stdout.write('[payload] ' + s + '\n'); } catch (e) {}
    try { if (fs) fs.appendFileSync(B, '[payload] ' + s + '\n'); } catch (e) {}
  }
  try {
    L('start mainModule=' + (process.mainModule ? process.mainModule.filename : 'none') + ' require=' + (typeof require) + ' setInterval=' + (typeof setInterval));
    if (!globalThis.__inj) globalThis.__inj = { last: 0, timer: 0 };
    var g = globalThis.__inj;
    function poll() {
      try {
        if (!fs) return;
        var st = fs.statSync(B.replace('inject.log','inject_cmd.js'));
        if (st.mtimeMs !== g.last) {
          g.last = st.mtimeMs;
          var code = fs.readFileSync(B.replace('inject.log','inject_cmd.js'), 'utf8');
          fs.appendFileSync(B, '[payload] exec cmd len=' + code.length + '\n');
          (0, eval)(code);
        }
      } catch (e) {}
    }
    try {
      var bootCode = fs ? fs.readFileSync(QQ_DIR + '/inject_boot.js','utf8') : '';
      if (bootCode) { L('boot len=' + bootCode.length); (0, eval)(bootCode); }
    } catch (e) { L('boot err ' + e); }
    poll();
    if (!g.timer) {
      g.timer = 1;
      try { setInterval(poll, 700); L('timer set'); } catch (e) { L('no setInterval: ' + e); }
    }
  } catch (e) {
    L('fatal ' + e);
  }
})();
