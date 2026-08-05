#!/usr/bin/env python3
"""Deploy HTML docs to /var/www/docs/ on VPS via paramiko.

Pattern from auto-cut-live:
1. Build locally to /tmp/autosu-docs-html/
2. SFTP to /tmp/ on VPS
3. sudo cp to /var/www/docs/
4. sudo chown sj88:sj88
5. Add nginx config (one-time)
6. Test URL
"""
import os
import sys
import subprocess
import time
import paramiko

VPS_HOST = "157.85.107.40"
VPS_USER = "sj88"
VPS_PASS = "BsNmc0$TSt$e"  # Note: & needs single-quoted
LOCAL_DIR = "/tmp/autosu-docs-html"
REMOTE_TMP = "/tmp/autosu-docs-html"
REMOTE_FINAL = "/var/www/docs"


def main():
    print("=== 1. SFTP upload ===")
    ssh = paramiko.SSHClient()
    ssh.set_missing_host_key_policy(paramiko.AutoAddPolicy())
    ssh.connect(
        VPS_HOST, username=VPS_USER, password=VPS_PASS,
        timeout=30, banner_timeout=120, auth_timeout=120
    )
    sftp = ssh.open_sftp()
    
    # Ensure remote tmp dir exists
    try:
        sftp.stat(REMOTE_TMP)
    except FileNotFoundError:
        sftp.mkdir(REMOTE_TMP)
    
    # Upload recursively
    uploaded = 0
    for root, dirs, files in os.walk(LOCAL_DIR):
        for f in files:
            local_path = os.path.join(root, f)
            rel_path = os.path.relpath(local_path, LOCAL_DIR)
            remote_path = f"{REMOTE_TMP}/{rel_path}"
            
            # Ensure remote dir exists
            remote_dir = os.path.dirname(remote_path)
            try:
                sftp.stat(remote_dir)
            except FileNotFoundError:
                # Create recursively
                parts = remote_dir.split("/")
                cur = ""
                for p in parts:
                    cur += f"/{p}"
                    if cur == "":
                        cur = "/"
                    try:
                        sftp.stat(cur)
                    except FileNotFoundError:
                        try:
                            sftp.mkdir(cur)
                        except:
                            pass
            
            # Upload (chunked for large files)
            size = os.path.getsize(local_path)
            if size > 2 * 1024 * 1024:
                # Use SFTP put for large files
                sftp.put(local_path, remote_path)
            else:
                # Use chunked write
                with open(local_path, "rb") as local_f:
                    with sftp.open(remote_path, "wb") as remote_f:
                        while True:
                            chunk = local_f.read(32768)
                            if not chunk:
                                break
                            remote_f.write(chunk)
            
            uploaded += 1
            if uploaded % 10 == 0:
                print(f"  Uploaded: {uploaded} files")
    
    sftp.close()
    print(f"  Total: {uploaded} files uploaded to {REMOTE_TMP}")
    
    print("\n=== 2. Move to /var/www/docs/ ===")
    # Remove old, copy new, fix perms
    commands = [
        f"sudo rm -rf {REMOTE_FINAL}",
        f"sudo mkdir -p {REMOTE_FINAL}",
        f"sudo cp -r {REMOTE_TMP}/* {REMOTE_FINAL}/",
        f"sudo chown -R sj88:sj88 {REMOTE_FINAL}",
        f"sudo chmod -R 755 {REMOTE_FINAL}",
    ]
    for cmd in commands:
        print(f"  $ {cmd}")
        stdin, stdout, stderr = ssh.exec_command(
            f"echo '{VPS_PASS}' | sudo -S {cmd}"
        )
        # Wait for completion
        out = stdout.read().decode()
        err = stderr.read().decode()
        if "password" in err.lower() and "incorrect" in err.lower():
            print(f"  ⚠️ sudo password error: {err}")
        time.sleep(0.5)
    
    print("\n=== 3. Test nginx config (preview) ===")
    # Show what nginx config we'd add
    nginx_snippet = """
    # /docs/ — auto-generated from .md files (refresh weekly)
    location ^~ /docs/ {
        alias /var/www/docs/;
        autoindex off;
        expires 1d;
        add_header Cache-Control "public, max-age=86400";
        charset utf-8;
    }
"""
    print(nginx_snippet)
    
    print("=== 4. Cleanup tmp ===")
    ssh.exec_command(f"rm -rf {REMOTE_TMP}")
    
    ssh.close()
    print("\n=== ✅ Done! ===")
    print(f"\nDocs deployed to: https://freesub.cutdee.com/docs/")
    print(f"Index: https://freesub.cutdee.com/docs/index.html")
    print(f"\n⚠️ Manual step: add the nginx location block to:")
    print(f"   /etc/nginx/sites-enabled/freesub.cutdee.com.ssl.conf")
    print(f"   Then: sudo nginx -t && sudo systemctl reload nginx")


if __name__ == "__main__":
    main()
