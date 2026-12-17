#!/bin/bash
# 07 恢复 OceanBase 看门狗 crontab（缩卷全部完成、系统稳定后执行）
# 用法: sudo bash 07_restore_services.sh
set -e

# 1. 恢复 crontab（log_del.sh + check_oceanbase.sh）
crontab /var/backups/crontab_root.bak
echo "--- 已恢复 crontab ---"
crontab -l

# 2. 服务状态检查（正常重启过系统的话应全部 active；
#    vul-scanner 可能长期显示 activating，属其启动类型特性，
#    用进程确认是否真的在跑）
echo "--- 服务状态 ---"
systemctl is-active oceanbase nac support stb-service stb-discovery vul-scanner runawesun || true
echo "--- vul-scanner 进程确认 ---"
ps -eo pid,cmd --no-headers | grep -E 'vul_daemon|vul-scanner' | grep -v grep | head -5
