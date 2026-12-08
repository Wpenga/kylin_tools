#!/bin/bash
# usbcam-mic-gain-fix 一键部署脚本
# 作用: 在麒麟/arm64 桌面机上部署 SPCA2650 USB 摄像头麦克风增益修复套件
#   1. 守护进程 usbcam-mic-gain-fix   -> /usr/local/sbin/  (开流后按 DELAYS 时间点重写硬件增益 + 锁定音量)
#   2. 调节界面   usbcam-mic-tuner    -> /usr/local/bin/   (PyQt5 GUI, 编辑 /etc 配置)
#   3. systemd 服务 usbcam-mic-gain-fix.service -> /etc/systemd/system/  (开机自启)
#   4. 配置文件   usbcam-mic-gain-fix.conf  -> /etc/       (已存在则保留现值, 不覆盖)
#   5. 桌面启动器 usbcam-mic-tuner.desktop -> /usr/share/applications/
# 用法: 把本脚本与本目录下其余 5 个文件拷到目标机同一目录, 然后:
#   sudo bash deploy-usbcam-mic-fix.sh
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"

# 部署前校验: 5 个配套文件必须齐全
for f in usbcam-mic-gain-fix usbcam-mic-tuner usbcam-mic-gain-fix.service \
         usbcam-mic-gain-fix.conf usbcam-mic-tuner.desktop; do
  [ -r "$SCRIPT_DIR/$f" ] || { echo "错误: 缺少文件 $SCRIPT_DIR/$f" >&2; exit 1; }
done
[ "$(id -u)" -eq 0 ] || { echo "错误: 请用 root 执行 (sudo bash $0)" >&2; exit 1; }

echo "==> 安装文件"
install -m 755 "$SCRIPT_DIR/usbcam-mic-gain-fix"      /usr/local/sbin/usbcam-mic-gain-fix
install -m 755 "$SCRIPT_DIR/usbcam-mic-tuner"         /usr/local/bin/usbcam-mic-tuner
install -m 644 "$SCRIPT_DIR/usbcam-mic-gain-fix.service" /etc/systemd/system/usbcam-mic-gain-fix.service
install -m 644 "$SCRIPT_DIR/usbcam-mic-tuner.desktop"    /usr/share/applications/usbcam-mic-tuner.desktop

# 配置文件: 首次部署才写入, 保留现场已调好的参数 (GUI 保存即生效)
if [ -e /etc/usbcam-mic-gain-fix.conf ]; then
  echo "==> /etc/usbcam-mic-gain-fix.conf 已存在, 保留现值"
else
  install -m 664 "$SCRIPT_DIR/usbcam-mic-gain-fix.conf" /etc/usbcam-mic-gain-fix.conf
fi

# GUI/守护依赖检查 (缺了只提示, 不阻断 —— 可先装服务后补 GUI)
for dep in python3 pactl amixer; do
  command -v "$dep" >/dev/null 2>&1 || echo "警告: 未找到 $dep, 相关功能不可用" >&2
done
dpkg -s python3-pyqt5 >/dev/null 2>&1 || echo "提示: 建议安装 python3-pyqt5 以使用调节界面 (apt install python3-pyqt5)" >&2

echo "==> 启动服务"
systemctl daemon-reload
systemctl enable --now usbcam-mic-gain-fix.service

sleep 1
echo "==> 部署完成, 服务状态:"
systemctl --no-pager --lines=0 status usbcam-mic-gain-fix.service || true
echo
echo "验证麦克风增益:  for d in /proc/asound/card*; do case \"\$(cat \$d/usbid 2>/dev/null)\" in 1bcf:28c*) amixer -c \${d##*card} cget name='Mic Capture Volume';; esac; done"
echo "打开调节界面:    应用菜单 -> 音视频 -> USB麦克风增益调节, 或命令行: /usr/local/bin/usbcam-mic-tuner"
