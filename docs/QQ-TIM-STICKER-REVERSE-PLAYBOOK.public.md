# QQ / TIM 表情包插件逆向复刻手册（AI 专用 · 单文件）

> 本文已脱敏：`$HOME` 为家目录占位、`<PC_IP>` 为 PC 局域网地址占位、`$SERIAL` 为设备序列号占位；单设备时 adb 可直接省略 `-s`。

> **给 AI 的阅读说明**：本文件自包含，目标是让你用最少 token 复刻本项目。
> 顺序：读 §0 + §2（事实）→ 按 §3 机械执行 → 出错时查 §5 → 只有要改发送实现才读 §8。
> **不要**重新做 §5/§6 已判定失败的尝试，也不要全量反编译 APK（用 §8 的类名+Frida/jadx 单类即可）。

---

## §0 30 秒摘要

两个宿主，两套注入：

| | PC QQ Linux（Electron / QQNT） | Android TIM 4.1.0（平板） |
|---|---|---|
| 注入 | `LD_PRELOAD` 一个 .so → patch `wrapper.node` 的 Node-API GOT → 主进程跑 JS | LSPosed（Zygisk/Xposed）模块，Java 层 hook |
| 面板 | renderer 里注入 Shadow DOM | Activity 上盖 WebView |
| 点击发送 | 伪造 `ClipboardEvent('paste')` 到 `.ProseMirror`，图片进输入框**待发** | 无"待发图片"概念 → 贴纸写 MediaStore + 自动化 TIM「相册→第一张→发送」 |
| 数据 | 本机 `~/qq/tg2qq` + `~/.config/QQ/tg_stickers.json` | PC HTTP `:8899`（manifest+图片），`adb reverse` 给平板 |

**已实测可用**：TIM 里的悬浮 😊、完整面板（15 包/921 张/搜索/emoji 筛选）、点贴纸自动发到「我的电脑」聊天。
**未完成**：普通聊天（无「相册」快捷栏）的 `+→照片` 支路、GIF 验证。

> **方法论**：静态反编译只是地图，**运行时内存才是事实来源**（真实类加载器、模块基址、GOT 槽、对象字段、加密前的明文都只在内存里）。见 §10。

---

## §2 环境硬事实（当前这台机器）

```json
{
  "pc": {
    "host": "<PC> (Arch/GNOME)",
    "qq_linux": "Electron/QQNT；注入链见 §3.3",
    "sticker_lib": "~/qq/tg2qq (15 packs / 921 files；qq-png/ qq-gif/)",
    "manifest": "~/.config/QQ/tg_stickers.json",
    "http_server": "~/deepseek/tg2qq/serve_stickers.py  → 0.0.0.0:8899；ROOT=~/qq/tg2qq；/manifest.json /panel.html /qq-png/*",
    "mgmt_app": "~/deepseek/tg2qq/qqsticker_app.py  → 127.0.0.1:8788"
  },
  "tablet": {
    "device": "<Android 平板>, Android 15 / SDK35 / arm64-v8a",
    "android": "15 / SDK35 / arm64-v8a",
    "root": "Magisk 30.6 + Zygisk + LSPosed 1.10.2(7182, API100) + Shamiko",
    "lsposed_manager_launch": "adb shell 'am start -c org.lsposed.manager.LAUNCH_MANAGER com.android.shell/.BugreportWarningActivity'",
    "lsposed_logs": "/data/adb/lspd/log/modules_*.log (su 可读，grep TIMTG)"
  },
  "tim": {
    "pkg": "com.tencent.tim", "ver": "4.1.0 / versionCode 4050",
"targetSdk": 31, "dex": 24,
    "chat_activity": "com.tencent.mobileqq.activity.SplashActivity；部分聊天是 com.tencent.qqnt.aio.localactivity.AIOLocalActivity",
    "picker_activity": "com.tencent.qqnt.qbasealbum.WinkHomeActivity",
    "input": "com.tencent.mobileqq.aio.input.edit.AIOEditText（无粘贴图片能力）"
  },
  "tools": {
    "adb": "已配好 USB；设备偶尔断连，重插后先 `adb devices`",
    "frida": "host ~/.local/bin/frida 17.26.2；device /data/local/tmp/frida-server（仅用于探测，不用于生产）",
    "jadx": "~/deepseek/rev/tools/jadx/bin/jadx（支持 --single-class）",
    "android_sdk": "~/Android/Sdk（build-tools/36.1.0、platforms/android-34）",
    "xposed_api_jar": "~/deepseek/rev/tim-lsposed/libs/xposed-api-82.jar（aliyun maven 镜像下载）"
  },
  "ports": { "sticker_http": 8899, "mgmt_web": 8788 },
  "deliverables": {
    "android_module": "~/deepseek/rev/tim-lsposed/app（源码+build.sh；APK: app/build/timtg-v0.1.apk）",
    "module_pkg": "com.example.timtg",
    "android_readme": "~/deepseek/rev/tim-lsposed/README.md",
    "screenshots": "~/deepseek/rev/tim-lsposed/shots/",
    "pull_dex_db": "~/deepseek/rev/tim/（base.apk、decomp/、data/）",
    "pc_inject_chain": "~/.config/QQ/{inject_boot.js,inject_payload.js,tg_panel.js,tg_stickers.json,inject9.so}；~/.config/QQ/inject.log；源码 ~/deepseek/inject9.c",
    "pc_sandbox": "~/deepseek/qq-sandbox/{qq-sandbox.sh,README.md}"
  }
}
```

