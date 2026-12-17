#!/bin/bash
# 02 禁用 NVMe 的 dm-multipath（单盘 NVMe 不需要 multipath）
# 关键点: 仅写 /etc/multipath.conf 黑名单不够 —— initramfs 里打包的是
#        生成时的旧配置，开机阶段仍会创建 mpath 设备。
#        必须同时从 initramfs 剔除 multipath 模块并重新 dracut -f。
# 用法: sudo bash 02_disable_multipath.sh   （执行后需重启）
set -e

# 1. multipath 黑名单 NVMe
cat > /etc/multipath.conf << 'EOF'
blacklist {
        devnode "^nvme"
}
EOF
cat /etc/multipath.conf

# 2. 从 initramfs 剔除 multipath 模块
cat > /etc/dracut.conf.d/no-multipath.conf << 'EOF'
omit_dracutmodules+=" multipath "
EOF

# 3. 禁用 multipathd 服务与 socket（防止 socket 激活拉起）
systemctl disable --now multipathd.socket 2>/dev/null || true
systemctl disable --now multipathd        2>/dev/null || true

# 4. 重建 initramfs
dracut -f

# 5. 验证
echo "新 initramfs 中 multipath 文件数（应接近 0）:"
echo "  $(lsinitrd /boot/initramfs-$(uname -r).img | grep -c multipath)"
echo "请执行 reboot，重启后用 lsblk 确认 mpath 设备消失、PV 直接在 /dev/nvme0n1p3 上"
