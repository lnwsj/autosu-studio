#!/usr/bin/env python3
"""Bootstrap remote server: push SSH pubkey + install NOPASSWD sudoers.

Strategy:
  1. Use password auth once to push public key.
  2. Verify key-based auth works.
  3. Write a shell script to /tmp/sj88-sudoers.sh via SFTP.
  4. Use 'echo PWD | sudo -S bash /tmp/sj88-sudoers.sh' (heredoc-free pipe).
"""
import os
import sys
import time
import paramiko

HOST = '192.168.1.42'
USER = 'sj88'
PWD = os.environ.get('AUTOSU_SSH_PASSWORD', '')
KEYFILE = os.path.expanduser('~/.ssh/id_ed25519_autosu')

SUDOERS_FILE = '/tmp/sj88-sudoers.sh'
SUDOERS_BODY = """#!/bin/bash
set -e
cat > /etc/sudoers.d/sj88 <<'EOF'
sj88 ALL=(ALL) NOPASSWD: ALL
EOF
chmod 0440 /etc/sudoers.d/sj88
rm -f /tmp/sj88-sudoers.sh
echo SUDOERS_OK
"""


def ssh_password():
    c = paramiko.SSHClient()
    c.set_missing_host_key_policy(paramiko.AutoAddPolicy())
    c.connect(HOST, username=USER, password=PWD, timeout=20, look_for_keys=False, allow_agent=False)
    return c


def ssh_key():
    k = paramiko.Ed25519Key.from_private_key_file(KEYFILE)
    c = paramiko.SSHClient()
    c.set_missing_host_key_policy(paramiko.AutoAddPolicy())
    c.connect(HOST, username=USER, pkey=k, timeout=20, look_for_keys=False, allow_agent=False)
    return c


def run(c, cmd, timeout=120):
    i, o, e = c.exec_command(cmd, timeout=timeout)
    rc = o.channel.recv_exit_status()
    return rc, o.read().decode('utf-8', 'replace'), e.read().decode('utf-8', 'replace')


def main():
    print('== step 1: push public key (password auth) ==')
    with open(KEYFILE + '.pub') as f:
        pubkey = f.read().strip()

    c = ssh_password()
    sftp = c.open_sftp()
    try:
        sftp.mkdir('.ssh')
    except IOError:
        pass

    try:
        with sftp.open('.ssh/authorized_keys', 'rb') as fh:
            existing = fh.read().decode('utf-8', 'replace')
    except IOError:
        existing = ''
    if pubkey in existing:
        print('  pubkey already present')
    else:
        new = (existing.rstrip('\n') + '\n' + pubkey + '\n').lstrip('\n')
        with sftp.open('.ssh/authorized_keys', 'wb') as fh:
            fh.write(new.encode())
        sftp.chmod('.ssh', 0o700)
        sftp.chmod('.ssh/authorized_keys', 0o600)
        print('  pubkey appended + perms set')
    sftp.close()
    c.close()

    print('== step 2: test key-based auth ==')
    c = ssh_key()
    rc, out, _ = run(c, 'whoami; hostname; date -Iseconds')
    print(f'  rc={rc}  {out.strip()}')

    print('== step 3: install sudoers NOPASSWD ==')
    sftp = c.open_sftp()
    with sftp.open(SUDOERS_FILE, 'wb') as fh:
        fh.write(SUDOERS_BODY.encode())
    sftp.chmod(SUDOERS_FILE, 0o755)
    sftp.close()

    # Use heredoc-free pipe: sh reads password from stdin, sudo uses -S
    rc, out, err = run(c, f"echo '{PWD}' | sudo -S -p '' bash {SUDOERS_FILE}", timeout=30)
    print(f'  sudoers install rc={rc} out={out.strip()} err={err.strip()[:200]}')

    rc, out, err = run(c, 'sudo -n whoami && echo SUDO_NOPASSWD_OK', timeout=10)
    print(f'  verify rc={rc} out={out.strip()} err={err.strip()}')
    c.close()


if __name__ == '__main__':
    main()