> 关键端口/坐标都是**本设备专属**；换设备先按 §7 重新取。

---

## §3 快速复刻（命令级）

### 3.1 一次性准备（PC）

```bash
# 贴纸库 HTTP 服务（若未运行）
pgrep -f serve_stickers.py >/dev/null || (setsid nohup python3 ~/deepseek/tg2qq/serve_stickers.py > /tmp/sticker_server.log 2>&1 &)
# USB 链路反向端口（每次重插 USB 都要执行）
adb reverse tcp:8899 tcp:8899
adb reverse --list        # 应有 tcp:8899 tcp:8899
```
> 本机 firewalld 开着，平板走 Wi-Fi 直连 <PC_IP>:8899 会被拦；用 adb reverse 最稳。要 Wi-Fi 直连就开 8899/TCP。

### 3.2 Android TIM 模块（从 0 到"点贴纸自动发送"）

**① 构建模块**（包名可自定，下文示例用 `com.example.timtg`）

```bash
cd ~/deepseek/rev/tim-lsposed/app
./build.sh          # 输出 build/timtg-v0.1.apk（javac+d8+aapt2+apksigner）
```
若目录不存在，按以下最小结构重建（不要自己发明 API 包名）：
- `AndroidManifest.xml`：package `com.example.timtg`，`<application>` 里加
  `<meta-data android:name="xposedmodule" android:value="true"/>`
  `<meta-data android:name="xposeddescription" .../>` `<meta-data android:name="xposedminversion" android:value="93"/>`
- `assets/xposed_init` → `com.example.timtg.MainHook`
- `MainHook implements de.robv.android.xposed.IXposedHookLoadPackage`
  **必须用真实 xposed-api-82.jar 编译**（`de/robv/android/xposed/callbacks/XC_LoadPackage`，不是 `.xposed.XC_LoadPackage`）
- 入口：

```java
public void handleLoadPackage(XC_LoadPackage.LoadPackageParam lp) {
    if (!"com.tencent.tim".equals(lp.packageName)) return;
    hookResume(lp.classLoader);
}
```

**② 安装并启用（LSPosed scope 只需一次）**

```bash
adb install -r build/timtg-v0.1.apk
adb shell 'am start -c org.lsposed.manager.LAUNCH_MANAGER com.android.shell/.BugreportWarningActivity'
# UI：模块页 → TIM TG Sticker → 启用模块；作用域里勾 com.tencent.tim
# 然后重启 TIM：
adb shell 'am force-stop com.tencent.tim; sleep 1; am start -n com.tencent.tim/com.tencent.mobileqq.activity.SplashActivity'
sleep 14
```

**③ 验证模块加载（最关键，先过这步）**

```bash
adb shell "su -c 'grep -a TIMTG /data/adb/lspd/log/modules_*.log | tail -20'"
# 期望看到：loaded in com.tencent.tim / handleResumeActivity hooked=1 / injecting into ... / FAB + panel injected
```
没有日志 → 模块未启用/未勾 TIM/`xposed_init` 类名不对，别继续。

