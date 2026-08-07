#!/usr/bin/env python3
"""Install system deps: ffmpeg, python3-pip, python3-venv, nvidia-driver."""
import os
import sys
import time
import paramiko

HOST = '192.168.1.42'
USER = 'sj88'
KEYFILE = os.path.expanduser('~/.ssh/id_ed25519_autosu')


def ssh():
    k = paramiko.Ed25519Key.from_private_key_file(KEYFILE)
    c = paramiko.SSHClient()
    c.set_missing_host_key_policy(paramiko.AutoAddPolicy())
    c.connect(HOST, username=USER, pkey=k, timeout=30, look_for_keys=False, allow_agent=False)
    return c


def run(c, cmd, timeout=300):
    i, o, e = c.exec_command(cmd, timeout=timeout)
    rc = o.channel.recv_exit_status()
    return rc, o.read().decode('utf-8', 'replace'), e.read().decode('utf-8', 'replace')


def main():
    c = ssh()

    print('== apt-get update ==')
    rc, out, err = run(c, 'sudo apt-get update -y 2>&1 | tail -20', timeout=180)
    print(f'  rc={rc}  tail={out.strip()[-500:]}')

    print('== search nvidia drivers ==')
    rc, out, err = run(c, 'apt-cache search nvidia-driver 2>&1 | head -30; echo ---; apt-cache search nvidia-driver-560 2>&1; echo ---; apt-cache search nvidia-driver-570 2>&1; echo ---; apt-cache search nvidia-driver-580 2>&1', timeout=60)
    print(out)

    print('== install ffmpeg, python3-pip, python3-venv ==')
    rc, out, err = run(c, 'sudo DEBIAN_FRONTEND=noninteractive apt-get install -y ffmpeg python3-pip python3-venv python3-dev build-essential libssl-dev libffi-dev unzip 2>&1 | tail -10', timeout=300)
    print(f'  rc={rc}  {out.strip()[-800:]}')

    print('== verify tools ==')
    rc, out, _ = run(c, 'ffmpeg -version 2>&1 | head -1; ffprobe -version 2>&1 | head -1; python3 -m pip --version; python3 -m venv --help 2>&1 | head -1', timeout=10)
    print(out)

    c.close()


if __name__ == '__main__':
    main()