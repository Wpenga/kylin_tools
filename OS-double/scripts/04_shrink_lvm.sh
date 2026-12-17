#!/bin/bash
# 04 缩小 LVM: home 389.7G -> 269G，root 挪出 PV 尾部，PV 缩到 354.7G
# 前提: 03_stop_services.sh 已执行，/home 无业务占用
# 布局依据(缩卷前): swap@PE0-4018 | home@4019-103769 | root@103770-121689 (PE=4MiB)
# 目标: 磁盘尾部空出 ~120G 给 Windows
# 用法: sudo bash 04_shrink_lvm.sh
set -e

# 动作前先看布局，换机器必须人工核对
pvs -o pv_name,vg_name,lv_name,pvseg_start,pvseg_size --segments | sort -k3

# 1. 卸载 /home（当前 shell 若在 /home 下会占用，先切走）
cd /
umount /home

# 2. 缩 home 到 269G（-r 自动先缩 ext4 并 fsck）
lvreduce -r -L 269G /dev/openeuler/home

# 3. 挂回并验证数据完整
mount /dev/openeuler/home /home
df -h /home
ls /home/

# 4. pvmove 把 root LV 迁出 PV 尾部（在线迁移，root 挂载不受影响）
#    迁移后: home@4019-72882 | root@72883-90802 | 空闲@90803-121689
pvmove --alloc anywhere -n /dev/openeuler/root /dev/nvme0n1p3

# 5. 缩 PV 到 90804 PE × 4MiB = 363216MiB
#    注意: 目标大小比理论值多留 1 个 PE 余量（元数据对齐会吃掉），并加 --yes 跳过交互
pvresize --yes --setphysicalvolumesize 363216m /dev/nvme0n1p3

# 6. 最终确认
pvs
lvs
pvs -o pv_name,vg_name,lv_name,pvseg_start,pvseg_size --segments | sort -k3
echo "LVM 缩卷完成，PV 尾部已空出 ~120G"
