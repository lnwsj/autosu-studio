"""REG-17: AI brand name must never leak in user-facing UI.

The 2026-08-09 Pathumma leak was caught by L4 smoke — title='Pathumma + Thai'
in the Try Sample button + 'Pathumma / ไทย / ล่าง' in toast.

This test ensures the leak never returns. It scans static/ for any
forbidden brand name appearing OUTSIDE of:
  - `value="pathumma"` (internal model ID for radio/option)
  - i18n keys like `model.pathumma_name` (translation lookup keys)
  - CSS class names like `model-card-thai`
  - Internal logic strings (progress_msg phase detection)

Run: pytest tests/regression/test_ai_brand_scrub.py -v
Mark: regression (L5)
"""
from __future__ import annotations

import re
from pathlib import Path

import pytest

REPO_ROOT = Path(__file__).resolve().parent.parent.parent
STATIC_DIR = REPO_ROOT / "static"

# Brand names that must NEVER appear in user-facing UI
FORBIDDEN_BRANDS = [
    "genaipro",
    "minimax",
    "Pathumma",  # case-sensitive: data-i18n keys use lowercase
    "Whisper",
    "M3",
    "Anthropic",
]

# Patterns that ARE allowed (internal IDs, i18n keys, etc.)
ALLOWED_PATTERNS = [
    re.compile(r'value="pathumma"'),  # radio button value
    re.compile(r"value='pathumma'"),
    re.compile(r'["\']pathumma["\']'),  # any 'pathumma' or "pathumma" string literal
    re.compile(r"data-i18n[^=]*=\s*['\"]model\.pathumma_"),  # i18n key reference
    re.compile(r"model\.pathumma_\w+"),  # i18n key in dict
    re.compile(r"model-card-thai"),  # CSS class
    re.compile(r"opt-model-radio"),
    re.compile(r"name=[\"']pathumma[\"']"),
    re.compile(r"^#\s*.*Pathumma"),  # comment lines
    re.compile(r"---\s*Pathumma"),  # YAML frontmatter
]


def _is_allowed_context(line: str, brand: str) -> bool:
    """Check if the brand mention is in an allowed context (i18n key, etc.)."""
    for pat in ALLOWED_PATTERNS:
        if pat.search(line):
            return True
    return False


@pytest.mark.regression
@pytest.mark.parametrize("brand", FORBIDDEN_BRANDS)
def test_brand_not_in_static(brand: str):
    """Each forbidden brand must not appear in static/ in a user-facing way."""
    if not STATIC_DIR.exists():
        pytest.skip(f"{STATIC_DIR} not found")

    leaks: list[tuple[Path, int, str]] = []
    for f in STATIC_DIR.rglob("*"):
        if not f.is_file() or f.suffix not in {".html", ".js", ".css"}:
            continue
        try:
            content = f.read_text(encoding="utf-8", errors="ignore")
        except Exception:
            continue
        for i, line in enumerate(content.splitlines(), 1):
            if brand in line and not _is_allowed_context(line, brand):
                leaks.append((f, i, line.strip()[:120]))

    assert not leaks, (
        f"❌ Brand '{brand}' leaked in user-facing UI:\n"
        + "\n".join(f"  {p}:{ln}: {txt}" for p, ln, txt in leaks)
    )


@pytest.mark.regression
def test_no_brand_in_home_html():
    """Specifically check the home page (/) — most public-facing page."""
    index = STATIC_DIR / "index.html"
    if not index.exists():
        pytest.skip("index.html not found")
    content = index.read_text(encoding="utf-8", errors="ignore")
    leaks = []
    for brand in FORBIDDEN_BRANDS:
        for i, line in enumerate(content.splitlines(), 1):
            if brand in line and not _is_allowed_context(line, brand):
                leaks.append((brand, i, line.strip()[:120]))
    assert not leaks, f"❌ Home page leaks: {leaks}"


@pytest.mark.regression
def test_no_brand_in_app_js():
    """app.js is shipped to all users — most critical to scan."""
    app_js = STATIC_DIR / "app.js"
    if not app_js.exists():
        pytest.skip("app.js not found")
    content = app_js.read_text(encoding="utf-8", errors="ignore")
    leaks = []
    # Only check user-facing patterns (toast, alert, button text, title)
    user_facing_patterns = [
        re.compile(r"toast\(['\"`]([^'\"`]+)"),
        re.compile(r"title=['\"]([^'\"]+)['\"]"),
        re.compile(r"alert\(['\"`]([^'\"`]+)"),
        re.compile(r"placeholder=['\"]([^'\"]+)['\"]"),
    ]
    for brand in FORBIDDEN_BRANDS:
        for pat in user_facing_patterns:
            for m in pat.finditer(content):
                if brand in m.group(1):
                    leaks.append((brand, m.group(0)[:120]))
    assert not leaks, f"❌ app.js user-facing leaks: {leaks}"
