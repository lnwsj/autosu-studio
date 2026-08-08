#!/bin/bash
# Reinstall venv on sj88ai without ensurepip (Ubuntu 26.04 disables it)
set -e
for path in /opt/autosu-studio /opt/autosu-studio-dev; do
  echo "=== $path ==="
  rm -rf "$path/.venv"
  python3 -m venv --without-pip "$path/.venv" 2>&1 | tail -2
  echo "venv created"
  # Use system pip to install pip + setuptools into venv
  pip3 install --target="$path/.venv/lib/python3.14/site-packages" --upgrade pip wheel setuptools 2>&1 | tail -3
  echo "pip bootstrapped"
  # Now use venv's pip to install requirements
  "$path/.venv/bin/python" -m pip --version 2>&1 | head -1
  "$path/.venv/bin/python" -m pip install -r "$path/requirements.txt" 2>&1 | tail -3
  echo "requirements installed"
  "$path/.venv/bin/python" -m pip install faster-whisper nvidia-cublas-cu12 nvidia-cuda-runtime-cu12 nvidia-cudnn-cu12 pythainlp 2>&1 | tail -3
  echo "extras installed"
  echo "total: $("$path/.venv/bin/python" -m pip list 2>/dev/null | wc -l) packages"
done
echo "DONE"