#!/usr/bin/env bash
#===============================================================
# 网卡重命名脚本 (临时改名 + systemd link 文件固化)
# 适用: openEuler / 其他 systemd 发行版, 需 root 权限
# 用法: sudo bash rename_nic.sh
# 流程: 输入原网卡名 -> 输入MAC(自动校验匹配) -> 输入新网卡名
#       -> 临时改名 -> 写 /etc/systemd/network/70-rename-<新名>.link
#===============================================================

# ---------- 权限检查 ----------
if [ "$(id -u)" -ne 0 ]; then
    echo "错误: 请用 root 或 sudo 运行本脚本"
    exit 1
fi

# ---------- 工具函数 ----------
# 归一化 MAC: 去空格, 横线->冒号, 统一小写
norm_mac() {
    echo "$1" | tr -d ' ' | tr '-' ':' | tr 'A-F' 'a-f'
}

is_valid_mac() {
    echo "$1" | grep -Eq '^([0-9a-f]{2}:){5}[0-9a-f]{2}$'
}

# ---------- 输入 1: 原网卡名 ----------
read -rp "请输入要修改的原网卡名 (如 enp5s0f1u4u1): " ORIG_NAME
ORIG_NAME=$(echo "$ORIG_NAME" | xargs)
if [ -z "$ORIG_NAME" ]; then
    echo "错误: 网卡名不能为空"; exit 1
fi
if [ ! -d "/sys/class/net/$ORIG_NAME" ]; then
    echo "错误: 网卡 [$ORIG_NAME] 不存在, 当前网卡列表:"
    ls /sys/class/net/ | sed 's/^/  - /'
    exit 1
fi

# ---------- 输入 2: MAC 地址并校验 ----------
read -rp "请输入该网卡的 MAC 地址 (如 20:7b:d2:4e:a1:0a): " INPUT_MAC
CUR_MAC=$(cat "/sys/class/net/$ORIG_NAME/address")
NORM_IN=$(norm_mac "$INPUT_MAC")
NORM_CUR=$(norm_mac "$CUR_MAC")
if ! is_valid_mac "$NORM_IN"; then
    echo "错误: MAC 格式不正确 [$INPUT_MAC], 应为 xx:xx:xx:xx:xx:xx"
    exit 1
fi
if [ "$NORM_IN" != "$NORM_CUR" ]; then
    echo "错误: MAC 不匹配!"
    echo "  网卡 [$ORIG_NAME] 的实际 MAC: $NORM_CUR"
    echo "  你输入的 MAC            : $NORM_IN"
    exit 1
fi
echo "校验通过: [$ORIG_NAME] 的 MAC 确实是 $NORM_CUR"

# ---------- 输入 3: 新网卡名 ----------
read -rp "请输入新的网卡名 (如 eno2): " NEW_NAME
NEW_NAME=$(echo "$NEW_NAME" | xargs)
if [ -z "$NEW_NAME" ]; then
    echo "错误: 新网卡名不能为空"; exit 1
fi
if ! echo "$NEW_NAME" | grep -Eq '^[a-zA-Z0-9_-]{1,15}$'; then
    echo "错误: 新网卡名不合法 (长度<=15, 仅限字母/数字/下划线/横线)"
    exit 1
fi
if [ "$NEW_NAME" = "$ORIG_NAME" ]; then
    echo "新旧网卡名相同, 跳过临时改名, 仅检查/更新固化配置"
elif [ -d "/sys/class/net/$NEW_NAME" ]; then
    echo "错误: 新网卡名 [$NEW_NAME] 已被其他网卡占用"
    exit 1
fi

# ---------- 清理旧的固化文件 (同一 MAC 的多个 .link 会冲突, 先到先得) ----------
LINK_DIR=/etc/systemd/network
LINK_FILE="$LINK_DIR/70-rename-$NEW_NAME.link"
mkdir -p "$LINK_DIR"
for f in "$LINK_DIR"/*.link; do
    [ -e "$f" ] || continue
    [ "$f" = "$LINK_FILE" ] && continue
    if grep -qi "MACAddress=$NORM_CUR" "$f"; then
        echo "发现旧固化文件 [$f] 匹配同一 MAC, 已移除避免冲突"
        rm -f "$f"
    fi
done

# ---------- 临时改名 ----------
if [ "$NEW_NAME" != "$ORIG_NAME" ]; then
    echo "注意: 改名会短暂中断该网卡的连接"
    # 先让 NetworkManager 释放该设备
    if command -v nmcli >/dev/null 2>&1; then
        nmcli device disconnect "$ORIG_NAME" >/dev/null 2>&1 || true
    fi
    ip link set "$ORIG_NAME" down
    ip addr flush dev "$ORIG_NAME"
    if ! ip link set "$ORIG_NAME" name "$NEW_NAME"; then
        echo "错误: 内核改名失败, 尝试恢复原网卡"
        ip link set "$ORIG_NAME" up
        exit 1
    fi
    ip link set "$NEW_NAME" up
    echo "临时改名完成: $ORIG_NAME -> $NEW_NAME"
    # 重新激活 NetworkManager 连接
    if command -v nmcli >/dev/null 2>&1; then
        nmcli device reconnect "$NEW_NAME" >/dev/null 2>&1 \
            || nmcli connection up "$NEW_NAME" >/dev/null 2>&1 \
            || echo "提示: NM 未自动重连, 请手动执行: nmcli connection up <连接名>"
    fi
fi

# ---------- 写固化文件 ----------
cat > "$LINK_FILE" <<EOF
[Match]
MACAddress=$NORM_CUR

[Link]
Name=$NEW_NAME
NamePolicy=
EOF
echo "固化文件已写入: $LINK_FILE"
echo "---------- 文件内容 ----------"
cat "$LINK_FILE"
echo "-------------------------------"

# ---------- 用 udevadm test 验证固化配置能被正确解析 ----------
if command -v udevadm >/dev/null 2>&1; then
    if udevadm test "/sys/class/net/$NEW_NAME" 2>&1 | grep -q "$LINK_FILE is applied"; then
        echo "udev 验证通过: 固化文件已生效"
    else
        echo "警告: udevadm test 未见固化文件生效标记, 请手动检查:"
        echo "  udevadm test /sys/class/net/$NEW_NAME 2>&1 | grep -iE 'link|name'"
    fi
fi

# ---------- NM 连接提示 ----------
if command -v nmcli >/dev/null 2>&1; then
    echo ""
    echo "提示: 固化后如需自动配 IP, 确认 NM 连接绑定了 ifname=$NEW_NAME + MAC=$NORM_CUR, 例如:"
    echo "  nmcli connection add type ethernet con-name $NEW_NAME ifname $NEW_NAME \\"
    echo "    802-3-ethernet.mac-address $NORM_CUR \\"
    echo "    ipv4.method manual ipv4.addresses <IP>/<掩码位> \\"
    echo "    ipv4.gateway <网关> ipv4.dns <DNS> connection.autoconnect yes"
fi
