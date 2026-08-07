#!/usr/bin/env python3
"""Reboot server and wait for it to come back, verify NVIDIA driver loaded."""
import os
import sys
import time
import socket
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


def run(c, cmd, timeout=60):
    i, o, e = c.exec_command(cmd, timeout=timeout)
    rc = o.channel.recv_exit_status()
    return rc, o.read().decode('utf-8', 'replace'), e.read().decode('utf-8', 'replace')


def wait_for_port(host, port, timeout=180):
    deadline = time.time() + timeout
    while time.time() < deadline:
        try:
            s = socket.create_connection((host, port), timeout=2)
            s.close()
            return True
        except (socket.timeout, ConnectionRefusedError, OSError):
            time.sleep(2)
    return False


def main():
    print('== pre-reboot nvidia-smi ==')
    c = ssh()
    rc, out, _ = run(c, 'nvidia-smi --query-gpu=driver_version,name --format=csv 2>&1 | head -3', timeout=10)
    print('  ', out.strip())

    print('== scheduling reboot ==')
    # use shutdown -r to be friendly to running services
    rc, out, _ = run(c, 'sudo shutdown -r +1 "autosu-deploy reboot for nvidia driver" 2>&1', timeout=10)
    print(f'  rc={rc} {out.strip()}')
    c.close()

    print('== waiting for server to go down then come back ==')
    # wait for port to drop
    print('  waiting for port 22 to close...')
    t0 = time.time()
    while time.time() - t0 < 30:
        try:
            s = socket.create_connection((HOST, 22, ), timeout=1)
            s.close()
        except (socket.timeout, ConnectionRefusedError, OSError):
            print(f'    port closed at t={time.time()-t0:.1f}s')
            break
        time.sleep(1)

    print('  waiting for port 22 to reopen...')
    if not wait_for_port(HOST, 22, timeout=180):
        print('  !! server did not come back within 180s')
        sys.exit(1)
    print(f'  port back up')

    # give sshd a moment to fully initialize
    time.sleep(5)

    print('== post-reboot verification ==')
    c = ssh()
    rc, out, err = run(c, 'uptime; uname -r; hostname', timeout=15)
    print(f'  rc={rc}  {out.strip()}')

    rc, out, err = run(c, 'nvidia-smi --query-gpu=driver_version,name,memory.total,memory.free --format=csv 2>&1', timeout=15)
    print(f'  nvidia-smi rc={rc}')
    print('  ' + out.strip())
    if err.strip():
        print('  stderr: ' + err.strip())

    c.close()


if __name__ == '__main__':
    main()