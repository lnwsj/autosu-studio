#!/usr/bin/env python3
"""Install NVIDIA driver 580 (560 is transitional in Ubuntu 26.04)."""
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


def run(c, cmd, timeout=900):
    i, o, e = c.exec_command(cmd, timeout=timeout)
    rc = o.channel.recv_exit_status()
    return rc, o.read().decode('utf-8', 'replace'), e.read().decode('utf-8', 'replace')


def main():
    c = ssh()

    print('== install nvidia-driver-580 ==')
    rc, out, err = run(c,
        'sudo DEBIAN_FRONTEND=noninteractive apt-get install -y nvidia-driver-580 2>&1 | tail -15',
        timeout=900)
    print(f'  rc={rc}')
    print(out[-2000:])
    print('---stderr---')
    print(err[-1000:])

    print('== check installed packages ==')
    rc, out, _ = run(c, 'dpkg -l | grep -E "nvidia-driver|nvidia-kernel|nvidia-utils" | head', timeout=30)
    print(out)

    print('== current nvidia-smi (before reboot) ==')
    rc, out, err = run(c, 'nvidia-smi 2>&1 | head -10', timeout=10)
    print(out)
    print(err)

    c.close()


if __name__ == '__main__':
    main()