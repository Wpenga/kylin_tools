# usbcam-mic-gain-fix — SPCA2650 USB 摄像头麦克风增益修复套件

修复 Sunplus SPCA2650 系列 USB 摄像头（USB ID `1bcf:28c*`）的固件缺陷：
**每次开始录音/开流时，固件会把内部麦克风增益复位回默认值**，而系统不知情不会重发，导致录音音量忽大忽小。

本套件通过守护进程在检测到采集开始后，按配置的时间点重写硬件增益，并可锁定输入音量，保证录音音量稳定。

## 包内文件

| 文件 | 目标路径（部署后） | 说明 |
|---|---|---|
| `deploy-usbcam-mic-fix.sh` | — | 一键部署脚本（root 执行） |
| `usbcam-mic-gain-fix` | `/usr/local/sbin/` | 守护进程（bash），核心逻辑 |
| `usbcam-mic-tuner` | `/usr/local/bin/` | 调节界面（Python3 + PyQt5），编辑 `/etc` 配置 |
| `usbcam-mic-gain-fix.service` | `/etc/systemd/system/` | systemd 服务单元，开机自启 |
| `usbcam-mic-gain-fix.conf` | `/etc/` | 参数配置文件 |
| `usbcam-mic-tuner.desktop` | `/usr/share/applications/` | 桌面启动器（应用菜单“音视频”分类） |
| `usbcam-mic-gain-fix.service.old-draft` | — | 旧版草稿存档，不参与部署 |

## 部署

```bash
# 把整个目录拷到目标机（麒麟/arm64 桌面机），然后：
sudo bash deploy-usbcam-mic-fix.sh
```

脚本行为：校验文件齐全 → 按上表路径安装 → **已存在的 conf 保留现值不覆盖** → 检查依赖（python3/pactl/amixer/python3-pyqt5，缺失仅警告）→ `systemctl enable --now` 启动服务。

卸载：

```bash
sudo systemctl disable --now usbcam-mic-gain-fix.service
sudo rm -f /usr/local/sbin/usbcam-mic-gain-fix /usr/local/bin/usbcam-mic-tuner \
           /etc/systemd/system/usbcam-mic-gain-fix.service \
           /usr/share/applications/usbcam-mic-tuner.desktop
# 配置文件按需保留或删除: /etc/usbcam-mic-gain-fix.conf
```

## 工作原理

守护进程每 0.2 秒（`POLL`，内置）轮询：

1. 扫描 `/proc/asound/card*/usbid`，按 `USB_MATCH` 通配符匹配摄像头声卡
2. 读取 `pcm0c/sub0/status`，检测采集流从空闲变为 `state: RUNNING`
3. 按 `DELAYS` 配置的时间点（开流后 0.5 / 1.5 / 3 秒）重写硬件增益（先 ±1 再还原，强制驱动下发固件）
4. `LOCK=1` 时按 `LOCK_INTERVAL` 周期通过 PulseAudio 重设输入音量，防止浏览器/应用自动调低

配置文件每轮循环重读，**改完保存即生效**，无需重启服务。

## 配置参数（/etc/usbcam-mic-gain-fix.conf）

| 参数 | 默认值 | 说明 |
|---|---|---|
| `ENABLED` | `1` | 1=启用 0=停用 |
| `USB_MATCH` | `1bcf:28c*` | 摄像头 USB ID 通配符（匹配 `/proc/asound/cardN/usbid`） |
| `PA_MATCH` | `SPCA2650` | PulseAudio 信源名关键字 |
| `VOLUME` | `80` | 开流时输入音量（%，>100 为软件放大，0=不设置） |
| `DELAYS` | `0.5 1.5 3` | 开流后重写硬件增益的时间点（秒，空格分隔） |
| `LOCK` | `1` | 录音期间锁定输入音量（防浏览器自动调低） |
| `LOCK_INTERVAL` | `2` | 锁定时的重设周期（秒） |

以上参数均可在 GUI（“USB麦克风增益调节”）中修改，保存即写入 conf。

## 验证与排查

```bash
# 服务状态与日志
systemctl status usbcam-mic-gain-fix
journalctl -u usbcam-mic-gain-fix -f

# 确认摄像头枚举卡号（卡号重启后会漂移，勿写死）
for d in /proc/asound/card*; do echo "$d: $(cat $d/usbid 2>/dev/null)"; done

# 读当前硬件增益（值域 0~3072，对应 4~16 dB）
amixer -c <卡号> cget name="Mic Capture Volume"

# PulseAudio 输入音量（VOLUME 参数作用层）
pactl list short sources | grep -i spca
pactl get-source-volume <信源名>

# 手动开流测试：开始录音后观察增益是否被自动重写
arecord -D hw:<卡号>,0 -f cd /tmp/test.wav -d 10
```

常见问题：

- **卡号漂移**：重启后 card 编号会变，匹配一律走 `USB_MATCH`，不要用固定卡号
- **GUI 打不开**：确认已安装 `python3-pyqt5`（`apt install python3-pyqt5`）
- **增益不生效**：检查 `ENABLED=1`、`journalctl` 有无报错、`USB_MATCH` 是否与实际 usbid 一致
- **旧版草稿**：`usbcam-mic-gain-fix.service.old-draft` 中写死了 `1bcf:28c5`，与实际设备 `28c4` 不符，已被新方案取代，仅作历史参考

## 环境要求

- 麒麟 V10 / Ubuntu 系桌面（已验证 arm64），systemd + PulseAudio
- 依赖：`alsa-utils`（amixer）、`pulseaudio-utils`（pactl）、GUI 需 `python3-pyqt5`
- 首次部署来源机：192.168.20.33（2026-12-04 抓取的现网版本）
