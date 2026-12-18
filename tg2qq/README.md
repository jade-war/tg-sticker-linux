# tg2qq — Telegram 贴纸工具集(Linux)

把 Telegram 的贴纸(`.tgs` 动态 / `.webp` 静态 / `.webm` 视频)批量转换成
QQ 可用的 GIF / PNG;支持按公开链接下载整包、按 Telegram 账号同步已安装贴纸包、
生成 QQ 面板清单、本地 Web 管理和局域网贴纸库服务。

脚本会以自己所在目录为根(不需要写死 `~/deepseek/tg2qq`),下文用 `./` 表示在本目录执行。

## 文件

| 文件 | 作用 |
|---|---|
| `convert.py` + `tg2qq` | 转换器:`.tgs`→GIF、`.webp`→PNG、`.webm`→GIF(白底);自动降帧/降尺寸控制体积 |
| `fetch_pack.py` + `fetch_pack` | 按 `t.me/addstickers/...` 公开链接整包下载原始文件(第三方公开接口;支持 `--list` 只看信息) |
| `search_pack.py` + `search_pack` | 没连 Telegram 时按关键词搜包(combot.org + 可选网页搜索) |
| `tg_collect.py` + `tg_collect` | 用 Telegram 账号同步已安装贴纸包(MTProto,需要一次性授权) |
| `build_manifest.py` | 扫描 `~/qq/tg2qq/{qq-png,qq-gif}` 与 `packs/*/meta.json`,生成 `~/.config/QQ/tg_stickers.json` |
| `qqsticker_app.py` + `start_qqsticker_app.sh` | 本地管理 Web UI(`127.0.0.1:8788`):添加链接/同步/删除/授权 |
| `qq_add_watcher.py` | 宿主常驻进程:处理来自 QQ 面板的"添加/同步/删除"请求文件 |
| `serve_stickers.py` | 局域网贴纸库 HTTP 服务(`0.0.0.0:8899`,提供 `/manifest.json` 与图片) |
| `install.sh` | 用 `uv` 建 `.venv` 并安装依赖(rlottie-python、pillow、telethon、python-socks) |
| `../pc-qq/` `../qq-sandbox/` | Linux QQ 面板注入与启动器(见上一级 README) |

## 安装

```bash
./install.sh        # 需要 uv;创建本目录 .venv
```

需要系统里有 `ffmpeg`(`.webm` 转换用)。`tg_collect` 需要 `telethon`(install.sh 已包含)。

## 1) 转换本地已有贴纸

```bash
# 目录 / 单个文件 均可;packs/<包名>/ 这种子目录结构会被保留成分组
./tg2qq packs --out out-packs --preview --qq
```

- 输出:`out-packs/qq-gif/<包名>/*.gif`、`out-packs/qq-png/<包名>/*.png`、
  `preview.png`、`report.json`
- `--qq`:把结果复制到 `~/qq/tg2qq`(供 QQ 面板/沙箱可见)
- 常用参数:`--size 240`(边长)、`--fps 20`、`--max-kb 900`(单文件上限,超了自动降帧/降尺寸)、
  `--resume`(跳过已转换且比源文件新的)、`--clean`(先清空旧输出)
- 静态贴纸保持原分辨率;动画/视频贴纸默认 240×240 GIF;超短动画会存成 PNG

Telegram 导出目录(含 `stickers/` 子目录)也可以直接喂进来:

```bash
./tg2qq "~/Downloads/Telegram Desktop/<导出目录>" --out out --preview --qq
```

> 本地文件只有"聊天/账号导出里用过的"贴纸;完整贴纸包建议用下面的链接下载或账号同步。

## 2) 按公开链接下载整包(无需账号授权)

```bash
./fetch_pack https://t.me/addstickers/<包名>
./fetch_pack --list https://t.me/addstickers/<包名>   # 只看信息
./fetch_pack 链接1 链接2 --out packs
```

下载到 `packs/<包名>/`(001.webp / 002.webm / 003.tgs… + `meta.json`),
然后 `./tg2qq packs --out out-packs --preview --qq`。
注意:只支持**公开**贴纸包;依赖第三方接口,可能限流;包链接和文件会经过该服务。

## 3) 直接用 Telegram 账号同步已安装贴纸包(可选)

`tg_collect` 走 MTProto,需要用你自己的 Telegram 账号授权一次:

```bash
./tg_collect init --api-id 123456 --api-hash <32位> --phone +8613800138000
./tg_collect login-send          # 会往 Telegram 发登录验证码
./tg_collect login-confirm --code 12345
# 有两步验证时:先 echo '你的密码' > ~/.config/tg2qq/twofa && chmod 600 ~/.config/tg2qq/twofa
#             再 ./tg_collect login-confirm --code 12345 --password-file ~/.config/tg2qq/twofa
./tg_collect list                # 列出已安装贴纸包
./tg_collect download --all      # 全部下载到 packs/<包名>/
```

- `api_id`/`api_hash` 在 <https://my.telegram.org> 的 API development tools 创建。
- 配置/会话保存在 `~/.config/tg2qq/`(600,含凭据与会话,勿外传)。
- `tg_collect` 还有增量同步、主动删除墓碑、`forget --set <包名>` 等逻辑,详见 `--help`。

## 4) 没连 Telegram 时搜索

```bash
./search_pack cat                # 中英文关键词
./search_pack 猫咪 --limit 15
./search_pack cat --check        # 逐个验证并显示张数
./search_pack cat --json
```

- 同时查 combot.org 贴纸目录(需要代理)与可选网页搜索
  (网页搜索部分默认调用 `~/deepseek/webapi/dsweb.py`,可用环境变量 `DSWEB_HELPER=` 指定
  别的兼容脚本;找不到就自动跳过)。
- 找到后 `./fetch_pack <链接>` 下载。

## 5) 生成清单 + 面板 + 管理界面

```bash
python3 build_manifest.py                 # 生成 ~/.config/QQ/tg_stickers.json
./start_qqsticker_app.sh                  # 管理 Web UI → http://127.0.0.1:8788
python3 qq_add_watcher.py                 # 面板请求常驻处理(通常由 qq-sandbox.sh 启动)
python3 serve_stickers.py                 # 可选:局域网贴纸库 :8899
```

- 面板清单合并静态/动图到同一包(`kind`/`sub` 字段);改完清单需重启 QQ(或等面板重建)。
- watcher 把面板请求(`~/.config/QQ/tg_add_request.json`)处理成:公开链接用
  `fetch_pack.py` 下载→`tg2qq` 转换→`build_manifest.py`;同步用 `tg_collect`。
- 状态/进度写到 `~/.config/QQ/tg_add_status.json`、`tg_add_progress.json`。

## 网络/代理

- `fetch_pack.py`、`search_pack.py`、`tg_collect.py` 默认代理 `http://127.0.0.1:7897`;
  可用 `--proxy ''` 或环境变量 `TG_PROXY` / `HTTPS_PROXY`。
- 直接使用 `https_proxy` 环境变量也可以(脚本会优先用环境变量)。

## 说明

- 本目录不包含贴纸数据(`packs/` 等)和任何账号会话/日志;这些在运行时生成。
- 部分脚本原先在 `~/deepseek/tg2qq` 下开发;本包已把根路径改为脚本所在目录,
  安装时放到别处也能用(QQ 沙箱启动器默认会找 `~/deepseek/tg2qq`,见上一级 README)。
