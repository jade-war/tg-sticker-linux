# TG 贴纸 → Linux QQ 面板(脱敏 Linux 版)

把 Telegram 的公开贴纸包 / 已安装贴纸包下载、转换成 QQ 可用的 GIF/PNG,
并在 **Linux 版 QQ(QQNT / Electron)** 里注入一个类 TG 的贴纸面板
(按包浏览、搜索、点一下贴进输入框),配套转换工具与本地管理界面。

> **范围**:只含 Linux / PC QQ 一侧的代码与工具。
> Android / TIM 一侧(APK、LSPosed 模块等)不在本包中;**贴纸数据、账号配置、登录会话、
> 日志、截图等运行数据也不包含**。`docs/` 里是原本已脱敏的逆向文档(其中也描述了 Android 侧,
> 仅供参考)。

## 目录结构

```
README.md                本文件
pc-qq/                   Linux QQ 注入链(源码 + JS + 编译好的 .so)
  inject10.c             注入器源码(LD_PRELOAD;拦截 dlopen,解析 ELF 重定位表补 GOT)
  build.sh               编译 inject10.c → inject10.so
  inject10.so            已编译好的 x86_64 版本
  inject_boot.js         Electron 主进程:注入面板、文件 IPC、加载清单
  inject_payload.js      被注入器 eval 的入口
  tg_panel.js            浮动贴纸面板(Shadow DOM)
  privacy.js             可选:聊天列表/消息隐私遮罩(默认关闭)
qq-sandbox/              QQ 启动器
  qq-sandbox.sh          用 bubblewrap 启动 QQ + LD_PRELOAD 注入 + 拉起 watcher
  qqproc.py              按 /proc cmdline 精确查找启动脚本进程
tg2qq/                   贴纸下载 / 转换 / 清单 / 管理工具(详见 tg2qq/README.md)
docs/                    已脱敏的逆向概述与复刻手册(含 Android 侧描述,仅供参考)
```

## 依赖

- Linux x86_64,已安装 QQNT(Electron,通常为 `/opt/QQ`)
- `gcc`(编译注入器)、`bubblewrap`(用 `qq-sandbox.sh` 时)、`ffmpeg`(webm→GIF)
- Python 3 + `uv`(建 venv);Python 依赖由 `tg2qq/install.sh` 安装
  (rlottie-python、pillow、telethon、python-socks)
- 可选:`node`(校验 JS 语法);Telegram 账号授权(仅"同步全部已安装贴纸包"需要)

## 安装

```bash
# 1) 放置工具目录(脚本默认找 ~/deepseek/tg2qq 与 ~/deepseek/qq-sandbox)
mkdir -p ~/deepseek
cp -r tg2qq qq-sandbox ~/deepseek/

# 2) 建 Python 环境
~/deepseek/tg2qq/install.sh

# 3) 编译注入器,并把 JS/.so 放进 QQ 配置目录
( cd pc-qq && ./build.sh )
mkdir -p ~/.config/QQ
cp pc-qq/inject10.so pc-qq/inject_boot.js pc-qq/inject_payload.js \
   pc-qq/tg_panel.js pc-qq/privacy.js ~/.config/QQ/

# 4) 桌面入口指向带注入的启动器(之后从「QQ」图标启动才会注入)
mkdir -p ~/.local/share/applications
cat > ~/.local/share/applications/qq.desktop <<EOF
[Desktop Entry]
Name=QQ
Exec=$HOME/deepseek/qq-sandbox/qq-sandbox.sh %U
TryExec=/usr/bin/bwrap
Terminal=false
Type=Application
Icon=qq
StartupWMClass=QQ
Categories=Network;
EOF
update-desktop-database ~/.local/share/applications 2>/dev/null || true
```

> 也可以不用沙箱启动器,只要启动 QQ 时带上
> `LD_PRELOAD=~/.config/QQ/inject10.so` 并保证 watcher 在跑即可。
> 用 `qq-sandbox.sh` 时它会自动拉起 `qq_add_watcher.py`。

启动 QQ 后,右下角会出现贴纸面板(数据来自 `~/.config/QQ/tg_stickers.json`)。
日志:`~/.config/QQ/inject10.log`(注入器)、`~/.config/QQ/inject.log`(JS 侧)。

**QQ 升级注意**:注入器通过 ELF 重定位表自动定位 `wrapper.node` 的
`napi_get_cb_info` GOT 槽,但注入链路仍依赖 Electron/QQ 的加载方式与
`webContents(id==2)` 这一主窗口判定;QQ 大版本升级后如出现崩溃/面板不出现,
先把 `~/.config/QQ/inject10.so` 移走恢复原生启动,再排查。不要把这个注入用在他人的
机器或账号上。

## 使用流程

```bash
cd ~/deepseek/tg2qq

# 下载公开贴纸包(按 t.me 链接;第三方公开接口,见 tg2qq/README.md)
./fetch_pack https://t.me/addstickers/<包名>

# 转成 QQ 用的 GIF/PNG(按包分目录),并复制到 ~/qq/tg2qq
./tg2qq packs --out out-packs --preview --qq

# 生成/重建面板清单(QQ 启动时读取;watcher 也会自动重建)
python3 build_manifest.py

# 本地管理 Web UI(添加链接 / 同步 TG 账号 / 删除)
./start_qqsticker_app.sh        # http://127.0.0.1:8788

# 可选:局域网贴纸库 HTTP 服务(给其它客户端用)
python3 serve_stickers.py       # 0.0.0.0:8899
```

- 没连 Telegram 时搜索贴纸包:`./search_pack <关键词>`
- 用 Telegram 账号批量同步已安装贴纸包:`./tg_collect ...`(一次性授权,见 `tg2qq/README.md`)
- 贴纸面板用法:
  - 在聊天窗口点贴纸 → 写入 QQ 输入框(待发,不会自动发送);点表情/包名切换/搜索
  - 面板里可以输入 `t.me/addstickers/...` 链接添加新包(由宿主侧 watcher 下载+转换)
  - 其它操作(同步、永久删除)由面板写请求文件 → watcher 处理

## 网络 / 代理

- `fetch_pack`、`search_pack`、`tg_collect` 默认走 `http://127.0.0.1:7897`
  (常见 Clash 混合端口)。没有本地代理时用 `--proxy ''` 或设置环境变量
  `TG_PROXY` / `HTTPS_PROXY`。
- `fetch_pack` 用的是公开的第三方贴纸解析接口(z.tools);`search_pack` 的网页搜索部分
  可选调用 `dsweb.py`(见 `tg2qq/README.md`)。它们只适用于**公开**贴纸包。

## 脱敏说明(本包做了什么)

- 不包含:贴纸数据(`packs/`、`qq-gif/`、`qq-png/`)、Telegram 的
  `api_id`/`api_hash`/会话、QQ 配置与聊天数据、日志、截图、缓存、`.venv`。
- 所有写死的家目录路径改为基于运行时 `$HOME`(C 注入器用 `getenv("HOME")`,
  JS 用 `process.env.HOME`/`os.homedir()`,Python/shell 用 `Path.home()`/`$HOME`)。
- 去除了用户名、本机 IP、QQ/Telegram 账号、设备序列号等个人标识;
  `privacy.js` 的"保留聊天名"清空且默认关闭。
- `docs/` 使用的是原本已脱敏的 `.public.md` 文档。

> 提醒:运行后产生的 `~/.config/QQ/tg_stickers.json`(含本机绝对路径与贴纸清单)、
> `~/.config/tg2qq/telegram.json`、`tg.session`、`~/.config/QQ/inject*.log`
> 属于运行时数据,分享前请自行清理/脱敏。
