#!/usr/bin/env bash
# qq-sandbox.sh —— 用 bubblewrap 给 Linux QQ 套上"文件访问沙箱"
#
# 目标：缩小 QQ 能看到的文件范围。
#   默认：整个家目录对 QQ 不可见（~/.ssh、~/.gnupg、~/.config 其它部分、
#         ~/deepseek、~/Documents、~/Pictures……全都看不到），
#         只暴露下面白名单里的目录。
#
# 用法：
#   ./qq-sandbox.sh                 正常启动 QQ（相当于点桌面图标）
#   QQ_SANDBOX_DEBUG=1 ./qq-sandbox.sh   不启动 QQ，开一个沙箱内的 shell，用来看/测权限
#
# 改白名单：直接改下面的 RO_DIRS / RW_DIRS 两个数组，再重启 QQ 即可。
#
# 依赖：bubblewrap（Arch: sudo pacman -S bubblewrap）
set -u

REAL_HOME="${HOME:-$(getent passwd "$(id -u)" | cut -d: -f6)}"
RUNTIME="${XDG_RUNTIME_DIR:-/run/user/$(id -u)}"

QQ_CONF="$REAL_HOME/.config/QQ"  # QQ 自己的数据（登录态/聊天记录，必须读写）
RECV_DIR="$REAL_HOME/qq"         # QQ 收到文件的真实存放目录（原来在 ~/Downloads/qq-files）
# QQ 的默认收件路径在 /opt/QQ/resources/app/wrapper.node 里写死为
#   ~/Downloads/qq-files/{UIN}/file_recv/
# 改不了（设置在加密库里），所以在 host 侧放一个符号链接把该路径指到 RECV_DIR，
# 这样不论 QQ 跑在沙箱内外，文件都落在 RECV_DIR。见下方 prepare 段。
RECV_LINK="$REAL_HOME/Downloads/qq-files"

# QQ(Electron/Chromium)的托盘图标会写到 TMPDIR 里的 .org.chromium.Chromium.XXXX/ 目录，
# 再通过 DBus 的 StatusNotifierItem.IconThemePath 告诉 GNOME 扩展去那里读图标。
# 沙箱里 /tmp 是私有 tmpfs，宿主上的 GNOME 扩展看不到 → 托盘图标空白。
# 所以把 TMPDIR 换到宿主可见的 ~/.cache 子目录并 bind 进沙箱。
TMP_DIR="$REAL_HOME/.cache/qq-sandbox-tmp"

# ---------------- 白名单 ----------------
# 只读暴露（发给 QQ 的文件从这个范围里选；QQ 只能读、不能改）
RO_DIRS=(
  "$REAL_HOME/Downloads"
)

# 读写暴露
RW_DIRS=(
  "$QQ_CONF"
  "$RECV_DIR"
  "$TMP_DIR"        # 托盘图标临时目录（必须宿主可见，见上面 TMP_DIR 注释）
)
# ----------------------------------------

mkdir -p "$QQ_CONF" "$RECV_DIR" "$TMP_DIR" || exit 1

# 保证 ~/Downloads/qq-files 是指向 RECV_DIR 的符号链接
if [ -L "$RECV_LINK" ]; then
  :
elif [ -e "$RECV_LINK" ]; then
  echo "[qq-sandbox] 警告：$RECV_LINK 是真实目录而不是符号链接，QQ 收文件可能仍落在旧位置" >&2
else
  mkdir -p "$(dirname "$RECV_LINK")" && ln -s "$RECV_DIR" "$RECV_LINK" \
    && echo "[qq-sandbox] 已创建符号链接 $RECV_LINK -> $RECV_DIR" >&2
fi

# ---------------- TG 贴纸面板依赖（宿主持久进程）----------------
# 按链接添加 / 永久删除 需要宿主侧的 qq_add_watcher.py；QQ 启动时顺带拉起它
INJECT_SO="$QQ_CONF/inject10.so"
WATCHER_PY="${TG2QQ_ROOT:-$REAL_HOME/deepseek/tg2qq}/qq_add_watcher.py"
if [ -f "$WATCHER_PY" ] && ! pgrep -f '^python3 .*qq_add_watcher[.]py$' >/dev/null 2>&1; then
  setsid nohup python3 "$WATCHER_PY" >/dev/null 2>&1 &
  echo "[qq-sandbox] 已启动 tg2qq watcher" >&2