**④ 验证注入（悬浮 😊）**

```bash
adb shell 'uiautomator dump /sdcard/u.xml >/dev/null 2>&1'
adb pull /sdcard/u.xml /tmp/u.xml
grep -o '😊[^>]*bounds="[^"]*"' /tmp/u.xml   # 找到 FAB 坐标，例如 [1455,2237][1574,2356]
```
点 FAB（按 dumps 的 bounds 中心）→ 面板应出现（header「TG 贴纸 921 张」+ 包 tab + 搜索 + 网格）。

**⑤ 发送验收**

点面板里任一贴纸，期望 LSPosed 日志依次出现：

```
TIMTG: send flow begin /qq-png/...
TIMTG: inserted tg_<ts>.png <bytes>B uri=content://media/ext...
TIMTG: step1 click 相册  (或 step1 tap bottom-right plus)
TIMTG: step2 tap first photo
TIMTG: step3 tap 发送 / step3b tap 发送 again
TIMTG: send flow done
```
然后聊天里出现 `tg_<数字>.png` 图片消息（文件名在图片左下角）。成功标准就这一条。

> 当前发送走的是 TIM 自己的「相册」快捷栏路径，**只有带相册快捷栏的聊天**（如「我的电脑」文件聊天）稳定；
> 普通 AIO 聊天的 `+ → 照片` 支路还在调（step1 找加号/照片入口）。

### 3.3 PC QQ Linux 面板（仅当你也要复刻桌面版）

```bash
python3 ~/.config/QQ/inject_payload.js   # 用 node 跑也可，但正式入口是 LD_PRELOAD
# 正式：启动器 ~/deepseek/qq-sandbox/qq-sandbox.sh 已给 QQ 设 LD_PRELOAD=~/.config/QQ/inject9.so
```
注入链（5 层，源码都在 §2 路径）：
1. `inject9.c`：`__attribute__((constructor))`；用 `/proc/self/cmdline` 的**原始字节 memcmp** 排除 `--type=zygote/renderer`（用 strstr 会因 NUL 截断误判，把线程加进 zygote 会让 QQ 启动崩溃）。
2. `dl_iterate_phdr` 找 `wrapper.node` 基址，`mprotect` 后 patch GOT 表 `napi_get_cb_info` 槽（当前 QQ 版本 offset ≈ `0x7ef0a40`，**版本相关，升级后要重新定位**）。
3. 回调里拿 `napi_env` → `napi_get_uv_event_loop` → `uv_timer_start` → `run_payload()`。
4. `run_payload()` 用 `napi_run_script` eval `inject_payload.js`；payload eval `inject_boot.js`（Electron 主进程 JS）。
5. `inject_boot.js`：`process.mainModule.require('electron')` 找到主窗口 `webContents(id==2)`，读 `tg_panel.js` 源码，`executeJavaScript` 注入 + 传 manifest；面板通过文件 IPC（`tg_add_request.json` / `tg_add_status.json` / `tg_add_progress.json`）与本机管理 App 通信。

面板点击发图的核心（桌面 QQ 允许输入框贴图）：

```js
var ed = document.querySelector('.ProseMirror');
fetch('appimg://' + path).then(r => r.blob()).then(blob => {
  var file = new File([blob], name, {type: mime(name)});
  var dt = new DataTransfer(); dt.items.add(file);
  var ev = new Event('paste', {bubbles:true, cancelable:true});
  Object.defineProperty(ev, 'clipboardData', {value: dt});
  ed.focus(); ed.dispatchEvent(ev);   // QQ renderer 自己把图挂到输入框
});
```

---

## §4 关键代码片段（可直接抄）

**Android Xposed 注入（Android 15 的 handleResumeActivity 是 5 参数，必须反射枚举）**

