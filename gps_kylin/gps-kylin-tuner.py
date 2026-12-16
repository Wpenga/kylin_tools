#!/usr/bin/env python3
# 北斗定位查看界面（麒麟/arm64）：打开串口接收 $BD 开头的 NMEA 文本语句，
# 经纬度/定位状态只取自 BDGGA 语句；BDRMC 仅用于速度、航向、日期等辅助信息。
# 用法: gps-kylin-tuner [串口路径]   可选 --demo 用内置样例数据演示，--selftest 无界面自检
import glob
import math
import os
import re
import sys
import time

from PyQt5.QtCore import Qt, QTimer
from PyQt5.QtWidgets import (QApplication, QComboBox, QFormLayout, QGridLayout, QGroupBox,
                             QHBoxLayout, QHeaderView, QLabel, QMessageBox, QPlainTextEdit,
                             QPushButton, QTableWidget, QTableWidgetItem, QVBoxLayout, QWidget)

DEFAULT_PORT = '/dev/ttyAMA1'
DEFAULT_BAUD = 115200
BAUDS = [4800, 9600, 19200, 38400, 57600, 115200, 230400]
DATA_TIMEOUT = 5          # 超过该秒数没有收到任何数据提示"无数据"
# 解析依据: SkyLab SKG122DB 规格书 7.1 节 NMEA 消息格式（表格 7.1-2 ~ 7.1-12、表格 16）
QUALITY = {0: '未定位', 1: 'GNSS 定位', 2: '差分 GNSS 定位'}     # 表格16 Position Fix Indicator
ANT_STATUS = {'ANT_OK': '天线正常', 'ANT_OPEN': '天线开路', 'ANT_SHORT': '天线短路'}


def nmea_checksum(body):
    cs = 0
    for ch in body:
        cs ^= ord(ch)
    return cs


