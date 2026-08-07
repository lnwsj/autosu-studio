#!/usr/bin/env python3
"""
ssh_run.py - non-interactive SSH runner via paramiko.

Reads AUTOSU_SSH_PASSWORD from env. NEVER prints the password.
Usage:
    AUTOSU_SSH_PASSWORD='...' python scripts/ssh_run.py <host> <user> -- '<bash -c "cmd">'
    python scripts/ssh_run.py <host> <user> --cmd 'hostname'
"""
import os
import sys
import argparse
import getpass
import paramiko


def run(host: str, user: str, password: str, cmd: str, timeout: int = 60) -> int:
    client = paramiko.SSHClient()
    client.load_system_host_keys()
    client.set_missing_host_key_policy(paramiko.AutoAddPolicy())
    client.connect(host, username=user, password=password, timeout=15, look_for_keys=False, allow_agent=False)
    try:
        stdin, stdout, stderr = client.exec_command(cmd, timeout=timeout)
        out = stdout.read().decode("utf-8", errors="replace")
        err = stderr.read().decode("utf-8", errors="replace")
        code = stdout.channel.recv_exit_status()
        if out:
            print(out, end="" if out.endswith("\n") else "\n")
        if err:
            print("[stderr]", err, end="" if err.endswith("\n") else "\n", file=sys.stderr)
        return code
    finally:
        client.close()


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("host")
    ap.add_argument("user")
    ap.add_argument("--cmd", help="single command (joined with &&)")
    ap.add_argument("--script", help="multi-line bash script")
    ap.add_argument("--timeout", type=int, default=120)
    ap.add_argument("--password-env", default="AUTOSU_SSH_PASSWORD")
    args = ap.parse_args()

    pwd = os.environ.get(args.password_env)
    if not pwd:
        pwd = getpass.getpass(f"password for {args.user}@{args.host}: ")

    if args.script:
        body = args.script
    elif args.cmd:
        body = args.cmd
    else:
        print("need --cmd or --script", file=sys.stderr)
        sys.exit(2)

    cmd = f"bash -lc {body!r}"
    sys.exit(run(args.host, args.user, pwd, cmd, timeout=args.timeout))


if __name__ == "__main__":
    main()