```java
Class<?> at = XposedHelpers.findClass("android.app.ActivityThread", null);
for (Method m : at.getDeclaredMethods()) {
  if (!"handleResumeActivity".equals(m.getName())) continue;
  XposedBridge.hookMethod(m, new XC_MethodHook() {
    protected void afterHookedMethod(MethodHookParam p) {
      Activity act = (Activity) XposedHelpers.getObjectField(p.args[0], "activity");
      inject(act);   // 主线程：decorView.addView(FAB + WebView)
    }
  });
}
```
**FAB/WebView 注入要点**：decorView 是 FrameLayout；`FrameLayout.LayoutParams` 的 `gravity/rightMargin/bottomMargin/height` 必须写 `.value`（Frida 里）或直接用 Java 字段；WebView 设 `setJavaScriptEnabled/ setDomStorageEnabled / LOAD_NO_CACHE`，URL 加 `?v=时间戳` 防缓存。

**JS → Java 桥**（不要用 addJavascriptInterface，用 prompt 拦截）：

```java
new WebChromeClient() {
  public boolean onJsPrompt(WebView v, String url, String msg, String def, JsPromptResult r) {
    if (msg.startsWith("TG:SEND:")) SendFlow.begin(v.getContext(), msg.substring(8));
    if (msg.startsWith("TG:CLOSE:")) v.setVisibility(GONE);
    r.confirm(""); return true;
  }
};
```

**Android 自动发送（核心思路，完整实现在 `app/src/com/example/timtg/SendFlow.java`）**

```java
// 1) 下载贴纸 → 插入 MediaStore（DATE_ADDED=now 保证在相册第一张）
ContentValues cv = new ContentValues();
cv.put(MediaStore.Images.Media.DISPLAY_NAME, "tg_" + now + ".png");
cv.put(MediaStore.Images.Media.MIME_TYPE, "image/png");
cv.put(MediaStore.Images.Media.RELATIVE_PATH, "Pictures/TGSticker");
cv.put(MediaStore.Images.Media.DATE_ADDED, now/1000);
cv.put(MediaStore.Images.Media.DATE_TAKEN, now);
Uri uri = ctx.getContentResolver().insert(MediaStore.Images.Media.EXTERNAL_CONTENT_URI, cv);
OutputStream os = ctx.getContentResolver().openOutputStream(uri); os.write(bytes); os.close();

// 2) 找当前 Activity 底部的「相册」快捷按钮 → performClick()
//    (按 View 文本/desc 遍历 decorView，向上找 clickable 祖先；找不到就点右下角加号)
// 3) 相册 Activity (WinkHomeActivity) 里点第一张：合成触摸
MotionEvent down = MotionEvent.obtain(t, t, ACTION_DOWN, x-offsetX, y-offsetY, 0);
decor.dispatchTouchEvent(down); ... ACTION_UP ...
// 4) 预览页点「发送」(本机坐标 1500,2409)，1.2s 后再点一次兜底
```

**贴纸库 /manifest.json 格式**（PC `serve_stickers.py` 生成）

```json
{"packs":[{"name":"Akemi_Homura · 静态","kind":"static",
           "files":[{"url":"/qq-png/Akemi_Homura/001.png","emoji":"🛏","name":"001.png"}]}],
 "total":921,"tags":706}
```

---

## §5 坑与"不要再试"（省 token）

