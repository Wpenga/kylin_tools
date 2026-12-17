# openEuler + Windows 10 物理双系统部署记录

> 机器：192.168.0.131（原 192.168.0.28，DHCP 自动变更，同一台机器）
> 系统：openEuler 22.03 LTS（UEFI 引导）| CPU：海光 C86-4G | GPU：NVIDIA [10de:28a0]
> 日期：2026-12-17
> 目标：原盘（476.9G NVMe，openEuler 独占）压缩出约 120G 安装 Windows 10，GRUB 菜单双系统切换

## 一、原始磁盘布局与最终布局

```
原始布局                                最终布局
nvme0n1 (476.9G, GPT)                   nvme0n1 (476.9G, GPT)
├─ p1  600M   EFI  (vfat)               ├─ p1  600M   EFI  (vfat，Windows 共用)
├─ p2  1G     /boot (ext4)              ├─ p2  1G     /boot (ext4)
└─ p3  475.4G LVM 整盘                  ├─ p3  354.7G LVM
   ├─ root  70G                            ├─ root  70G（PV 尾部已挪出）
   ├─ swap  15.7G                          ├─ swap  15.7G
   └─ home  389.7G（仅用 19G）             └─ home  269G
                                        └─ 未分配 120.6G → Windows 装完后：
                                           p4 16M (MSR) + p5 120.6G NTFS (C:)
```

## 二、关键结论 / 踩坑记录

| # | 问题 | 结论 |
|---|------|------|
| 1 | ext4/LVM 无法在线缩小 | 必须卸载 /home，因此必须先停掉所有占用 /home 的服务 |
| 2 | /home 上跑着生产服务 | OceanBase、stb-service、stb-discovery、support、nac、vul-scanner 全是 systemd 单元，开机自启；另有 crontab 看门狗每 5 分钟拉起 OceanBase，停库前必须先禁用 |
| 3 | NVMe 被 dm-multipath 包裹 | 只改 /etc/multipath.conf 黑名单不够——initramfs 里打包了旧配置，开机阶段照样建 mpath 设备。必须 `omit_dracutmodules+=" multipath "` + `dracut -f` |
| 4 | PV 尾部被 root LV 占用 | `pvmove --alloc anywhere -n openeuler/root` 把 root 迁到空闲区，尾部才能缩 |
| 5 | pvresize 差一个 PE | 元数据对齐会吃掉余量，目标大小多加 4MiB（1 个 PE），并加 `--yes` 跳过交互确认 |
| 6 | sfdisk -d 输出有空格 | `size=   996887181` 等号后带空格，sed 匹配必须写成 `s/size= *996887181/size=  743874560/`，否则静默不生效（第一次就栽在这） |
| 7 | 缩分区时内核报 busy | LVM 持有分区，`BLKRRPART` 必然失败，属预期：sfdisk 已写入磁盘，**重启后内核读新表**生效 |
| 8 | GRUB 双系统 | openEuler 需 `os-prober` + `GRUB_DISABLE_OS_PROBER=false`，重新生成配置自动出现 Windows Boot Manager |
| 9 | 选 Windows 出现 "Enter username:" | `/etc/grub.d/00_header` 第 383-384 行硬编码了 `superusers=root` + pbkdf2 密码（此前有人执行过 grub2-setpassword），os-prober 生成的 Windows 菜单项不带 `--unrestricted`，选择时被 GRUB 认证拦截。解决：注释掉 00_header 中这两行，重新 `grub2-mkconfig`（备份在 `/var/backups/grub_00_header.bak`） |

## 三、操作步骤总览（脚本执行顺序）

> 脚本编号即执行顺序，全部用 `sudo bash scripts/XX_*.sh` 运行。
> **两处【重启】不能省**：02 之后（initramfs 生效）、05 之后（内核读新分区表）。

```
【阶段一：openEuler 内准备】
  scripts/01_backup_home.sh      备份 /home + 分区表 + crontab（完成后建议先拷 U 盘留存）
  scripts/02_disable_multipath.sh  禁用 NVMe multipath
  →【重启】
  scripts/03_stop_services.sh    临时禁看门狗 + 停业务服务（用 07 恢复）
  scripts/04_shrink_lvm.sh       home 389.7G→269G，pvmove root 出尾部，PV 缩到 354.7G
  scripts/05_shrink_partition.sh p3 分区 475.4G→354.7G
  →【重启】（验证：lsblk 应看到 p3=354.7G、尾部 120G 未分配；07 恢复服务）

【阶段二：人工操作】
  Rufus 制作 U 盘(GPT/UEFI) → 安装 Windows 10 到"未分配空间"
  （三个现有分区一概不碰）

【阶段三：收尾】
  scripts/06_grub_dual_boot.sh   装 os-prober 生成双系统菜单 + 解除 GRUB 认证
  scripts/07_restore_services.sh 恢复 crontab 看门狗（若未重启过系统）
```

> 本机（192.168.0.131）以上步骤已全部执行完毕，脚本仅作为重装/换机时的操作手册。

## 四、脚本清单

| 脚本 | 作用 | 执行时机 |
|------|------|----------|
| [01_backup_home.sh](scripts/01_backup_home.sh) | 打包备份 /home | 最先执行 |
| [02_disable_multipath.sh](scripts/02_disable_multipath.sh) | 剔除 multipath 并重建 initramfs | 备份后，重启前 |
| [03_stop_services.sh](scripts/03_stop_services.sh) | 禁看门狗 + 停业务服务 | 重启后、缩卷前 |
| [04_shrink_lvm.sh](scripts/04_shrink_lvm.sh) | 缩 home LV / PV（含 pvmove） | 服务停后 |
| [05_shrink_partition.sh](scripts/05_shrink_partition.sh) | 改写 p3 分区表 | pvresize 后，重启前 |
| [06_grub_dual_boot.sh](scripts/06_grub_dual_boot.sh) | 装 os-prober 生成双系统菜单 | Windows 装完后 |
| [07_restore_services.sh](scripts/07_restore_services.sh) | 恢复 crontab 看门狗 | 缩卷完成后 |

> 脚本为一次性操作记录的固化版本，针对本机（LVM 名/路径已硬编码），换机器需先核对：
> `lsblk`、`pvs -o pv_name,lv_name,pvseg_start,pvseg_size --segments`、`vgs`。

## 五、恢复手段（万一出问题）

| 对象 | 备份位置 |
|------|----------|
| /home 全部数据 | 服务器 `/var/backups/home_backup_131.tar`（8.9G，建议另拷 U 盘） |
| 分区表 | 服务器 `/var/backups/part_table_backup.txt`，还原：`sfdisk --force /dev/nvme0n1 < part_table_backup.txt` |
| root crontab | 服务器 `/var/backups/crontab_root.bak`，还原：`crontab /var/backups/crontab_root.bak` |
| grub.cfg | 服务器 `/boot/efi/EFI/openEuler/grub.cfg.bak.*` |
| Windows 启动被覆盖 | UEFI 启动菜单选 `EulerOS`，或 `efibootmgr -o 0002,0006` 调整顺序 |

## 六、事后清理（可选）

```bash
# 确认稳定后可删
rm /home/admin/下载/Win10_22H2.iso        # 5.7G Win10 ISO
rm /var/backups/home_backup_131.tar       # 8.9G 备份（先确认 U 盘已有）
# VFIO 直通实验残留（本机已改双系统方案，不再需要）
# /etc/default/grub、/etc/grub.d/40_custom 中的 VFIO 启动项、/etc/modprobe.d/vfio.conf
```
