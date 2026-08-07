#!/usr/bin/env python3
"""Scrub all IPs other than 192.168.1.42 from .md and .example files.

Replacements (only IPs, not domain names):
  157.85.107.40    -> <vps-host>
  62.84.178.0      -> <mysql-host>
  110.164.146.205  -> <tts-host>

Excluded from changes:
  192.168.1.42     (the LAN dev box — kept as-is)
  127.0.0.1, 0.0.0.0, 169.254.*, 255.255.* (loopback / link-local / broadcast)
  1.2.3.4          (placeholder example in COMPLIANCE.md)

Skipped directories:
  .git/, deploy/manual/, deploy/proposal/
"""
import os
import re
import sys
from pathlib import Path

ROOT = Path('.')

REPLACEMENTS = [
    # IPs
    ('157.85.107.40',    '<vps-host>'),
    ('62.84.178.0',      '<mysql-host>'),
    ('110.164.146.205',  '<tts-host>'),
    # Domains pointing to other infrastructure
    ('freesub.cutdee.com',                '<prod-domain>'),
    ('tt2026online-v3-dev.sj88ai.com',    '<dev-domain>'),
    ('sj88ai.com',                        '<domain>'),
    ('cutdee.com',                        '<registrar-domain>'),
]

EXCLUDE_DIRS = {'.git', 'deploy/manual', 'deploy/proposal', '.venv', '__pycache__'}
INCLUDED_EXT = {'.md', '.example'}
# also scrub SERVER.md (gitignored but still on disk)
ALSO_SCRUB = {'SERVER.md'}


def should_skip(path: Path) -> bool:
    parts = set(path.parts)
    return any(d in parts for d in EXCLUDE_DIRS)


def scrub_file(path: Path) -> tuple[bool, dict]:
    """Return (changed, {old: count})."""
    try:
        text = path.read_text(encoding='utf-8', errors='replace')
    except Exception as e:
        print(f'  ! cannot read {path}: {e}', file=sys.stderr)
        return False, {}

    counts = {old: 0 for old, _ in REPLACEMENTS}
    new = text
    for old, new_str in REPLACEMENTS:
        # word-boundary replacement
        pattern = re.compile(r'\b' + re.escape(old) + r'\b')
        new, n = pattern.subn(new_str, new)
        counts[old] = n

    if new == text:
        return False, {}

    path.write_text(new, encoding='utf-8')
    return True, counts


def main():
    targets = []
    for p in ROOT.rglob('*'):
        if not p.is_file():
            continue
        if should_skip(p):
            continue
        if p.suffix in INCLUDED_EXT or p.name in ALSO_SCRUB:
            targets.append(p)

    total_changed = 0
    grand_counts = {old: 0 for old, _ in REPLACEMENTS}
    for p in sorted(targets):
        changed, counts = scrub_file(p)
        if changed:
            total_changed += 1
            for k, v in counts.items():
                grand_counts[k] += v
            cstr = ', '.join(f'{k}={v}' for k, v in counts.items() if v)
            print(f'  * {p}  ({cstr})')

    print()
    print(f'Total files changed: {total_changed}')
    for old, _ in REPLACEMENTS:
        print(f'  {old:20s}  ->  {grand_counts[old]:3d} occurrences replaced')


if __name__ == '__main__':
    main()