| # | 尝试 | 结果 / 结论 |
|---|---|---|
| 1 | 直接改 TIM SQLite（`/data/data/com.tencent.tim/databases/<UIN>.db`）塞表情 | **弃**：WCDB 字段级加密（emoPath/md5/url 等列是密文，长度固定 32/53/88/110）；NT 库私有头 `SQLite header 3.`，`sqlite3` 打不开。数据只能走宿主 API |
| 2 | 往 TIM 输入框(`AIOEditText`)粘贴图片 URI + `onTextContextMenuItem(16908322)` | **无效果**：Android QQ/TIM 没有"输入框待发图片"；不要重复 |
| 3 | 生产环境用 Frida 注入 UI | **弃**：Android 15 上 attach 超时（进程 `__refrigerator` 冻结 / `t` / ANR）、注入 View 后偶发 SIGSEGV、多会话互相干扰。Frida 只用于**只读探测** |
| 4 | 大范围 hook（MsgService 全类 / ChatActivityFacade / 发送路径多个类） | **会卡死/重启 TIM**；只 hook 单方法，且 hook 内不要把大对象转字符串 |
| 5 | 自写 Xposed 接口 stub 编译模块 | **错误**：`XC_LoadPackage` 在 `de.robv.android.xposed.callbacks`，不是 `de.robv.android.xposed`；会导致 `AbstractMethodError`。直接用真实 `xposed-api-82.jar` |
| 6 | 模块静态字段 `new Handler(Looper.getMainLooper())` | **crash**：模块在 zygote 阶段加载，main looper 还没初始化（NPE on `Looper.mQueue`）。懒加载/用 app 进程后再建 |
| 7 | `Class.forName("com.tencent.qqnt...Contact")` 找内核类 | **找不到**（独立 classloader）；从 `MsgService` 方法参数类型里取 `Contact` 类对象，再用 `contactClass.getClassLoader()` 加载同包元素类 |
| 8 | 相信 jadx 里 `kernel.nativeinterface.Contact` | **运行时实际是 `kernelpublic.nativeinterface.Contact`**；静态/运行时不一致，以运行时为准 |
| 9 | 直接构造 `PicElement` 调 `MsgService.sendMsg` | 理论可行（签名见 §8），但要手造 Contact(chatType/peerUid)+MD5+thumbPath，字段错就静默失败、版本升级易碎。最终改用"UI 自动化复用 TIM 自己发送管线" |
| 10 | WebView 面板加载后不刷新 | 服务端改了 HTML 但 WebView 缓存旧页：`setCacheMode(LOAD_NO_CACHE)` + URL `?v=<ts>` |
| 11 | `am start` 之后立刻点坐标 | TIM 冷启动 10-15s，且消息列表行位置会随新消息滚动；每次先 `uiautomator dump` 再点 |
| 12 | 试图 hook TIM 的 `handleResumeActivity` 却按 4 参数写 | Android 15 是 `(ActivityClientRecord, boolean, boolean, boolean, String)`；必须反射枚举同名方法 |

---

## §6 已排除路线（不要重新调研）

1. **数据库直改**：字段加密，见 §5-1。
2. **输入框粘贴**：见 §5-2。
3. **Frida 常驻方案**：见 §5-3；仅用于 `Java.enumerateLoadedClassesSync` 探测类/签名。
4. **QQNT kernel sendMsg 直发**：见 §5-9；保留资料在 §8，但不要作为首选。
5. **收藏表情(Favroaming) 批量导入**：可用但体验不同（需用户去 TIM 原生表情面板点发），作为兜底（API 见 §8）。
6. **LSPosed 模块热更新**：改 APK 后必须 `adb install -r` + force-stop/重启 TIM 才生效；不要期待 live reload。
7. **让 TIM 自己识别"贴纸"格式**：TIM 只有图片/表情/收藏表情，没有 Telegram 贴纸概念；点发就是普通图片消息（GIF 待验证）。

---

## §7 坐标/控件重新获取（换设备或 TIM 升级必做）

```bash
# 当前界面控件树（含 text/content-desc/bounds）
adb shell 'uiautomator dump /sdcard/u.xml >/dev/null 2>&1'
adb pull /sdcard/u.xml /tmp/u.xml
python3 - <<'EOF'
import re
x=open('/tmp/u.xml',encoding='utf-8',errors='ignore').read()
for n in re.findall(r'<node[^>]*>',x):
    a=dict(re.findall(r'([a-zA-Z:-]+)="([^"]*)"',n))
    t=(a.get('text','')+' '+a.get('content-desc','')).strip()
    if t: print(t[:30], a.get('bounds'))
EOF
```
本机（1600x2560）已知坐标，仅供对照，**以 dump 为准**：
- 聊天输入栏：表情≈[1430,2439]-[1490,2499]；更多功能/加号≈[1515,2439]-[1575,2499]
- 「我的电脑」类聊天底部快捷栏：相册≈[0,2443]-[400,2528]
- 相册页：第一张图≈[0,150]-[397,547]；发送按钮≈[1436,2385]-[1564,2447]
- 预览页：发送≈(1500,2409)
- 注入的 FAB（56dp，右下）≈[1455,2237]-[1574,2356]
- 加号面板里「照片」入口：不同聊天布局不同（4/3 项），不要写死坐标，按 text="照片" 找可见 View 再点

**TIM 重启/日志快捷命令**

```bash
adb shell 'am force-stop com.tencent.tim; sleep 1; am start -n com.tencent.tim/com.tencent.mobileqq.activity.SplashActivity'
sleep 14
adb shell "su -c 'grep -a TIMTG /data/adb/lspd/log/modules_*.log | tail -20'"
adb exec-out screencap -p > /tmp/tim.png
```

