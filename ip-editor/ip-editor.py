#!/usr/bin/env python3
# -*- coding: utf-8 -*-
# 网络触发脚本 IP 修改工具：批量修改 /usr/local/bin/network_control/ 下 trigger_*.sh 中
# ROUTER_SSH="root@<IP>" 的 IP 值。文件为 root 所有，保存时通过 pkexec 弹出授权写入。
import glob
import os
import re
import subprocess
import sys

from PyQt5.QtCore import Qt
from PyQt5.QtWidgets import (QApplication, QFormLayout, QGroupBox, QHBoxLayout, QHeaderView,
                             QLabel, QLineEdit, QMessageBox, QPushButton, QTableWidget,
                             QTableWidgetItem, QVBoxLayout, QWidget)

DIR = '/usr/local/bin/network_control'
PATTERN = DIR + '/trig*.sh'
SSH_RE = re.compile(r'(ROUTER_SSH\s*=\s*"[^"@]*@)([\d.]+)(")')
CMD_RE = re.compile(r'ROUTER_CMD\s*=\s*"([^"]*)"')
IP_RE = re.compile(r'^(\d{1,3})(\.\d{1,3}){3}$')


def valid_ip(text):
    if not IP_RE.match(text):
        return False
    return all(int(n) <= 255 for n in text.split('.'))


def read_file(path):
    try:
        with open(path, encoding='utf-8') as f:
            return f.read()
    except OSError:
        return ''


def write_file(path, text):
    """root 下直接写；普通用户通过 pkexec 授权写入（先备份 .bak）。"""
    if os.geteuid() == 0:
        with open(path, 'w', encoding='utf-8') as f:
            f.write(text)
        return
    p = subprocess.run(['pkexec', 'bash', '-c', 'cp -p "$1" "$1.bak"; cat > "$1"', 'sh', path],
                       input=text.encode(), capture_output=True, timeout=120)
    if p.returncode != 0:
        raise OSError(p.stderr.decode('utf-8', 'replace').strip() or '授权被取消或写入失败')


class Editor(QWidget):
    def __init__(self):
        super().__init__()
        self.setWindowTitle('触发脚本 IP 修改（network_control）')

        files = QGroupBox('触发脚本（勾选需要修改的文件）')
        fv = QVBoxLayout(files)
        self.table = QTableWidget(0, 3)
        self.table.setHorizontalHeaderLabels(['文件', '动作', '当前 IP'])
        self.table.horizontalHeader().setSectionResizeMode(0, QHeaderView.Stretch)
        self.table.horizontalHeader().setSectionResizeMode(1, QHeaderView.ResizeToContents)
        self.table.horizontalHeader().setSectionResizeMode(2, QHeaderView.ResizeToContents)
        self.table.verticalHeader().setVisible(False)
        self.table.setEditTriggers(QTableWidget.NoEditTriggers)
        fv.addWidget(self.table)

        params = QGroupBox('修改')
        pf = QFormLayout(params)
        self.e_ip = QLineEdit()
        self.e_ip.setPlaceholderText('例如 192.168.1.1')
        pf.addRow('新 IP：', self.e_ip)
        self.l_hint = QLabel('保存时会弹出系统授权窗口（pkexec），输入密码确认后写入；原文件自动备份为 .bak')
        self.l_hint.setWordWrap(True)
        pf.addRow(self.l_hint)

        btns = QHBoxLayout()
        b_refresh = QPushButton('刷新')
        b_refresh.clicked.connect(self.refresh)
        b_apply = QPushButton('应用修改')
        b_apply.clicked.connect(self.apply)
        for b in (b_refresh, b_apply):
            btns.addWidget(b)

        root = QVBoxLayout(self)
        root.addWidget(files)
        root.addWidget(params)
        root.addLayout(btns)
        self.refresh()

    def scan(self):
        rows = []
        for path in sorted(glob.glob(PATTERN)):
            text = read_file(path)
            m = SSH_RE.search(text)
            c = CMD_RE.search(text)
            rows.append((path, c.group(1) if c else '-', m.group(2) if m else None, text))
        return rows

    def refresh(self):
        self.rows = self.scan()
        self.table.setRowCount(len(self.rows))
        for i, (path, cmd, ip, _text) in enumerate(self.rows):
            item = QTableWidgetItem(os.path.basename(path))
            item.setFlags(Qt.ItemIsEnabled | Qt.ItemIsUserCheckable)
            item.setCheckState(Qt.Checked if ip else Qt.Unchecked)
            item.setData(Qt.UserRole, path)
            self.table.setItem(i, 0, item)
            self.table.setItem(i, 1, QTableWidgetItem(cmd))
            self.table.setItem(i, 2, QTableWidgetItem(ip or '-'))

    def apply(self):
        ip = self.e_ip.text().strip()
        if not valid_ip(ip):
            QMessageBox.warning(self, 'IP 格式错误', '请输入合法的 IPv4 地址，例如 192.168.1.1')
            return
        targets = []
        for i in range(self.table.rowCount()):
            if self.table.item(i, 0).checkState() == Qt.Checked:
                targets.append(self.table.item(i, 0).data(Qt.UserRole))
        if not targets:
            QMessageBox.warning(self, '未选择文件', '请先勾选要修改的文件')
            return
        old_new = []
        try:
            for path in targets:
                text = read_file(path)
                old = SSH_RE.search(text)
                if not old:
                    QMessageBox.warning(self, '跳过', os.path.basename(path) + ' 中未找到 ROUTER_SSH，已跳过')
                    continue
                write_file(path, SSH_RE.sub(r'\g<1>' + ip + r'\g<3>', text, count=1))
                old_new.append((os.path.basename(path), old.group(2), ip))
        except OSError as e:
            QMessageBox.critical(self, '保存失败', f'写入出错：{e}')
            return
        detail = '\n'.join(f'{n}：{o} → {ip}' for n, o, _ in old_new)
        QMessageBox.information(self, '已保存', f'共修改 {len(old_new)} 个文件：\n{detail}' if old_new else '没有可修改的文件')
        self.refresh()


if __name__ == '__main__':
    app = QApplication(sys.argv)
    w = Editor()
    w.resize(560, 420)
    w.show()
    sys.exit(app.exec_())
