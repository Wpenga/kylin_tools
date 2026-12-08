# 北斗定位查看工具（gps-kylin-tuner）

面向麒麟系统 / arm64 的北斗定位查看界面。打开串口接收 `$BD` 开头的 NMEA 0183 文本语句，解析 BDGGA/BDRMC/BDGSA/BDGSV/BDGLL/BDVTG/BDGST/BDZDA/BDTXT 等语句，实时显示经纬度、卫星信噪比、海拔、速度、航向、精度因子、天线状态等信息。

解析依据：SkyLab SKG122DB 规格书 7.1 节 NMEA 消息格式。

## 文件说明

| 文件 | 说明 |
| --- | --- |
| `gps-kylin-tuner.py` | 主程序（PyQt5 图形界面） |
| `deploy.sh` | 部署脚本（目标机上以 sudo 运行） |
| `gps-kylin-tuner.desktop` | 桌面启动器，安装后菜单显示「北斗定位查看」 |
| `ui-preview.png` | 界面截图 |
| `gps-kylin-tuner copy.py` | 历史备份，不参与部署 |

## 运行环境

- Linux（麒麟 / arm64），串口使用标准库 `termios` 实现，无需 pyserial
- Python3 + PyQt5：`sudo apt install python3-pyqt5`

## 使用方法

```bash
# 指定串口（默认 /dev/ttyAMA1，波特率默认 115200）
python3 gps-kylin-tuner.py /dev/ttyAMA1

# 无真机时用内置样例数据演示
python3 gps-kylin-tuner.py --demo

# 无界面自检（校验样例语句解析结果与现场实测值一致）
python3 gps-kylin-tuner.py --selftest
```

界面可下拉选择串口端口（自动枚举 `ttyAMA*/ttyS*/ttyUSB*/ttyACM*/ttyTHS*`）与波特率（4800~230400）。

## 部署到目标机

```bash
sudo bash deploy.sh
```

脚本会：

1. 安装主程序到 `/usr/local/bin/gps-kylin-tuner`，桌面启动器到 `/usr/share/applications/`
2. 将当前桌面登录用户加入 `dialout` 组（串口权限，需注销重新登录后生效）

## 常见问题

- **打开串口失败**：提示权限不足时执行 `sudo usermod -aG dialout $USER` 后重新登录
- **状态栏显示"串口无数据"**：超过 5 秒未收到任何数据，检查接线、波特率与天线状态
- **天线状态**（BDTXT）：`ANT_OK` 天线正常 / `ANT_OPEN` 天线开路 / `ANT_SHORT` 天线短路