---

## §8 附录：QQNT 内核发送路径资料（仅当必须绕过 UI 自动化时用）

**签名（jadx 自 base.apk 得到）**

```java
// com.tencent.qqnt.kernel.api.impl.MsgService
void sendMsg(long msgId, Contact peer,
             ArrayList<MsgElement> msgElements,
             HashMap<Integer, MsgAttributeInfo> msgAttrs,
             IOperateCallback cb);
void t(long msgId, Contact peer, ArrayList<MsgElement> msgElements, IOperateCallback cb); // = sendMsg(..., new HashMap<>(), ...)
```

**运行时类（实测）**
- `Contact`：`com.tencent.qqnt.kernelpublic.nativeinterface.Contact`（字段 chatType/peerUid/guildId，`toString` 可打）
- `MsgElement`：`com.tencent.qqnt.kernel.nativeinterface.MsgElement`
- `PicElement`：`com.tencent.qqnt.kernel.nativeinterface.PicElement`
- 发现方法：遍历 `MsgService` 方法参数找名字以 `.nativeinterface.Contact` 结尾的类；再遍历 `getGenericParameterTypes()` 的 `ParameterizedType`（`ArrayList<MsgElement>`）取 `MsgElement`；`PicElement = MsgElement 同包 + ".PicElement"`

**PicElement 字段（可反射赋值）**

```
fileName, fileSize, md5HexStr, sourcePath, originImageMd5,
picWidth, picHeight, picType, picSubType, original, summary,
fileUuid, fileSubId, storeID, thumbPath(HashMap<Integer,String>), ...
```

**用 hook 抓真实发送结构（省得猜）**

```java
// hook MsgService 每个带 Contact 参数的方法；在 sendMsg 的 before 里：
//   - 缓存 thisObject（MsgService 实例）和 Contact
//   - 遍历 msgElements，打印 elementType 及所有非空字段（picElement 用 PicElement 字段表打）
// 然后在 TIM 里手动发一张图，看日志。
```
实测 TIM 从相册发图时，元素里能看到 `fileElement`（`fileName=tg_xxx.png, filePath=/storage/emulated/0/Pictures/TGSticker/..., picWidth/picHeight`）——说明宿主内部还要走转码/缩略图；这也是"直接手造 PicElement 容易翻车"的原因。

**收藏表情兜底（最稳的"导入"路径）**

```java
// com.tencent.mobileqq.emosm.api.IFavroamingManagerService
addCustomEmotion(String path, EmoAddedAuthCallback.cb);
addCustomEmotions(List<String> paths, IFavroamingManagerService.AddCustomEmotionsCallback cb);
// 模型 com.tencent.mobileqq.data.CustomEmotionData:
// uin, emoId, emoPath, md5, url, resid, eId, isAPNG, isLottieEmoji, ocrWord, ...
// 上限 FavEmoConstant: FAV_LOCAL_MAX_COUNT=500, SVIP=1000, FAV_ROAMING=500
```

---

## §9 维护提示

- LSPosed 1.10.2（API100）兼容 legacy API82 模块；升级 LSPosed 后重测一次模块加载日志。
- TIM 升级会改：`handleResumeActivity` 签名、AIO 控件层级、相册 Activity 类名/坐标。改版后先跑 §7 的 dump，再调 `SendFlow`。
- 面板 HTML 在 PC `~/qq/tg2qq/panel.html`，改样式不用重装模块（WebView 会重新拉取）；改 Java 必须重装 + 重启 TIM。
- 模块源码：`~/deepseek/rev/tim-lsposed/app/src/com/example/timtg/{MainHook,SendFlow}.java`；构建：`app/build.sh`。
- 平板 USB 重插后必须重跑 `adb reverse tcp:8899 tcp:8899`，否则面板白屏（可在 `~/deepseek/rev/tim-lsposed/start.sh` 里一键做）。

> 免责声明：本资料用于本机设备/个人学习，注入第三方客户端可能违反其用户协议，请勿分发或商用。

---

## §10 内存读取：为什么它是关键，以及怎么读

### 10.1 一句话

