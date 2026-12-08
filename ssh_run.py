#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
SSH 远程执行脚本（密码登录）
用法:
  python ssh_run.py "命令"                 # 在远程执行单条命令
  python ssh_run.py -f script.sh          # 上传本地脚本到远程执行
  python ssh_run.py                        # 交互式 shell
"""
import sys
import time

import paramiko

HOST = "192.168.20.33"
PORT = 22
USER = "test"
PASSWORD = "Qwe12345"


def get_client() -> paramiko.SSHClient:
    client = paramiko.SSHClient()
    client.set_missing_host_key_policy(paramiko.AutoAddPolicy())
    client.connect(
        HOST,
        port=PORT,
        username=USER,
        password=PASSWORD,
        timeout=15,
        look_for_keys=False,
        allow_agent=False,
    )
    return client


def run_cmd(client: paramiko.SSHClient, cmd: str, timeout: int = 120) -> int:
    stdin, stdout, stderr = client.exec_command(cmd, timeout=timeout, get_pty=True)
    chan = stdout.channel
    while True:
        while chan.recv_ready():
            sys.stdout.write(chan.recv(4096).decode("utf-8", "replace"))
            sys.stdout.flush()
        if chan.exit_status_ready() and not chan.recv_ready():
            break
        time.sleep(0.05)
    while chan.recv_ready():
        sys.stdout.write(chan.recv(4096).decode("utf-8", "replace"))
    rc = chan.recv_exit_status()
    sys.stdout.flush()
    return rc


def main() -> int:
    client = get_client()
    try:
        if len(sys.argv) == 1:
            # 交互式 shell
            chan = client.invoke_shell()
            sys.stdin.readline  # noqa
            import threading

            def reader() -> None:
                while True:
                    if chan.recv_ready():
                        sys.stdout.write(chan.recv(4096).decode("utf-8", "replace"))
                        sys.stdout.flush()
                    elif chan.closed:
                        break
                    else:
                        time.sleep(0.05)

            t = threading.Thread(target=reader, daemon=True)
            t.start()
            try:
                while True:
                    line = sys.stdin.readline()
                    if not line:
                        break
                    chan.send(line)
            except KeyboardInterrupt:
                pass
            chan.close()
            return 0
        elif sys.argv[1] == "-f":
            # 上传本地脚本到 /tmp 执行
            local = sys.argv[2]
            timeout = int(sys.argv[3]) if len(sys.argv) > 3 else 600
            sftp = client.open_sftp()
            remote_path = "/tmp/_ssh_run_%d.sh" % int(time.time())
            sftp.put(local, remote_path)
            sftp.close()
            return run_cmd(client, "bash %s; rc=$?; rm -f %s; exit $rc" % (remote_path, remote_path), timeout)
        else:
            cmd = sys.argv[1]
            timeout = int(sys.argv[2]) if len(sys.argv) > 2 else 120
            return run_cmd(client, cmd, timeout)
    finally:
        client.close()


if __name__ == "__main__":
    sys.exit(main())
