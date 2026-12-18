# QQ / TIM 贴纸插件 · 逆向复刻脱敏概述

> 目标：把 Telegram 风格的贴纸面板嵌入桌面 QQ（Linux/Electron）和 Android TIM，
> 点贴纸即可进聊天；同时记录可复用的逆向方法。本文已脱敏，仅保留通用做法。

## 0. 为什么做这个

- TG 贴纸生态丰富（按 pack 组织、动图/静态都有），QQ/TIM 自带表情包的导入和管理很弱，跨客户端也不互通。
- 目标是把 TG 贴纸库搬进 QQ/TIM，并复刻 TG 那种「悬浮面板 → 按包浏览/搜索 → 点一下直接发」的体验。
- 顺带摸清 QQNT/TIM 混合架构的注入、消息发送与资源通路，沉淀成可复用的逆向方法（仅本机/个人学习用）。

## 1. 一句话架构

| | 桌面 QQ（Electron/QQNT） | Android TIM（QQNT 混合架构） |
|---|---|---|
| 注入 | `LD_PRELOAD` → 补 Node-API GOT → 主进程跑 JS | LSPosed 模块 hook `ActivityThread.handleResumeActivity` |
| 入口 | renderer 内 Shadow DOM 浮动面板 | decorView 上盖 FAB + WebView 面板 |
| 发送 | 伪造 `ClipboardEvent('paste')` 到 `.ProseMirror` | 写 MediaStore → 自动点「相册 → 首图 → 发送」 |
| 数据 | 本机贴纸库 + 本地 HTTP | 贴纸全部打进 APK assets，WebView 请求本地拦截 |

## 2. 关键逆向结论

1. **静态只是地图，运行时才是事实**
   反编译看到的类名/方法签名不一定等于运行时：同一 `Contact` 类被不同 ClassLoader 加载，
   静态是 `kernel.nativeinterface.*`，运行时是 `kernelpublic.nativeinterface.*`。
   找类应扫**运行时已加载类**（方法参数、泛型参数、`enumerateLoadedClasses`），而不是硬编码类名。

2. **原生注入的关键是等正确的时机**
   `dlopen` 返回前模块已出现在 `link_map` 但重定位未完成；此时改 GOT 会与 ld.so 抢同一页导致偶发崩溃。
   正确做法是**拦截 `dlopen`，等真实返回后再补丁**，并从 ELF 节头 + `.dynsym` + `.rela.*`
   动态解析槽位（不要硬编码偏移），`mprotect` 要精确恢复原页权限。

3. **Android 侧“发送”最稳的是复用 App 自己的管线**
   自构造内核 `MsgElement` 可行但脆；复用 TIM 自己的「相册 → 首图 → 发送」更稳。
   注意：自动化坐标不能写死，横屏/竖屏布局不同，要**按文字找控件**（如「发送」）并加兜底坐标。

4. **混合架构 UI 的隐藏坑**
   - WebView 与原生 View 混排：面板外层容器和内部 WebView 必须**一起显示/隐藏**，只隐藏一层会出现“打不开”。
   - 会话列表是虚拟列表、行元素会复用：隐私遮罩的总开关要放在**根节点 class** 上，否则取消遮罩后残留属性会让滚出来的会话继续消失。
   - 贴纸数据放 assets 时，用 `shouldInterceptRequest` 按路径从 APK 读取，比本地起 HTTP 服务更简单、无端口/明文流量问题。

5. **读内存的三层用法**
   原生地址层（模块基址、GOT、`/proc/self/maps`）→ 托管对象层（Frida/Xposed 反射、Java bridge）→
   数据语义层（调宿主 API 让 App 自己解密/校验）。
   能用宿主 API 就不要逆加密算法；能读运行时对象就不要解析磁盘格式。

## 3. 工程化要点

- **可复现**：所有偏移/坐标写进配置或运行时探测；版本升级后优先重新取，不猜。
- **可观测**：注入器、模块、面板都要有统一日志前缀；调试通道用“主进程读文件 → `executeJavaScript` → 结果写文件”回传。
- **可回滚**：旧版 `.so`/APK 保留，改动前先备份；沙箱/模板改动可一键恢复。
- **安全边界**：只在本机/个人设备做学习与自动化；不改他人数据、不绕风控；对外文档/截图隐去昵称、群名、账号与设备标识。

## 4. 最短复刻路径

1. PC：确认 Electron 主进程 → 用 `LD_PRELOAD` 注入并等 `wrapper.node` 加载完成 → 补 API GOT →
   跑 JS payload → 在 renderer 注入面板 → 粘贴事件发送。
2. Android：LSPosed 模块 hook Activity 生命周期 → 在 decorView 加 FAB/WebView →
   面板资源打包进 APK → 点贴纸后写 MediaStore → 用无障碍/坐标自动化点 App 自己的发送流程。
3. 两端共用一份贴纸库（TG 贴纸转 PNG/GIF + manifest）。

## 5. 参考文件

- 详细复刻手册（AI 可读）：`QQ-TIM-STICKER-REVERSE-PLAYBOOK.public.md`
- 本文：快速概述（适合先读/对外说明）

> 说明：文中版本号、偏移、包名等均为示例；实际复刻请以目标版本实测为准。