静态反编译告诉你"代码大概长这样"，但**真正运行的是内存里的那一份**：加壳/热修复/动态加载/JIT/多 classloader/版本差异，都会让磁盘上的字节和进程里的对象对不上。
本项目三个卡点全部是内存问题：

1. **PC QQ 注入点**：没有源码，只能找 `wrapper.node` 在内存里的基址 + `napi_get_cb_info` 的 GOT 槽（本机版本 offset ≈ `0x7ef0a40`），再 mprotect 改写——纯内存寻址题。
2. **Android 类加载器陷阱**：静态反编译里是 `kernel.nativeinterface.Contact`，内存里真实类却是 `kernelpublic.nativeinterface.Contact`（不同 ClassLoader 加载）。`Class.forName` 找不到，只能从**内存里已加载的方法签名/泛型参数**反推出类对象。
3. **加密数据**：WCDB 字段加密，磁盘上读不到明文；但进程内存里有解密后的对象——要么读内存对象，要么直接调宿主 API 让 App 自己把内存里的值给你（本项目选后者）。

> 结论：**静态分析 = 地图（缩小候选范围）；内存读取 = 事实（地址/对象/字段/明文）；宿主 API = 语义（最省力的内存代理）**。顺序永远是：静态找候选 → 内存验证 → API 复用。

### 10.2 三层"读内存"（本项目实际用到）

**A. 原生地址层（PC QQ / Linux）**
- 列模块：`/proc/self/maps`、`dl_iterate_phdr`
- 找 GOT 槽：ELF 的 `DT_PLTGOT`/重定位表；本机用偏移直接 patch：`mprotect(base+0x7ef0a40, ...)`
- 拿运行时对象：`napi_env`、uv event loop 都是内存里的结构体，通过函数指针表（`dlsym` + 已知布局）操作
- 稳健化：不要硬编码 offset，用 **pattern scan**（在 `wrapper.node` 里搜特征字节）或符号/交叉引用定位；每次 QQ 升级重取一次

**B. 托管运行时对象层（Android / ART）**
- Frida Java bridge 本质是"带类型信息的内存读写"：`Java.enumerateLoadedClassesSync()`、`Java.choose()`、`Java.use().class.getDeclaredMethods()`、`obj.field.value`
- 找隐藏类（本项目关键技巧）：遍历 `MsgService` 的方法参数类型找 `Contact` 类对象 → 用 `contactClass.getClassLoader()` 加载 `MsgElement/PicElement`；用 `getGenericParameterTypes()` 从 `ArrayList<MsgElement>` 泛型里取元素类
- 读会话/联系人：内存里 `Contact` 对象直接有 `chatType/peerUid`；Java 里就是读字段，不必解析紧凑的 native 结构

**C. 数据语义层（能不 raw 就不 raw）**
- 加密 DB（WCDB）→ 调 `IFavroamingManagerService.addCustomEmotion(s)`，让 TIM 自己解密/校验/写库
- 等价于"把内存里的解密结果通过宿主 API 偷出来"，比逆加密算法便宜得多

### 10.3 工具与命令速查

```bash
# Android 内存/进程地图（需 root；本机已 su）
adb shell "su -c 'cat /proc/<pid>/maps | grep -E \"libart|base.apk|libkernel\"'"
# Frida（仅探测用，不要用于生产注入）
#   Process.enumerateModules()
#   Module.getBaseAddress("libxxx.so")
#   Memory.scan(base, size, "48 8B ?? ?? 89 ??")   # pattern scan
#   Memory.readUtf8(ptr), Memory.readByteArray(ptr, n)
#   Interceptor.attach(ptr, {onEnter(args){...}})
#   Java.enumerateLoadedClassesSync() / Java.choose('...') / Java.use(...)
```

```bash
# PC QQ 侧（原生、无源码）
#   /proc/self/maps + dl_iterate_phdr 定位 wrapper.node
#   Ghidra/IDA 找 napi_get_cb_info 的 GOT 槽和交叉引用
#   mprotect 改页权限后写 GOT
```

### 10.4 读内存的边界与风险

