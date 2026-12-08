# NVIDIA RTX 4080 Max-Q GPU 排查报告

- **设备**: ubuntu-srv(192.168.20.83,SSH 经隧道 `127.0.0.1:18022`,用户 admin1)
- **系统**: Ubuntu 24.04 / 内核 6.8.0-151-generic
- **GPU**: NVIDIA AD104M [GeForce RTX 4080 Max-Q / Mobile] @ 0000:01:00.0(VBIOS 95.04.63.00.16)
- **日期**: 2026-12-02
- **历史**: 该 GPU 之前在此机器上正常工作过

---

## 一、故障现象

驱动加载正常,但 GPU 适配器初始化失败,`nvidia-smi` 提示 `No devices were found`。内核日志:

```
NVRM: GPU0 gpuHandleSanityCheckRegReadError: bad register read addr 0x110100, regvalue 0xbadf5620
NVRM: GPU0 kflcnWaitForHalt_TU102: Timeout waiting for Falcon to halt
NVRM: GPU0 gpuWaitForGfwBootComplete_TU102: GSP failed to halt with GFW_BOOT: (progress 0xff)
NVRM: GPU0 kgspWaitForGfwBootOk_TU102: failed to wait for GFW boot complete: 0x65
NVRM: GPU0 RmInitAdapter: Cannot initialize GSP firmware RM
NVRM: GPU 0000:01:00.0: RmInitAdapter failed! (0x62:0x65:2168)
```

> 注:日志中的 `_GM107`/`_TU102` 只是驱动 HAL 函数名,与实际芯片型号无关。

---

## 二、逐项排查结果

| # | 排查项 | 结果 | 结论 |
|---|--------|------|------|
| 1 | SecureBoot | `mokutil`:disabled | 排除 |
| 2 | 驱动与内核版本匹配(595.99.02 DKMS) | vermagic 匹配,模块已加载 | 排除安装问题 |
| 3 | GSP 固件文件 | `/lib/firmware/nvidia/595.99.02/gsp_ga10x.bin`、`gsp_tu10x.bin` 均存在且与 `modinfo` 一致 | 排除固件缺失 |
| 4 | PCIe 链路 | `LnkSta: Speed 8GT/s (downgraded), Width x16`,链路 up,无 AER 报错 | 链路正常 |
| 5 | PCI 配置空间(`lspci -xxx`) | Vendor/Device ID 正确,Status 无 SERR/DPE 标志,BusMaster 已启用 | PCIe 接口层健康 |
| 6 | VBIOS ROM(`echo 1 > rom` 后读取) | 完整读出 151040 字节,`55 AA` 签名有效 | VBIOS 完好 |
| 7 | 设备电源状态 | D0,runtime_status=active | 非省电状态问题 |
| 8 | FLR 功能级复位 + 设备 remove/rescan 重枚举 | 错误完全相同 | 状态卡死排除 |
| 9 | 模块重载 + `NVreg_DynamicPowerManagement=0x00` + GSP 日志 | GSP 日志一条未输出,引导序列未开始 | 排除运行时电源管理 |
| 10 | 物理断电冷启动(拔电放电后开机) | 错误完全相同 | 热状态残留排除 |
| 11 | 换 580.178.04 open 版(不同 GSP 固件) | 失败方式与 595 完全一致 | 排除 GSP 固件版本 bug |
| 12 | 换 550.163.01 **闭源**版 + `NVreg_EnableGpuFirmware=0`(彻底关闭 GSP,RM 回内核态) | 待最终重启验证(连接中断,见"五、当前状态") | 最后一个软件变量 |

---

## 三、已执行的修复操作(按时间顺序)

### 1. 持久化内核/驱动配置(保留中)

- `/etc/modprobe.d/nvidia-fix.conf`:
  ```
  options nvidia NVreg_EnableGpuFirmware=0 NVreg_DynamicPowerManagement=0x00
  ```
- GRUB(`/etc/default/grub`):`GRUB_CMDLINE_LINUX_DEFAULT="quiet splash pcie_aspm=off"`,已 `update-grub` + `update-initramfs -u`

### 2. 驱动版本迭代

| 版本 | 类型 | 安装方式 | 结果 |
|------|------|----------|------|
| 595.99.02 | open | apt(DKMS) | 失败(原始状态) |
| 580.178.04 | open | 官方 .run `--silent --dkms --kernel-module-type=open` | 失败,方式与 595 完全一致 |
| 550.163.01 | **闭源** | 官方 .run `--silent --dkms`(安装包已存 `/root/NVIDIA-Linux-x86_64-550.163.01.run`) | 已装好,待重启验证 |

### 3. 踩坑记录(重要)

- **Ubuntu 的 `nvidia-driver-550` 是过渡元包,直接依赖 `nvidia-driver-580`** —— 用 apt 装 550 会被顶到 580,拿不到真闭源 550,必须走官方 `.run`
- `.run --uninstall` 在无终端环境(`unknown terminal`)下可能半途而废,会残留 `/lib/modules/.../updates/dkms/` 模块和 DKMS 注册,需手工清理:
  ```bash
  rm -rf /var/lib/dkms/nvidia /lib/modules/$(uname -r)/updates/dkms && depmod
  ```
- apt 出现 `iU`(half-configured)状态的包时,先 `dpkg --audit` + `dpkg --remove --force-remove-reinstreq` 再重装

---

## 四、诊断结论

**所有软件因素已穷尽**。硬件接口层全部健康(PCIe 配置空间/链路/VBIOS 可读),但 GPU 内部微控制器(GSP Falcon)在任何驱动版本、任何复位方式下都不执行代码。

若 550 闭源 + `NVreg_EnableGpuFirmware=0`(不依赖 GSP 的内核态 RM 路径)最终也失败,则基本定性为 **GPU 硬件故障**(核心供电轨失效或芯片损伤)——表现为"半个活着":PCIe 接口有电,计算核心无电/损坏。

---

## 五、当前状态(排查中断点)

- 设备已完成 550.163.01 闭源驱动安装并重启,重启后 SSH 隧道暂时未恢复(连续 banner timeout)
- 待恢复连接后执行验证:
  ```bash
  nvidia-smi
  dmesg | grep -iE 'nvrm|gsp' | grep -viE 'sanity|badf' | tail -25
  modinfo nvidia | grep ^version        # 应为 550.163.01
  cat /proc/driver/nvidia/params | grep EnableGpuFirmware   # 应为 0
  ```

### 后续分支

- **若 `nvidia-smi` 正常** → 问题为 GSP 固件引导兼容性,建议保持 `NVreg_EnableGpuFirmware=0` 配置
- **若仍报 Falcon timeout / bad register read** → 硬件故障,建议:
  1. 检查该机 BIOS/EC 是否近期更新过(独显供电时序可能被改动)
  2. 断电后重新插拔 GPU 模组、检查供电排线
  3. 进 BIOS 确认 dGPU 是否被 BIOS 硬件信息页识别
  4. 联系厂商检修/换卡验证

### 环境备忘

- `.run` 安装包备份:`/root/NVIDIA-Linux-x86_64-580.178.04.run`、`/root/NVIDIA-Linux-x86_64-550.163.01.run`
- 550 官方下载:`https://cn.download.nvidia.com/XFree86/Linux-x86_64/550.163.01/NVIDIA-Linux-x86_64-550.163.01.run`
- 580 官方下载:`https://cn.download.nvidia.com/XFree86/Linux-x86_64/580.178.04/NVIDIA-Linux-x86_64-580.178.04.run`
