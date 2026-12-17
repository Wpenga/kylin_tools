#!/bin/bash
# 05 缩小 p3 分区（475.4G -> 354.7G），磁盘尾部留给 Windows
# 关键点:
#   1) 分区起始扇区 3328001 绝不能变，只改 size
#   2) 新 size = PV 新大小 743866368 + 4MiB 余量(8192扇区) = 743874560 扇区
#   3) sfdisk -d 输出的 size= 后面带空格，sed 必须写成 'size= *<旧值>'
#   4) LVM 持有分区导致 BLKRRPART busy 是预期的，重启后内核自动读新表
# 用法: sudo bash 05_shrink_partition.sh   （执行后需重启）
set -e

DISK=/dev/nvme0n1
OLD_SIZE=996887181
NEW_SIZE=743874560

# 1. 确认已有分区表备份
[ -f /var/backups/part_table_backup.txt ] || sfdisk -d $DISK > /var/backups/part_table_backup.txt
grep nvme0n1p3 /var/backups/part_table_backup.txt

# 2. 生成新表并写入磁盘（内核重读失败属预期，重启生效）
sed "s/size= *$OLD_SIZE/size=  $NEW_SIZE/" /var/backups/part_table_backup.txt > /tmp/new_table.txt
echo "--- 新 p3 行 ---"
grep nvme0n1p3 /tmp/new_table.txt

sfdisk --force $DISK < /tmp/new_table.txt || true

# 3. 校验磁盘上的表确实已改
echo "--- 磁盘上的新表 ---"
sfdisk -d $DISK | grep nvme0n1p3
grep -q "size=  *$NEW_SIZE" <(sfdisk -d $DISK) || { echo "写入失败！"; exit 1; }

echo "分区表已写入。执行 reboot 后内核生效，用 lsblk 验证 p3=354.7G、尾部出现未分配空间"
