#!/usr/bin/env python3
"""Deploy code to /opt/autosu-studio (prod) AND /opt/autosu-studio-dev.

Uploads local tarball, extracts, creates venv, installs requirements.
"""
import io
import os
import sys
import time
import hashlib
import paramiko

HOST = '192.168.1.42'
USER = 'sj88'
KEYFILE = os.path.expanduser('~/.ssh/id_ed25519_autosu')
TARBALL_WIN = r'C:\Users\SJ8888~1\AppData\Local\Temp\autosu-studio.tar.gz'
TARBALL = TARBALL_WIN

# (dir, port, service)
INSTANCES = [
    ('/opt/autosu-studio',     55501, 'autosu-studio.service'),
    ('/opt/autosu-studio-dev', 44441, 'autosu-studio-dev.service'),
]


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


def upload_tarball(c, local_path, remote_path):
    sftp = c.open_sftp()
    size = os.path.getsize(local_path)
    with open(local_path, 'rb') as f:
        with sftp.open(remote_path, 'wb') as out:
            chunk = 64 * 1024
            sent = 0
            while True:
                buf = f.read(chunk)
                if not buf:
                    break
                out.write(buf)
                sent += len(buf)
    sftp.chmod(remote_path, 0o644)
    sftp.close()
    return size


def main():
    c = ssh()

    print(f'== upload tarball ({os.path.getsize(TARBALL)//1024} KB) ==')
    sz = upload_tarball(c, TARBALL, '/tmp/autosu-studio.tar.gz')
    print(f'  uploaded {sz} bytes -> /tmp/autosu-studio.tar.gz')
    rc, out, err = run(c, 'ls -la /tmp/autosu-studio.tar.gz; sha256sum /tmp/autosu-studio.tar.gz', timeout=10)
    print(out)

    for path, port, svc in INSTANCES:
        print(f'== deploy to {path} (port {port}, svc {svc}) ==')
        rc, out, err = run(c, f'sudo mkdir -p {path} && sudo chown sj88:sj88 {path} && sudo rm -rf {path}/* && tar -xzf /tmp/autosu-studio.tar.gz -C {path} && echo DEPLOY_OK && ls {path} | head', timeout=60)
        print(f'  rc={rc} {out.strip()}')

    print('== cleanup tarball ==')
    run(c, 'rm -f /tmp/autosu-studio.tar.gz && echo CLEANED')

    c.close()


if __name__ == '__main__':
    main()