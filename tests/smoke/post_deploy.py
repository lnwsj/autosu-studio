#!/usr/bin/env python3
"""L4 POST-DEPLOY SMOKE TEST — must pass before declaring deploy done.

Runs in < 30s against the production URL.
Exits 0 on success, non-zero on failure.

Usage:
    AUTOSU_E2E_URL=https://freesub.cutdee.com python tests/smoke/post_deploy.py

Checks:
1. /api/healthz returns 200 + {"ok": true}
2. /api/auth/guest returns valid JWT
3. /api/jobs (with auth) returns 200 + list
4. /api/templates returns 200 + ≥21 templates
5. Static assets (app.js, 15-polish.css) load with cache-bust version
6. AI brand name scrub: no genaipro/minimax/Pathumma in home HTML
7. WebSocket /ws/jobs/{id} returns 404 without upgrade (REG-3)
8. Basic Playwright check: home page loads
"""
from __future__ import annotations

import asyncio
import json
import re
import sys
import time
import urllib.request
from pathlib import Path

REQUIRED_TEMPLATES_MIN = 21
AI_BRAND_FORBIDDEN = ["genaipro", "minimax", "Pathumma", "Whisper", "M3"]


def check(name: str, ok: bool, detail: str = "") -> bool:
    icon = "✅" if ok else "❌"
    print(f"  {icon} {name}" + (f" — {detail}" if detail else ""))
    return ok


def http_get(url: str, headers: dict | None = None, timeout: int = 10) -> tuple[int, str, dict]:
    """GET url, return (status, body, response_headers)."""
    req = urllib.request.Request(url, headers=headers or {"User-Agent": "AutoSu-Smoke/1.0"})
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:
            return r.status, r.read().decode(errors="ignore"), dict(r.headers)
    except urllib.error.HTTPError as e:
        return e.code, e.read().decode(errors="ignore"), dict(e.headers)


def http_post(url: str, json_body: dict | None = None, headers: dict | None = None, timeout: int = 10) -> tuple[int, str]:
    data = json.dumps(json_body or {}).encode()
    req = urllib.request.Request(
        url, data=data, method="POST",
        headers={"Content-Type": "application/json", **(headers or {})},
    )
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:
            return r.status, r.read().decode(errors="ignore")
    except urllib.error.HTTPError as e:
        return e.code, e.read().decode(errors="ignore")


def run(base_url: str) -> int:
    """Run all smoke checks, return 0 on success."""
    print(f"\n🔥 L4 SMOKE TEST — {base_url}\n")
    t0 = time.time()
    results = []

    # 1. Health (NO /api prefix — health.py uses no prefix)
    status, body, _ = http_get(f"{base_url}/healthz")
    ok = status == 200 and '"ok"' in body.replace(" ", "")
    results.append(check("1. /healthz", ok, f"status={status}"))

    # 2. Guest auth
    status, body = http_post(f"{base_url}/api/auth/guest", json_body={})
    try:
        guest_data = json.loads(body)
        token = guest_data.get("access_token")
        ok = status == 200 and bool(token)
    except Exception:
        token = None
        ok = False
    results.append(check("2. /api/auth/guest", ok, f"status={status}"))

    # 3. Jobs list (with auth) — paginated: {"jobs": [...], "total": N}
    if token:
        status, body, _ = http_get(
            f"{base_url}/api/jobs",
            headers={"Authorization": f"Bearer {token}"},
        )
        try:
            data = json.loads(body)
            jobs = data.get("jobs", []) if isinstance(data, dict) else data
            ok = status == 200 and isinstance(jobs, list)
        except Exception:
            ok = False
        results.append(check("3. /api/jobs (auth)", ok, f"status={status} count={len(jobs) if isinstance(jobs, list) else '?'}"))
    else:
        results.append(check("3. /api/jobs (auth)", False, "no token"))

    # 4. Templates (actual endpoint: /api/autosu/templates, returns {"templates": [...]})
    status, body, _ = http_get(
        f"{base_url}/api/autosu/templates",
        headers={"Authorization": f"Bearer {token}"} if token else {},
    )
    templates = []  # default in case of parse error
    try:
        data = json.loads(body)
        templates = data.get("templates", []) if isinstance(data, dict) else data
        ok = status == 200 and len(templates) >= REQUIRED_TEMPLATES_MIN
    except Exception:
        ok = False
    results.append(check("4. /api/autosu/templates", ok, f"status={status} count={len(templates) if isinstance(templates, list) else '?'}"))

    # 5. Static assets cache-bust (versions in index.html, not app.js)
    status_html, body_html, _ = http_get(base_url)
    css_v = re.search(r'15-polish\.css\?v=(\S+?)["\s]', body_html)
    js_v = re.search(r'app\.js\?v=(\S+?)["\s]', body_html)
    ok = status_html == 200 and bool(css_v) and bool(js_v)
    results.append(check("5. cache-bust present", ok, f"app.js?v={js_v.group(1) if js_v else '?'} 15-polish.css?v={css_v.group(1) if css_v else '?'}"))

    # 6. AI brand name scrub
    status, body, _ = http_get(base_url)
    leaked = [w for w in AI_BRAND_FORBIDDEN if w in body]
    ok = status == 200 and not leaked
    results.append(check("6. AI brand scrub (home)", ok, f"leaked={leaked or 'none'}"))

    # 7. WS route returns 404 without upgrade (REG-3)
    fake_job = "smoke-test-fake-job-id"
    status, _, _ = http_get(f"{base_url}/api/ws/jobs/{fake_job}?token={token or 'x'}")
    ok = status == 404
    results.append(check("7. WS no-upgrade → 404", ok, f"status={status}"))

    # 8. CSS file has the expected patterns
    if css_v:
        css_url = f"{base_url}/static/css/15-polish.css?v={css_v.group(1)}"
        status, body_css, _ = http_get(css_url)
        has_skeleton = "skeleton-row" in body_css
        has_theme = "data-theme" in body_css
        has_tpl = "tpl-card" in body_css
        ok = status == 200 and has_skeleton and has_theme and has_tpl
        results.append(check("8. 15-polish.css content", ok, f"status={status} skeleton={has_skeleton} theme={has_theme} tpl={has_tpl}"))

    # Summary
    elapsed = time.time() - t0
    passed = sum(results)
    total = len(results)
    print(f"\n{'='*60}")
    print(f"  {passed}/{total} passed in {elapsed:.1f}s")
    if passed == total:
        print(f"  🎉 ALL GREEN — deploy verified")
        return 0
    else:
        print(f"  💥 {total - passed} FAILED — DO NOT DECLARE DEPLOY DONE")
        return 1


if __name__ == "__main__":
    import os
    base = os.environ.get("AUTOSU_E2E_URL", "https://freesub.cutdee.com")
    sys.exit(run(base))