fi

# ---------------- 单实例保护 ----------------
# QQ 自己没有单实例转发：第二次启动真的会再起一个进程、再登录一次同一个号。
# 这里用 flock 锁文件兜底：第一个实例一直持有锁；后续“点图标”再调用本脚本时
# 发现锁被占用，就通过托盘（StatusNotifierItem）的 Activate 把已有实例叫出来，
# 绝不启动第二个 QQ 进程。
#
# 为什么用托盘 Activate 而不是 X11 激活：QQ 把主窗口收进托盘时会把它
# 设为 WM_STATE=Withdrawn（窗口还在但不可见），GNOME/mutter 对 X11 客户端发起的
# _NET_ACTIVE_WINDOW 激活请求不买账；而托盘 SNI 的 Activate 是 QQ 自己的代码路径，
# 实测能把主面板重新映射出来。
LOCK_DIR="$REAL_HOME/.cache/qq-sandbox"
LOCK_FILE="$LOCK_DIR/instance.lock"
mkdir -p "$LOCK_DIR" || exit 1
exec 9>"$LOCK_FILE"

activate_running_qq() {
  # 找桌面 QQ 主进程（cmdline 恰好是 /opt/QQ/qq；NapCat 那个带参数不算）
  local qqpid="" name pid item items
  for pid in $(pgrep -f '^/opt/QQ/qq$' 2>/dev/null); do
    qqpid="$pid"
    break
  done
  [ -n "$qqpid" ] || return 1

  # 在该进程的 D-Bus 连接上找托盘项，逐个试 Activate
  items=$(busctl --user get-property org.kde.StatusNotifierWatcher \
            /StatusNotifierWatcher org.kde.StatusNotifierWatcher \
            RegisteredStatusNotifierItems 2>/dev/null \
          | grep -o '"[^"]*"' | tr -d '"') || return 1
  for item in $items; do
    name="${item%%/*}"
    pid=$(busctl --user list --no-legend 2>/dev/null | awk -v n="$name" '$1==n{print $2}')
    [ "${pid:-}" = "$qqpid" ] || continue
    if busctl --user call "$name" "/${item#*/}" org.kde.StatusNotifierItem \
         Activate ii 0 0 >/dev/null 2>&1; then
      return 0
    fi
  done
  return 1
}

qq_has_visible_main_window() {
  local w geo width
  command -v xdotool >/dev/null 2>&1 || return 1
  for w in $(xdotool search --onlyvisible --class QQ 2>/dev/null); do
    geo=$(xdotool getwindowgeometry "$w" 2>/dev/null | awk '/Geometry:/{print $2}')
    width="${geo%x*}"
    [ "${width:-0}" -ge 1500 ] 2>/dev/null && return 0
  done
  return 1
}

qq_force_show_main_window() {
  # 兜底：QQ 窗口只是被 Withdrawn（unmap）时，直接 X11 map 回来
  local w geo width
  command -v xdotool >/dev/null 2>&1 || return 1
  for w in $(xdotool search --class QQ 2>/dev/null); do
    geo=$(xdotool getwindowgeometry "$w" 2>/dev/null | awk '/Geometry:/{print $2}')
    width="${geo%x*}"
    [ "${width:-0}" -ge 1500 ] 2>/dev/null || continue
    xdotool windowmap "$w" >/dev/null 2>&1 || continue
    xdotool windowraise "$w" >/dev/null 2>&1 || true
    return 0
  done
  return 1
}

qq_process_alive() {
  pgrep -f '^/opt/QQ/qq$' >/dev/null 2>&1
}