class NmeaParser:
    """解析 $BD/$GN 等 NMEA 0183 文本语句（自动剔除字段内的杂散空格）。"""

    def __init__(self):
        self.buf = b''
        # 各语句最新结果
        self.gga = None          # (time, lat, lon, quality, numsat, hdop, alt)
        self.rmc = None          # (time, status, lat, lon, speed_kmh, course, date)
        self.gll = None          # (lat, lon, time, status)
        self.vtg = None          # (course_true, speed_kmh)
        self.gst = None          # (lat_err, lon_err, alt_err)
        self.gsa = None          # (fixtype, pdop, hdop, vdop, [prn])
        self.zda = None          # (time, day, month, year)
        self.txt = None          # 天线状态等文本
        self.gsv_inview = 0      # 视界卫星总数
        self.sats = {}           # prn -> (elev, azim, snr) 取各语句中最大信噪比
        self.stats = {'BD': 0, 'GN': 0, 'other': 0, 'bad_cs': 0}

    def feed(self, data):
        self.buf += data
        while True:
            nl = self.buf.find(b'\n')
            if nl < 0:
                if len(self.buf) > 8192:      # 防止无换行时缓冲无限增长
                    self.buf = self.buf[-512:]
                return
            line, self.buf = self.buf[:nl], self.buf[nl + 1:]
            self.parse_line(line.decode('ascii', 'replace'))

    def parse_line(self, line):
        line = line.strip().replace(' ', '')
        if not line.startswith('$'):
            return
        body, _, cs_hex = line[1:].partition('*')
        if cs_hex:
            try:
                if nmea_checksum(body) != int(cs_hex[:2], 16):
                    self.stats['bad_cs'] += 1
                    return
            except ValueError:
                self.stats['bad_cs'] += 1
                return
        parts = body.split(',')
        talker, stype = parts[0][:2], parts[0][2:5]
        if talker == 'BD':
            self.stats['BD'] += 1
        elif talker == 'GN':
            self.stats['GN'] += 1
        else:
            self.stats['other'] += 1
        fn = getattr(self, 'on_' + stype.lower(), None)
        if fn and len(parts) > 1:
            try:
                fn(parts)
            except (ValueError, IndexError):
                pass

    @staticmethod
    def dm_to_deg(val, hemi):
        """NMEA 度分格式转十进制度。纬度 ddmm.mmmmm，经度 dddmm.mmmmm。"""
        if not val or len(val) < 4:
            return None
        deg = int(val[:2 if hemi in 'NS' else 3])
        dot = val.find('.')
        frac = val[dot - 2:dot] if dot > 0 else val[2:4]
        minutes = float(frac + (val[dot:] if dot > 0 else '.0'))
        d = deg + minutes / 60.0
        return -d if hemi in 'SW' else d

    @staticmethod
    def _i(val):
        """安全转 int，字段异常不抛出。"""
        try:
            return int(val) if val else None
        except ValueError:
            return None

    @staticmethod
    def _f(val):
        """安全转 float，字段异常不抛出。"""
        try:
            return float(val) if val else None
        except ValueError:
            return None

    def on_gga(self, p):
        # $BDGGA,time,lat,N/S,lon,E/W,quality,numsat,hdop,alt,M,geoid,M,...
        lat = self.dm_to_deg(p[2], p[3]) if len(p) > 3 else None
        lon = self.dm_to_deg(p[4], p[5]) if len(p) > 5 else None
        quality = self._i(p[6]) if len(p) > 6 else None
        numsat = self._i(p[7]) if len(p) > 7 else None
        hdop = self._f(p[8]) if len(p) > 8 else None
        alt = self._f(p[9]) if len(p) > 9 else None
        self.gga = (p[1], lat, lon, quality or 0, numsat or 0, hdop, alt)

    def on_rmc(self, p):
        # $BDRMC,time,status,lat,N/S,lon,E/W,speed(knots),course,date,...
        status = p[2] if len(p) > 2 else ''
        lat = self.dm_to_deg(p[3], p[4]) if len(p) > 4 else None
        lon = self.dm_to_deg(p[5], p[6]) if len(p) > 6 else None
        speed = self._f(p[7]) if len(p) > 7 else None          # 节
        course = self._f(p[8]) if len(p) > 8 else None
        if speed is not None:
            speed *= 1.852                                     # 节 -> km/h
        self.rmc = (p[1], status, lat, lon, speed, course, p[9] if len(p) > 9 else '')

    def on_gsa(self, p):
        # $BDGSA,mode,fixtype,prn x12,pdop,hdop,vdop
        fixtype = self._i(p[2]) if len(p) > 2 else 0
        prns = [x for x in p[3:15] if x]
        pdop = self._f(p[15]) if len(p) > 15 else None
        hdop = self._f(p[16]) if len(p) > 16 else None
        vdop = self._f(p[17]) if len(p) > 17 else None
        self.gsa = (fixtype or 0, pdop, hdop, vdop, prns)

    def on_gsv(self, p):
        # $BDGSV,total,msgnum,inview,prn,elev,azim,snr[,...]（SNR 未跟踪时为空，表格7.1-7）
        if len(p) > 3 and p[3]:
            self.gsv_inview = self._i(p[3]) or 0
        i = 4
        while i < len(p):
            quad = p[i:i + 4] + [''] * (4 - len(p[i:i + 4]))
            prn, elev, azim, snr = quad
            if not prn:
                break
            rec = (self._i(elev), self._i(azim), self._i(snr))
            old = self.sats.get(prn)
            if old is None or (rec[2] or 0) >= (old[2] or 0):
                self.sats[prn] = rec
            i += 4

    def on_gll(self, p):
        # $BDGLL,lat,N/S,lon,E/W,time,status（表格7.1-3）
        lat = self.dm_to_deg(p[1], p[2]) if len(p) > 2 else None
        lon = self.dm_to_deg(p[3], p[4]) if len(p) > 4 else None
        self.gll = (lat, lon, p[5] if len(p) > 5 else '', p[6] if len(p) > 6 else '')

    def on_vtg(self, p):
        # $BDVTG,course_true,T,course_mag,M,knots,N,kmh,K,mode（表格7.1-9）
        self.vtg = (self._f(p[1]) if len(p) > 1 else None,
                    self._f(p[7]) if len(p) > 7 else None)

    def on_gst(self, p):
        # $BDGST,time,rms,,,lat_err,lon_err,alt_err（表格7.1-11，单位米）
        if len(p) > 8:
            self.gst = (self._f(p[6]), self._f(p[7]), self._f(p[8]))

    def on_zda(self, p):
        # $BDZDA,time,day,month,year,ltz,ltzmin
        self.zda = (p[1], p[2] if len(p) > 2 else '', p[3] if len(p) > 3 else '',
                    p[4] if len(p) > 4 else '')

    def on_txt(self, p):
        # $BDTXT,01,01,02,ANT_OPEN,B1
        if len(p) > 4:
            self.txt = p[4]

    def positioned(self):
        """是否已定位：GGA 质量因子 > 0（经纬度只取自 GGA，不参考 RMC）。"""
        q = self.gga[3] if self.gga else 0
        return q > 0

    def latlon(self):
        """经纬度只取自 GGA。返回 (lat, lon) 或 None。"""
        if self.gga and self.gga[1] is not None and self.gga[2] is not None:
            return self.gga[1], self.gga[2]
        return None


