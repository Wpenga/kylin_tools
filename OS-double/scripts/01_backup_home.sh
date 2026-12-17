#!/bin/bash
# 01 备份 /home 数据到 /var/backups（排除 ISO、虚拟机文件、缓存）
# 用法: sudo bash 01_backup_home.sh
# 说明: 本脚本在 192.168.0.131 (openEuler 22.03) 上执行过一次，
#       产物 /var/backups/home_backup_131.tar (8.9G)
set -e

BACKUP_DIR=/var/backups
BACKUP_TAR=$BACKUP_DIR/home_backup_131.tar

mkdir -p "$BACKUP_DIR"

tar -cf "$BACKUP_TAR" \
    --exclude='/home/admin/下载' \
    --exclude='/home/admin/vms' \
    --exclude='/home/admin/.cache' \
    --exclude='/home/admin/.nv' \
    --exclude='lost+found' \
    /home/admin /home/ds /home/opt

# 同时备份分区表和 root crontab（后面缩分区/恢复看门狗都要用）
sfdisk -d /dev/nvme0n1 > "$BACKUP_DIR/part_table_backup.txt"
crontab -l > "$BACKUP_DIR/crontab_root.bak" 2>/dev/null || true

chown admin:admin "$BACKUP_TAR" 2>/dev/null || true
ls -lh "$BACKUP_DIR"
echo "备份完成。建议拷贝到 U 盘留存后再继续后续操作。"
