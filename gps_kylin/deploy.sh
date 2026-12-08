#!/bin/bash
# 北斗定位查看工具部署脚本（在麒麟/arm64 目标机上以 sudo 运行）
# 用法: sudo bash deploy.sh
set -e
cd "$(dirname "$0")"

if [ "$(id -u)" -ne 0 ]; then
  echo "请用 sudo 运行: sudo bash $0"
  exit 1
fi

# PyQt5 依赖检查（缺失则提示安装，不强制）
if ! python3 -c 'import PyQt5' 2>/dev/null; then
  echo "[提示] 目标机缺少 PyQt5，可执行: sudo apt install python3-pyqt5"
fi

# 主程序与桌面启动器
install -m 755 gps-kylin-tuner.py /usr/local/bin/gps-kylin-tuner
install -m 644 gps-kylin-tuner.desktop /usr/share/applications/

# 串口权限：把当前桌面登录用户加入 dialout 组（重新登录后生效）
user=$(logname 2>/dev/null || echo "${SUDO_USER:-test}")
usermod -aG dialout "$user" 2>/dev/null || true

update-desktop-database /usr/share/applications 2>/dev/null || true
echo "部署完成：桌面/菜单出现「北斗定位查看」；$user 已加入 dialout 组（需注销重登录后串口权限生效）"