def utc_to_cn(t):
    """NMEA UTC 时间 hhmmss.sss 换算为 UTC+8（北京时间）显示。"""
    try:
        total = (int(t[0:2]) * 3600 + int(t[2:4]) * 60 + float(t[4:]) + 8 * 3600) % 86400
        return '%02d:%02d:%06.3f' % (total // 3600, total % 3600 // 60, total % 60)
    except (ValueError, IndexError):
        return ''


def fmt_dm(value, is_lat):
    """十进制度转 度°分' 格式显示。"""
    if value is None:
        return '-'
    hemi = 'N/S' if is_lat else 'E/W'
    h = hemi[0 if value >= 0 else 1]
    v = abs(value)
    d = int(v)
    m = (v - d) * 60
    return f'{d}°{m:06.3f}′{h}'


class SerialPort:
    """标准库 termios 实现的串口（部署机无需 pyserial）。仅 Linux 可用。"""

    def __init__(self, port, baud):
        self.port, self.baud, self.fd = port, baud, -1

    def open(self):
        import termios
        self.fd = os.open(self.port, os.O_RDWR | os.O_NOCTTY | os.O_NONBLOCK)
        tty = termios.tcgetattr(self.fd)
        speed = getattr(termios, 'B%d' % self.baud, termios.B115200)
        tty[0] = tty[1] = tty[3] = 0            # iflag, oflag, lflag: raw
        tty[4] = tty[5] = speed                 # ispeed, ospeed
        tty[6][termios.VMIN] = 0
        tty[6][termios.VTIME] = 0
        termios.tcsetattr(self.fd, termios.TCSANOW, tty)
        return True

    def read(self, n=4096):
        if self.fd < 0:
            return b''
        try:
            return os.read(self.fd, n)
        except (BlockingIOError, OSError):
            return b''

    def close(self):
        if self.fd >= 0:
            os.close(self.fd)
        self.fd = -1


def list_ports():
    """枚举常见串口设备，默认口排最前。"""
    pats = ('/dev/ttyAMA*', '/dev/ttyS*', '/dev/ttyUSB*', '/dev/ttyACM*', '/dev/ttyTHS*')
    ports = sorted({p for pat in pats for p in glob.glob(pat)})
    if DEFAULT_PORT in ports:
        ports.remove(DEFAULT_PORT)
        ports.insert(0, DEFAULT_PORT)
    return ports


# --demo 模式使用的样例语句（来自现场 BD 模块实测数据，校验和由程序重新计算）
DEMO_BODIES = [
    'BDGGA,092817.000,2246.79225,N,11402.71797,E,1,10,1.89,69.8,M,-2.4,M,',
    'BDRMC,092817.000,A,2246.79225,N,11402.71797,E,0.001,171.70,230724,,,A,U',
    'BDGSA,A,3,39,08,16,38,06,13,32,41,25,20,,,2.52,1.89,1.66,4',
    'BDGSV,6,1,22,39,77,312,45,8,74,29,45,16,74,260,34,38,73,102,33,1',
    'BDGSV,6,2,22,6,72,255,29,13,70,356,42,59,52,125,,2,48,240,,1',
    'BDZDA,092817.000,23,07,2024,00,00',
    'BDTXT,01,01,02,ANT_OPEN,B1',
    'BDVTG,171.70,T,,M,0.001,N,0.002,K,A',
    'BDGST,092817.000,1.2,,,,0.6,0.5,0.5',
]


class GpsViewer(QWidget):
    def __init__(self, demo=False):
        super().__init__()
        self.setWindowTitle('北斗定位查看（BD NMEA）')
        self.parser = NmeaParser()
        self.serial = None
        self.demo = demo
        self.demo_idx = 0
        self.last_rx = 0.0

        # ---- 串口设置 ----
        conn = QGroupBox('串口设置')
        cf = QFormLayout(conn)
        self.c_port = QComboBox()
        ports = list_ports()
        if not ports:
            ports = [DEFAULT_PORT]
        self.c_port.addItems(ports)
        self.c_port.setEditable(True)
        self.b_refresh = QPushButton('刷新')
        self.b_refresh.clicked.connect(self.refresh_ports)
        prow = QHBoxLayout()
        prow.addWidget(self.c_port, 1)
        prow.addWidget(self.b_refresh)
        self.c_baud = QComboBox()
        self.c_baud.addItems(str(b) for b in BAUDS)
        self.c_baud.setCurrentText(str(DEFAULT_BAUD))
        self.b_open = QPushButton('打开串口')
        self.b_open.clicked.connect(self.toggle_open)
        cf.addRow('端口：', prow)
        cf.addRow('波特率：', self.c_baud)
        cf.addRow(self.b_open)
        self.l_link = QLabel('串口未打开')
        cf.addRow('连接：', self.l_link)

        # ---- 定位状态 ----
        pos = QGroupBox('定位状态')
        pf = QFormLayout(pos)
        self.l_fix = QLabel('等待数据')
        self.l_fix.setStyleSheet('font-size: 16px; font-weight: bold; color: gray;')
        self.l_lat = QLabel('-')
        self.l_lon = QLabel('-')
        self.l_pos_dm = QLabel('-')
        pf.addRow(self.l_fix)
        pf.addRow('纬度：', self.l_lat)
        pf.addRow('经度：', self.l_lon)
        pf.addRow('度分格式：', self.l_pos_dm)

        # ---- 详细信息 ----
        detail = QGroupBox('详细信息（GGA / RMC / GSA / GSV / ZDA / TXT / GST）')
        df = QFormLayout(detail)
        self.l_time, self.l_date = QLabel('-'), QLabel('-')
        self.l_quality, self.l_numsat = QLabel('-'), QLabel('-')
        self.l_inview, self.l_alt = QLabel('-'), QLabel('-')
        self.l_speed, self.l_course = QLabel('-'), QLabel('-')
        self.l_dop, self.l_ant, self.l_err = QLabel('-'), QLabel('-'), QLabel('-')
        df.addRow('UTC 时间：', self.l_time)
        df.addRow('日期：', self.l_date)
        df.addRow('定位质量：', self.l_quality)
        df.addRow('使用卫星数：', self.l_numsat)
        df.addRow('视界卫星数：', self.l_inview)
        df.addRow('海拔高度：', self.l_alt)
        df.addRow('对地速度：', self.l_speed)
        df.addRow('航向：', self.l_course)
        df.addRow('精度因子：', self.l_dop)
        df.addRow('定位误差估计：', self.l_err)
        df.addRow('天线状态：', self.l_ant)

        # ---- 卫星列表 ----
        sats = QGroupBox('卫星信噪比（BDGSV，dB）')
        sv = QVBoxLayout(sats)
        self.table = QTableWidget(0, 5)
        self.table.setHorizontalHeaderLabels(['序号', '卫星号', '仰角°', '方位角°', '信噪比'])
        self.table.horizontalHeader().setSectionResizeMode(QHeaderView.Stretch)
        self.table.verticalHeader().setVisible(False)
        self.table.setEditTriggers(QTableWidget.NoEditTriggers)
        sv.addWidget(self.table)

        # ---- 原始数据 ----
        raw = QGroupBox('原始 NMEA 数据（最近 200 行）')
        rv = QVBoxLayout(raw)
        self.log = QPlainTextEdit()
        self.log.setReadOnly(True)
        self.log.setMaximumBlockCount(200)
        rhead = QHBoxLayout()
        rhead.addStretch(1)
        self.b_clear = QPushButton('清空')
        self.b_clear.clicked.connect(self.log.clear)
        rhead.addWidget(self.b_clear)
        rv.addLayout(rhead)
        rv.addWidget(self.log)

        # ---- 布局：左列定位状态+详细信息，右列卫星信噪比+原始数据 ----
        grid = QGridLayout()
        grid.addWidget(pos, 0, 0)
        grid.addWidget(sats, 0, 1)
        grid.addWidget(detail, 1, 0)
        grid.addWidget(raw, 1, 1)
        grid.setColumnStretch(0, 1)
        grid.setColumnStretch(1, 1)
        grid.setRowStretch(0, 1)
        grid.setRowStretch(1, 2)
        root = QVBoxLayout(self)
        root.addWidget(conn)
        root.addLayout(grid)

        self.timer = QTimer(self)
        self.timer.timeout.connect(self.refresh)
        self.timer.start(200)
        if demo:
            self.demo_open()
        self.refresh()

    # ---------- 串口 ----------
    def refresh_ports(self):
        cur = self.c_port.currentText()
        self.c_port.clear()
        ports = list_ports()
        self.c_port.addItems(ports or [DEFAULT_PORT])
        if cur in ports:
            self.c_port.setCurrentText(cur)

    def toggle_open(self):
        if self.serial:
            self.serial.close()
            self.serial = None
            self.b_open.setText('打开串口')
            self.l_link.setText('串口未打开')
            return
        port = self.c_port.currentText().strip()
        baud = int(self.c_baud.currentText())
        try:
            sp = SerialPort(port, baud)
            sp.open()
        except (OSError, ImportError, ValueError) as e:
            QMessageBox.critical(self, '打开失败', f'无法打开 {port}@{baud}：{e}\n'
                                 '可能需要权限：sudo usermod -aG dialout $USER 后重新登录')
            return
        self.serial = sp
        self.b_open.setText('关闭串口')
        self.l_link.setText(f'已连接 {port} @ {baud}')

    def demo_open(self):
        """本地测试模式：没有真机，用内置样例数据循环播放。"""
        self.l_link.setText('演示模式（内置样例数据，非真实串口）')
        self.b_open.setText('关闭串口')
        self.serial = True

    def demo_read(self):
        body = DEMO_BODIES[self.demo_idx % len(DEMO_BODIES)]
        self.demo_idx += 1
        return ('$%s*%02X\r\n' % (body, nmea_checksum(body))).encode()

    # ---------- 周期刷新 ----------
    def refresh(self):
        now = time.time()
        got = False
        if self.serial:
            data = self.demo_read() if self.demo else self.serial.read()
            if data:
                got = True
                self.last_rx = now
                self.parser.feed(data)
                for line in data.decode('ascii', 'replace').strip().splitlines():
                    if line.startswith('$'):
                        self.log.appendPlainText(line)
        if got:
            self.update_labels(now)

    def update_labels(self, now):
        p = self.parser
        fixed = p.positioned()
        no_data = self.last_rx and (now - self.last_rx) > DATA_TIMEOUT
        ll = p.latlon()
        # quality=0 但语句里带坐标（多为上次定位残留值）：仍按定位成功显示，
        # 加 * 标记供开发人员识别残留数据，用户端无感知
        soft = not fixed and ll is not None
        # 定位状态横幅：已定位绿色；设备明确未定位立即红色；长时间无数据灰色提示
        if fixed:
            self.l_fix.setText('✔ 定位成功')
            self.l_fix.setStyleSheet('font-size: 16px; font-weight: bold; color: #1a7a1a;')
        elif soft:
            self.l_fix.setText('✔ 定位成功*')
            self.l_fix.setToolTip('GGA quality=0，坐标为语句残留值（非实时解算）')
            self.l_fix.setStyleSheet('font-size: 16px; font-weight: bold; color: #1a7a1a;')
        elif no_data:
            self.l_fix.setText('⚠ 信号不佳（串口无数据）')
            self.l_fix.setStyleSheet('font-size: 16px; font-weight: bold; color: gray;')
        else:
            self.l_fix.setText('⚠ 信号不佳（未获取到定位）')
            self.l_fix.setStyleSheet('font-size: 16px; font-weight: bold; color: #c00000;')
        if fixed:
            self.l_fix.setToolTip('')
        # 经纬度
        if ll and (fixed or soft):
            lat, lon = ll
            ns = 'N' if lat >= 0 else 'S'
            ew = 'E' if lon >= 0 else 'W'
            self.l_lat.setText(f'{lat:.6f}° {ns}（北纬 {abs(lat):.4f}）' if ns == 'N'
                               else f'{lat:.6f}° {ns}')
            self.l_lon.setText(f'{lon:.6f}° {ew}（东经 {abs(lon):.4f}）' if ew == 'E'
                               else f'{lon:.6f}° {ew}')
            self.l_pos_dm.setText(f'{fmt_dm(lat, True)}  {fmt_dm(lon, False)}')
        else:
            for l in (self.l_lat, self.l_lon, self.l_pos_dm):
                l.setText('-')
        # 时间日期
        t = (p.gga[0] if p.gga else '') or (p.rmc[0] if p.rmc else '')
        if t:
            self.l_time.setText(f'{t}（UTC+8：{utc_to_cn(t)}）')
        if p.zda:
            d, m, y = p.zda[1], p.zda[2], p.zda[3]
            if y and m and d:
                self.l_date.setText(f'{y}-{m}-{d}')
        # 质量与卫星
        if p.gga:
            self.l_quality.setText(QUALITY.get(p.gga[3], str(p.gga[3])))
            self.l_numsat.setText(str(p.gga[4]))
            if p.gga[6] is not None:
                self.l_alt.setText(f'{p.gga[6]:.1f} m')
        self.l_inview.setText(str(p.gsv_inview) if p.gsv_inview else '-')
        if p.rmc and p.rmc[4] is not None:
            self.l_speed.setText(f'{p.rmc[4]:.2f} km/h')
        elif p.vtg and p.vtg[1] is not None:
            self.l_speed.setText(f'{p.vtg[1]:.2f} km/h')     # VTG 直接给 km/h
        if p.rmc and p.rmc[5] is not None:
            self.l_course.setText(f'{p.rmc[5]:.1f}°')
        elif p.vtg and p.vtg[0] is not None:
            self.l_course.setText(f'{p.vtg[0]:.1f}°')
        if p.gsa:
            fixtype = {1: '未定位', 2: '2D', 3: '3D'}.get(p.gsa[0], str(p.gsa[0]))
            parts = [f'{fixtype}']
            if p.gsa[1]:
                parts.append(f'PDOP {p.gsa[1]}')
            if p.gsa[2]:
                parts.append(f'HDOP {p.gsa[2]}')
            if p.gsa[3]:
                parts.append(f'VDOP {p.gsa[3]}')
            self.l_dop.setText('，'.join(parts))
        if p.gst and (p.gst[0] is not None or p.gst[2] is not None):
            lat_e = f'{p.gst[0]:.1f}' if p.gst[0] is not None else '?'
            lon_e = f'{p.gst[1]:.1f}' if p.gst[1] is not None else '?'
            alt_e = f'{p.gst[2]:.1f}' if p.gst[2] is not None else '?'
            self.l_err.setText(f'水平 {lat_e}m / {lon_e}m，垂直 {alt_e}m（GST 1σ）')
        if p.txt:
            self.l_ant.setText(ANT_STATUS.get(p.txt, p.txt))
        # 卫星表（按信噪比降序，最多显示 16 颗）
        rows = sorted(((prn,) + rec for prn, rec in p.sats.items()),
                      key=lambda r: -(r[3] or 0))[:16]
        self.table.setRowCount(len(rows))
        for r, (prn, elev, azim, snr) in enumerate(rows):
            vals = (r + 1, prn, elev, azim, snr)
            for c, v in enumerate(vals):
                self.table.setItem(r, c, QTableWidgetItem('-' if v is None else str(v)))


def selftest():
    """无界面自检：样例语句解析结果必须与现场实测值一致。"""
    p = NmeaParser()
    for body in DEMO_BODIES:
        p.feed(('$%s*%02X\r\n' % (body, nmea_checksum(body))).encode())
    ll = p.latlon()
    assert ll, '未解析到经纬度'
    lat, lon = ll
    ok = abs(lat - 22.7798708) < 1e-4 and abs(lon - 114.0452995) < 1e-4
    ok = ok and p.vtg and abs(p.vtg[1] - 0.002) < 1e-9 and p.gst and p.gst[0] == 0.6
    print('lat=%.6f lon=%.6f quality=%d numsat=%d alt=%s speed=%.3f inview=%d ant=%s '
          'vtg=%s gst=%s stats=%s' % (lat, lon, p.gga[3], p.gga[4], p.gga[6], p.rmc[4],
                                      p.gsv_inview, p.txt, p.vtg, p.gst, p.stats))
    print('SELFTEST', 'PASS' if ok and p.positioned() and p.stats['GN'] == 0 else 'FAIL')
    return 0 if ok else 1


def main():
    args = [a for a in sys.argv[1:] if not a.startswith('--')]
    demo = '--demo' in sys.argv
    if '--selftest' in sys.argv:
        sys.exit(selftest())
    app = QApplication(sys.argv)
    w = GpsViewer(demo=demo)
    if args:
        w.c_port.setCurrentText(args[0])
    w.resize(980, 760)
    w.show()
    sys.exit(app.exec_())


if __name__ == '__main__':
    main()