- **ART GC 会移动对象**：不要长期持有裸指针；用 JNI 引用或 Java 包装对象；字段读取优先反射/Frida wrapper
- **边界校验**：读之前确认 `/proc/pid/maps` 里该地址可读，读后校验长度；越界读 = SIGSEGV
- **反调试/反注入**：ptrace/`TracerPid`/maps 扫描/CRC 都可能被检测；本机 QQ/TIM 未见主动拦截，但**大面积 hook 会自己把进程搞崩**（已踩）
- **版本漂移**：offset/类名/方法签名会变；所有内存地址都要"基址+偏移/特征"而非绝对地址
- **合法性**：仅本机设备/个人学习，不修改他人数据、不绕过付费/风控

### 10.5 决策表：什么时候读内存、什么时候调 API

| 需求 | 首选 | 备选 |
|---|---|---|
| 定位一个 native 函数/GOT | 模块基址+符号/pattern scan | 静态反编译交叉引用 |
| 读 Java 对象/字段 | Frida Java bridge / Xposed 反射 | raw heap 解析（DRT/ART 内部结构） |
| 读加密数据库 | 调宿主 API 让它解密 | 逆 WCDB 加密算法（最后手段） |
| 找当前聊天/会话 | hook/反射读内存里的 `Contact`/`SessionInfo` | 解析 UI、读 DB（易过期） |
| 发消息 | 复用宿主 UI/API | 构造内核 `MsgElement` 调 `sendMsg` |
| 注入 UI | hook 生命周期方法（Xposed） | 直接操作内存里的 View 树 |

> 记忆点：**能不能读到不重要，能不能"稳定地、在正确版本上、以语义正确的方式"读到才重要**。这也是本项目最后把"读内存"降级成"复用宿主能力"的原因——它更稳、更省 token、更抗升级。

---

## §11 附加：桌面 QQ 的隐私遮罩（同一套注入通道，可选）

用途：录屏/演示时隐去别人的会话与历史消息，只留指定会话。纯 renderer DOM/CSS 层，不改 QQ 数据。

### 11.1 关键选择器（QQNT 主窗口，webContents id=2，URL `app://./renderer/index.html.../main/message`）

| 选择器 | 含义 |
|---|---|
| `.recent-contact-item` | 左侧会话行；列表容器是 `.viewport-list__inner`（虚拟列表） |
| `.main-info` | 行内昵称文本 |
| `.item__title` / `.item__info` | 行内「名称+时间」/「含消息预览」 |
| `.chat-header` | 当前打开的聊天标题 |
| `.aio` | 整个聊天区（消息 + 输入 + 右侧成员） |
| `.chat-msg-area` | 消息滚动区 |
| `.message-container` / `--self` | 单条消息 / 自己发送的消息 |

### 11.2 注入与调试通道

- 主进程侧放一个文件轮询：文件 `mtime` 变化就 eval（payload 里 `setInterval` 读文件）。
- eval 里 `process.mainModule.require('electron')` 取 `webContents`，`wc.executeJavaScript(code, true)` 返回 Promise，可把结果写文件回传。
- **沙箱注意**：QQ 在 bwrap 里，`/tmp` 是私有 tmpfs；回传文件要写到 `~/.config/QQ/`（宿主可见且 QQ 可写）。

### 11.3 遮罩做法与坑

1. 给 `.recent-contact-item` / `.message-container` 打属性（如 `data-tg-priv="1"`），再用 CSS 隐藏。
2. **总开关必须放在根节点 class 上**：`html.tg-priv-on [data-tg-priv="1"]{visibility:hidden}`。否则虚拟列表复用行元素时，取消遮罩后残留属性会让后续滚出来的会话继续消失。
3. 会话切换/历史加载是异步的：用「切换时最后一条已存在消息」做锚点，并加一个约 3 秒的加载窗口，把窗口内新到的消息按历史处理；之后到达的才算「新消息」。
4. 历史消息全隐、只保留最后一条自己发的消息，可让「点贴纸 → 发送」的录屏仍看到发送结果。
5. 开发期间反复注入会留下多个 `setInterval` / `MutationObserver` 实例。换一代属性名（`-2`、`-3`…）或刷新页面，避免旧实例继续改 DOM。

### 11.4 边界

- 只改 renderer 的 DOM/CSS，不写 DB、不改消息；关闭开关或刷新即恢复。
- 对外文档/截图里不要出现真实昵称、群名、QQ 号。