# 列出当前持有单实例锁的外部进程（扫 /proc/*/fd 找指向 lock 文件的 fd）。
# 必须排除「自己这棵进程树」（本进程、命令替换子 shell、以及它们的 readlink/ps
# 等临时子进程）：它们只是短暂打开了锁文件，并不是真持锁者，否则会自己杀自己。
lock_holders() {
  local link pid anc ours me=$$ self=$BASHPID
  for link in /proc/[0-9]*/fd/*; do
    [ -L "$link" ] || continue
    [ "$(readlink "$link" 2>/dev/null)" = "$LOCK_FILE" ] || continue
    pid="${link#/proc/}"; pid="${pid%%/*}"
    [ "$pid" = "$me" ] && continue
    [ "$pid" = "$self" ] && continue
    anc="$pid"; ours=0
    for _ in 1 2 3 4 5 6; do
      anc=$(ps -o ppid= -p "$anc" 2>/dev/null | tr -d ' ')
      [ -z "$anc" ] && break
      if [ "$anc" = "$me" ] || [ "$anc" = "$self" ]; then ours=1; break; fi
      [ "$anc" -le 1 ] 2>/dev/null && break
    done
    [ "$ours" = 1 ] && continue
    echo "$pid"
  done | sort -u
}

if ! flock -n 9; then
  if qq_process_alive; then
    # 已有 QQ 实例在运行：唤出已有主面板，绝不启动第二个 QQ
    shown=0
    activate_running_qq || true
    sleep 0.4
    if qq_has_visible_main_window; then
      shown=1
    elif qq_force_show_main_window; then
      shown=1
    fi
    if [ "$shown" = 1 ]; then
      echo "[qq-sandbox] 已有 QQ 在运行，已唤出主面板（未启动新进程）" >&2
    else
      echo "[qq-sandbox] 已有 QQ 在运行，但暂时无法唤出窗口（未启动新进程）" >&2
      command -v notify-send >/dev/null 2>&1 && \
        notify-send -a QQ "QQ 已在运行" "本次没有启动新进程；请稍等或用托盘图标打开" || true
    fi
    exit 0
  fi

  # 没有 QQ 进程却拿不到锁 = 残留锁。
  # 成因：QQ 启动即崩溃后，启动器的注入看门狗子 shell 继承了锁 fd 继续空转（最长 120s），
  # 期间点图标只会打印“已有 QQ 在运行”而永远不启动 QQ —— 表现就是“打不开了”。
  # 锁在没有 QQ 进程时毫无意义，清掉持锁者后照常启动。
  holders=$(lock_holders | tr '\n' ' ')
  echo "[qq-sandbox] 检测到残留锁（无 QQ 进程），持锁进程: ${holders:-未知}，清理后重新启动" >&2
  for p in $holders; do kill "$p" 2>/dev/null || true; done
  for i in $(seq 1 20); do
    flock -n 9 && break
    sleep 0.1
  done
  if ! flock -n 9; then
    echo "[qq-sandbox] 仍无法获得单实例锁，放弃启动" >&2
    command -v notify-send >/dev/null 2>&1 && \
      notify-send -a QQ "QQ 启动失败" "单实例锁被占用且清理失败，请手动结束残留的 qq-sandbox.sh 进程" || true
    exit 1
  fi
  echo "[qq-sandbox] 残留锁已清理，继续启动 QQ" >&2
fi

# 说明：故意不启用 --die-with-parent。
# 启动器（终端 / gtk-launch / 某些桌面环境）fork 完就会退出，父进程一死
# 沙箱会被连坐杀掉；桌面常驻应用不需要这个语义。
ARGS=(
  --unshare-all --share-net
  --new-session
  # 不要设 --hostname！bwrap 改 hostname 后 Qt 会把 WM_CLIENT_MACHINE 写成
  # "qq-sandbox" ≠ 真机 "arch"，mutter 判定窗口来自远程机器，GNOME Shell 的
  # shell-window-tracker 直接给窗口造一个 window:<id> 假 app → dock 里出现
  # 第二个无图标 QQ、窗口标题变成 "QQ（于 qq-sandbox）"。

  # 系统目录：只读
  --ro-bind /usr /usr
  --symlink usr/bin /bin
  --symlink usr/bin /sbin
  --symlink usr/lib /lib
  --symlink usr/lib /lib64
  --ro-bind /etc /etc
  --ro-bind /opt/QQ /opt/QQ
  --ro-bind-try /sys /sys

  --proc /proc
  --dev /dev
  --dev-bind-try /dev/dri /dev/dri
  --tmpfs /dev/shm
  --tmpfs /tmp
  --ro-bind-try /tmp/.X11-unix /tmp/.X11-unix

  # 运行时目录：只挑 GUI/音频/DBus 需要的几项，不整个暴露
  #（整个 /run/user/1000 里还有 ssh-agent、gpg-agent 等套接字，不给 QQ）
  --dir /run
  --dir /run/user
  --dir "$RUNTIME"
  --ro-bind-try /run/systemd/resolve /run/systemd/resolve   # /etc/resolv.conf 指向这里，DNS 要用
  --ro-bind-try "$RUNTIME/bus" "$RUNTIME/bus"
  --ro-bind-try "$RUNTIME/wayland-0" "$RUNTIME/wayland-0"
  --ro-bind-try "$RUNTIME/pipewire-0" "$RUNTIME/pipewire-0"
  --ro-bind-try "$RUNTIME/pulse" "$RUNTIME/pulse"
  # dconf 客户端要写 /run/user/1000/dconf/user；给个临时空目录（不碰真实 dconf）
  --tmpfs "$RUNTIME/dconf"

  # 家目录整体换成空 tmpfs，然后再把白名单目录挂回去
  --tmpfs "$REAL_HOME"
  --chdir "$REAL_HOME"
  --setenv HOME "$REAL_HOME"
  --setenv TMPDIR "$TMP_DIR"
  --setenv XDG_RUNTIME_DIR "$RUNTIME"
  --setenv XDG_SESSION_TYPE "${XDG_SESSION_TYPE:-wayland}"
  --setenv LD_PRELOAD "$INJECT_SO"
)

# X11/Xwayland 认证文件（GNOME 每次会话的 cookie，路径带随机后缀）
if [ -n "${XAUTHORITY:-}" ] && [ -f "${XAUTHORITY:-}" ]; then
  ARGS+=( --ro-bind "$XAUTHORITY" "$XAUTHORITY" )
fi

# 先挂只读父目录，再挂读写子目录（bwrap 按顺序生效，子挂载覆盖父挂载）
for d in "${RO_DIRS[@]}"; do
  ARGS+=( --ro-bind-try "$d" "$d" )
done
for d in "${RW_DIRS[@]}"; do
  if [ -d "$d" ]; then
    ARGS+=( --bind "$d" "$d" )
  else
    echo "[qq-sandbox] 警告：读写目录不存在，跳过: $d" >&2
  fi
done

if [ "${QQ_SANDBOX_DEBUG:-0}" = "1" ]; then
  echo "[qq-sandbox] 调试模式：进入沙箱 shell（家目录内容如下）" >&2
  exec bwrap "${ARGS[@]}" -- /usr/bin/bash
fi

# ---------------- 启动 + 注入看门狗 ----------------
# inject9.so 通过 LD_PRELOAD 进入 QQ 主进程后，会等 wrapper.node 加载完再打 GOT 补丁，
# 然后注入 inject_boot.js（TG 贴纸面板等）。这里再兜一层：若 90s 内没看到 payload 启动，
# 就用 gdb dlopen 兜底注入。
QQ_LOG="$QQ_CONF/launch_inject.log"
INJECT_LOG="$QQ_CONF/inject.log"

# 本次启动是否已走到 payload（用启动前记录的行数做基线，避免误判上一次运行的日志）
payload_started() {
  [ -f "$INJECT_LOG" ] || return 1
  tail -n +$((START_LINES+1)) "$INJECT_LOG" 2>/dev/null | grep -q '\[payload\] start'
}

launch_qq_once() {
  START_LINES=$(($(wc -l < "$INJECT_LOG" 2>/dev/null || echo 0) + 0))
  echo "$(date '+%F %T') 启动 QQ（LD_PRELOAD=$INJECT_SO）" >> "$QQ_LOG"

  # 用发行版自带的 wrapper（会做 libssh2/crash_files 清理），它再 exec /opt/QQ/qq
  bwrap "${ARGS[@]}" -- /usr/bin/linuxqq --force-device-scale-factor=1.5 "$@" &
  BWRAP_PID=$!

  (
    # 关键：看门狗是后台子 shell，绝不能继承单实例锁的 fd 9。
    # 否则 QQ 启动即崩溃时，主启动器已退出而看门狗仍持锁空转 120s，
    # 这期间再点图标只会看到“已有 QQ 在运行”，永远无法重新启动。
    exec 9>&-
    ok=0; pid=""
    for i in $(seq 1 240); do
      pid=$(pgrep -f '^/opt/QQ/qq$' 2>/dev/null | head -1)
      if [ -n "$pid" ] && payload_started; then
        ok=1; break
      fi
      sleep 0.5
    done
    if [ "$ok" = 1 ]; then
      echo "$(date '+%F %T') 注入成功（pid=$pid）" >> "$QQ_LOG"
    else
      pid=$(pgrep -f '^/opt/QQ/qq$' 2>/dev/null | head -1)
      if [ -n "$pid" ]; then
        echo "$(date '+%F %T') LD_PRELOAD 未生效，用 gdb 兜底注入 pid=$pid" >> "$QQ_LOG"
        timeout 90 gdb -q -p "$pid" -batch -ex 'set pagination off' \
          -ex "call (void*) dlopen(\"$INJECT_SO\", 2)" >> "$QQ_LOG" 2>&1 || true
      fi
    fi
  ) >/dev/null 2>&1 &
  local watchdog_pid=$!

  wait "$BWRAP_PID"
  local rc=$?
  kill "$watchdog_pid" 2>/dev/null || true
  return $rc
}

# QQ 启动即崩溃是注入侧的已知竞态（inject9.so 打 wrapper.node GOT 补丁的时机），
# 表现为秒级 SIGSEGV 且 payload 从未启动。这里自动重试，避免用户反复点图标。
# 判据必须同时满足「没走到 payload」+「启动后 20 秒内就退出」：
#   - 用户正常关 QQ（哪怕关得很快）通常已走过 payload，不会误触发；
#   - 注入被临时禁用时 QQ 也能正常用（payload 永远不会出现），长时间使用后关闭不重试，
#     否则会出现“关掉又自己弹回来”的鬼行为。
attempt=1
while :; do
  t0=$(date +%s)
  launch_qq_once "$@"        # 传脚本参数（桌面项 Exec 带 %U：qq:// 链接、收到的文件等）
  rc=$?
  elapsed=$(( $(date +%s) - t0 ))
  if payload_started; then
    echo "$(date '+%F %T') QQ 已退出（bwrap rc=$rc，本次运行 ${elapsed}s）" >> "$QQ_LOG"
    break
  fi
  if [ "$elapsed" -gt 20 ]; then
    echo "$(date '+%F %T') QQ 已退出（bwrap rc=$rc，本次运行 ${elapsed}s，未走到 payload）" >> "$QQ_LOG"
    break
  fi
  if [ "$attempt" -ge 3 ]; then
    echo "$(date '+%F %T') 连续 $attempt 次启动失败（bwrap rc=$rc，${elapsed}s 内退出，payload 未启动）" >> "$QQ_LOG"
    command -v notify-send >/dev/null 2>&1 && \
      notify-send -a QQ "QQ 启动失败" "连续 3 次启动失败（payload 未启动），详见 ~/.config/QQ/launch_inject.log" || true
    exit 1
  fi
  echo "$(date '+%F %T') 本次启动 ${elapsed}s 即退出且 payload 未启动（疑似注入竞态崩溃，bwrap rc=$rc），自动重试 $((attempt+1))/3" >> "$QQ_LOG"
  attempt=$((attempt+1))
  sleep 1
done
