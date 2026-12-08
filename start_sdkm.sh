#!/bin/bash
# SDK Manager 一键启动脚本 (VirtualBox + GNOME Wayland 环境)
# 用法: ~/start_sdkm.sh
# 作用: 自动清理残留实例 -> 从当前图形会话提取 DISPLAY/XAUTHORITY -> 强制 X11 模式启动

# 1. 若已有实例在运行，先杀掉（Electron 单实例锁会导致再次启动不弹窗）
if pgrep -x sdkmanager-gui >/dev/null 2>&1; then
  echo "[i] 检测到残留 SDK Manager 实例，正在清理..."
  pkill -9 -x sdkmanager-gui
  sleep 2
fi

# 2. 从正在运行的图形会话进程里提取真实 DISPLAY / XAUTHORITY
#    (优先 gsd-xsettings/gnome-shell 等长期存活的 GUI 进程)
display=""
xauth=""
for p in $(pgrep -u "$USER" -f 'gsd-xsettings|gnome-shell|Xwayland' | head -5); do
  d=$(tr '\0' '\n' < "/proc/$p/environ" 2>/dev/null | grep '^DISPLAY=' | cut -d= -f2-)
  a=$(tr '\0' '\n' < "/proc/$p/environ" 2>/dev/null | grep '^XAUTHORITY=' | cut -d= -f2-)
  [ -n "$d" ] && display="$d"
  [ -n "$a" ] && xauth="$a"
  [ -n "$display" ] && [ -n "$xauth" ] && break
done

# 3. 兜底: GNOME Wayland 标准值
[ -z "$display" ] && display=":0"
[ -z "$xauth" ] && xauth=$(ls -1 /run/user/$(id -u)/.mutter-Xwaylandauth.* 2>/dev/null | head -1)

echo "[i] DISPLAY=$display XAUTHORITY=$xauth"
if [ ! -f "$xauth" ]; then
  echo "[!] 警告: XAUTHORITY 文件不存在，请确认已登录图形桌面"
fi

# 4. 强制 X11 (XWayland) 模式启动，避免 Wayland 下窗口不显示
DISPLAY="$display" XAUTHORITY="$xauth" ELECTRON_OZONE_PLATFORM_HINT=x11 \
  nohup /usr/bin/sdkmanager >/tmp/sdkm.log 2>&1 &

sleep 8
if pgrep -x sdkmanager-gui >/dev/null 2>&1; then
  echo "[OK] SDK Manager 已启动，日志: /tmp/sdkm.log"
else
  echo "[!] 启动失败，日志内容:"
  cat /tmp/sdkm.log
fi
