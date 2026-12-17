#!/bin/bash
# 06 配置 GRUB 双系统菜单（Windows 安装完成后执行）
# 前提: Windows 10 已装入 p5(NTFS)，其引导文件已写入 p1(EFI 分区)
#       可用 efibootmgr 看到 "Windows Boot Manager" 条目再执行本脚本
# 用法: sudo bash 06_grub_dual_boot.sh
set -e

# 前置确认
efibootmgr | grep -q "Windows Boot Manager" || { echo "未检测到 Windows Boot Manager，先确认 Windows 装好了"; exit 1; }

# 1. 安装 os-prober（openEuler 22.03 默认未装/未启用）
dnf install -y os-prober

# 2. 允许 os-prober 扫描其他系统
grep -q GRUB_DISABLE_OS_PROBER /etc/default/grub || \
    echo "GRUB_DISABLE_OS_PROBER=false" >> /etc/default/grub

# 3. 备份并重新生成 grub.cfg
#    本机 UEFI 引导，真正的配置文件在 EFI 目录，/boot/grub2/grub.cfg 不存在！
cp /boot/efi/EFI/openEuler/grub.cfg /boot/efi/EFI/openEuler/grub.cfg.bak.$(date +%Y%m%d_%H%M)
grub2-mkconfig -o /boot/efi/EFI/openEuler/grub.cfg

# 4. 校验 Windows 启动项已生成
grep -A4 "Windows Boot Manager" /boot/efi/EFI/openEuler/grub.cfg || { echo "未找到 Windows 启动项！"; exit 1; }

# 5. 移除 GRUB 密码认证（若 00_header 中硬编码了 superusers/pbkdf2，
#    os-prober 生成的 Windows 菜单项无 --unrestricted，选择时会被
#    "Enter username:" 拦截。本机无人知晓密码，直接解除认证）
cp /etc/grub.d/00_header /var/backups/grub_00_header.bak
if grep -q '^password_pbkdf2' /etc/grub.d/00_header; then
    LINE1=$(grep -n '^set superusers' /etc/grub.d/00_header | head -1 | cut -d: -f1)
    LINE2=$(grep -n '^password_pbkdf2' /etc/grub.d/00_header | head -1 | cut -d: -f1)
    sed -i "${LINE1},${LINE2}s/^/# /" /etc/grub.d/00_header
    grub2-mkconfig -o /boot/efi/EFI/openEuler/grub.cfg
    echo "已解除 GRUB 认证限制"
fi

# 6. 防止"启动成功后自动隐藏菜单"，并展示最终菜单
grub2-editenv - unset menu_auto_hide
echo "--- 最终菜单 ---"
grep -E '^menuentry' /boot/efi/EFI/openEuler/grub.cfg
echo "完成。重启即可看到双系统菜单（默认 openEuler，5 秒超时）"
