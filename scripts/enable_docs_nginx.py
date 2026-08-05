#!/usr/bin/env python3
"""Copy updated nginx config to VPS, test, and reload."""
import os
import sys
import time
import paramiko

VPS_HOST = "157.85.107.40"
VPS_USER = "sj88"
VPS_PASS = "BsNmc0$TSt$e"
LOCAL_CONF = "/workspace/autosu-studio/deploy/nginx/freesub.cutdee.com.ssl.conf"
REMOTE_TMP = "/tmp/freesub.cutdee.com.ssl.conf"
REMOTE_FINAL = "/etc/nginx/sites-enabled/freesub.cutdee.com.ssl.conf"


def main():
    print("=== 1. Upload new config ===")
    ssh = paramiko.SSHClient()
    ssh.set_missing_host_key_policy(paramiko.AutoAddPolicy())
    ssh.connect(
        VPS_HOST, username=VPS_USER, password=VPS_PASS,
        timeout=30, banner_timeout=120, auth_timeout=120
    )
    sftp = ssh.open_sftp()
    
    # Backup current
    print(f"  Backing up {REMOTE_FINAL}")
    ssh.exec_command(f"echo '{VPS_PASS}' | sudo -S cp {REMOTE_FINAL} {REMOTE_FINAL}.bak")
    time.sleep(0.5)
    
    # Upload new
    print(f"  Uploading to {REMOTE_TMP}")
    with open(LOCAL_CONF, "rb") as local_f:
        with sftp.open(REMOTE_TMP, "wb") as remote_f:
            while True:
                chunk = local_f.read(32768)
                if not chunk:
                    break
                remote_f.write(chunk)
    sftp.close()
    
    # Move to final location
    print(f"  Installing to {REMOTE_FINAL}")
    commands = [
        f"cp {REMOTE_TMP} {REMOTE_FINAL}",
        f"chown sj88:sj88 {REMOTE_FINAL}",
        f"chmod 644 {REMOTE_FINAL}",
    ]
    for cmd in commands:
        stdin, stdout, stderr = ssh.exec_command(
            f"echo '{VPS_PASS}' | sudo -S bash -c \"{cmd}\""
        )
        stdout.read()
        time.sleep(0.3)
    
    # Test nginx config
    print("\n=== 2. Test nginx config ===")
    stdin, stdout, stderr = ssh.exec_command("sudo nginx -t 2>&1")
    out = stdout.read().decode()
    print(out)
    
    if "test failed" in out.lower() or "error" in out.lower():
        print("\n❌ nginx test failed, NOT reloading")
        # Restore backup
        ssh.exec_command(f"echo '{VPS_PASS}' | sudo -S cp {REMOTE_FINAL}.bak {REMOTE_FINAL}")
        ssh.close()
        sys.exit(1)
    
    # Reload
    print("\n=== 3. Reload nginx ===")
    stdin, stdout, stderr = ssh.exec_command("sudo systemctl reload nginx 2>&1")
    print(stdout.read().decode())
    print(stderr.read().decode())
    time.sleep(1)
    
    # Test the URL
    print("\n=== 4. Test URL ===")
    stdin, stdout, stderr = ssh.exec_command(
        "curl -sI https://freesub.cutdee.com/docs/index.html 2>&1 | head -5"
    )
    print(stdout.read().decode())
    
    ssh.close()
    print("\n=== ✅ Done! ===")
    print("Live at: https://freesub.cutdee.com/docs/")


if __name__ == "__main__":
    main()
