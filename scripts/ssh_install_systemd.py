#!/usr/bin/env python3
"""Install systemd services and start both instances."""
import os
import sys
import time
import paramiko

# Force UTF-8 stdout on Windows cp1252 consoles
if sys.stdout.encoding and sys.stdout.encoding.lower().startswith('cp'):
    sys.stdout.reconfigure(encoding='utf-8', errors='replace')

HOST = '192.168.1.42'
USER = 'sj88'
KEYFILE = os.path.expanduser('~/.ssh/id_ed25519_autosu')


def ssh():
    k = paramiko.Ed25519Key.from_private_key_file(KEYFILE)
    c = paramiko.SSHClient()
    c.set_missing_host_key_policy(paramiko.AutoAddPolicy())
    c.connect(HOST, username=USER, pkey=k, timeout=30, look_for_keys=False, allow_agent=False)
    return c


def run(c, cmd, timeout=120):
    i, o, e = c.exec_command(cmd, timeout=timeout)
    rc = o.channel.recv_exit_status()
    return rc, o.read().decode('utf-8', 'replace'), e.read().decode('utf-8', 'replace')


def upload(c, local, remote, mode=0o644):
    sftp = c.open_sftp()
    with open(local, 'rb') as f:
        with sftp.open(remote, 'wb') as out:
            while True:
                buf = f.read(64*1024)
                if not buf: break
                out.write(buf)
    sftp.chmod(remote, mode)
    sftp.close()


def main():
    c = ssh()

    print('== upload service files ==')
    upload(c, 'deploy/systemd/autosu-studio.service', '/tmp/autosu-studio.service')
    upload(c, 'deploy/systemd/autosu-studio-dev.service', '/tmp/autosu-studio-dev.service')

    print('== install to /etc/systemd/system ==')
    rc, out, err = run(c, 'sudo cp /tmp/autosu-studio.service /etc/systemd/system/ && sudo cp /tmp/autosu-studio-dev.service /etc/systemd/system/ && sudo systemctl daemon-reload && echo INSTALLED', timeout=30)
    print(f'  rc={rc} {out.strip()}')

    print('== enable + start prod (autosu-studio) ==')
    rc, out, err = run(c, 'sudo systemctl enable --now autosu-studio.service 2>&1 && sleep 2 && sudo systemctl is-active autosu-studio.service', timeout=30)
    print(f'  rc={rc} {out.strip()}')

    print('== enable + start dev (autosu-studio-dev) ==')
    rc, out, err = run(c, 'sudo systemctl enable --now autosu-studio-dev.service 2>&1 && sleep 2 && sudo systemctl is-active autosu-studio-dev.service', timeout=30)
    print(f'  rc={rc} {out.strip()}')

    print('== wait 5s for services to start ==')
    time.sleep(5)

    print('== status both ==')
    rc, out, err = run(c, 'systemctl status autosu-studio.service --no-pager -n 5; echo ---; systemctl status autosu-studio-dev.service --no-pager -n 5', timeout=30)
    print(out)

    print('== listening ports ==')
    rc, out, err = run(c, 'ss -tlnp 2>/dev/null | grep -E ":55501|:44441|:22 "', timeout=10)
    print(out)

    c.close()


if __name__ == '__main__':
    main()