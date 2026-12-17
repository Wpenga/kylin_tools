#!/bin/bash
# 03 临时停掉 /home 上的业务服务（缩卷前必须）
# 服务清单: oceanbase / nac / support / stb-service / stb-discovery / vul-scanner / runawesun
# 注意: crontab 里 /opt/tools/check_oceanbase.sh 每 5 分钟拉起 OceanBase，必须先移除
# 用法: sudo bash 03_stop_services.sh
set -e

# 1. 备份并临时移除看门狗 crontab（07_restore_services.sh 恢复）
if ! [ -f /var/backups/crontab_root.bak ]; then
    crontab -l > /var/backups/crontab_root.bak
fi
crontab -l | grep -v check_oceanbase | crontab -
echo "--- 当前 crontab（看门狗已移除）---"
crontab -l

# 2. 停服务（业务服务在前，数据库在后）
systemctl stop vul-scanner stb-service stb-discovery support nac runawesun oceanbase
sleep 5

# 3. 状态确认
echo "--- 服务状态 ---"
systemctl is-active vul-scanner stb-service stb-discovery support nac runawesun oceanbase || true

# 4. 残留占用检查（除本脚本自身进程外应为空）
echo "--- /home 残留占用 ---"
for p in /proc/[0-9]*; do
    cwd=$(readlink "$p/cwd" 2>/dev/null)
    case "$cwd" in
        /home*) echo "PID $(basename $p) cwd=$cwd cmd=$(cat $p/comm 2>/dev/null)" ;;
    esac
done
