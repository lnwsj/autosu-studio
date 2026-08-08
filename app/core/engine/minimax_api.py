"""AutoSu engine — M3 API response extraction + spellfix application.

Public:
- _extract_minimax_content — extract text from API response (Anthropic or OpenAI)
- _minimax_spellfix_urllib_fallback — urllib-based API call (legacy path)
- _apply_minimax_spellfix — apply spellfix to a list of cues (top-level orchestrator)
"""
from __future__ import annotations

import json
import os
from typing import Any

from ..autosu_settings import AutoSuSettings
from ._common import LogCallback, _env_flag
from .spellfix import _minimax_spellfix_batch, _parse_minimax_spellfix_content


def _extract_minimax_content(payload: dict, *, api_style: str) -> str:
    """Extract text content from either OpenAI or Anthropic response shape."""
    if api_style == "anthropic":
        content = payload.get("content") if isinstance(payload, dict) else None
        if isinstance(content, list):
            parts: list[str] = []
            for item in content:
                if isinstance(item, dict) and item.get("type") == "text":
                    parts.append(str(item.get("text") or ""))
            return "".join(parts)
        if isinstance(content, str):
            return content
    # OpenAI / generic
    if isinstance(payload, dict):
        choices = payload.get("choices")
        if isinstance(choices, list) and choices:
            ch0 = choices[0]
            if isinstance(ch0, dict):
                msg = ch0.get("message", {})
                if isinstance(msg, dict):
                    return str(msg.get("content") or "")
                return str(ch0.get("text") or "")
    return ""


def _minimax_spellfix_urllib_fallback(
    cues_text: list[str],
    api_url: str,
    api_key: str,
    log: LogCallback,
) -> list[str]:
    """Legacy urllib-based API call (used when requests library unavailable)."""
    if not cues_text or not api_url or not api_key:
        return list(cues_text)
    try:
        from urllib import request as urlrequest
        from urllib import error as urlerror
    except Exception:
        return list(cues_text)
    payload = {
        "model": "MiniMax-M3",
        "messages": [
            {"role": "system", "content": "You are a Thai subtitle spellfixer."},
            {"role": "user", "content": json.dumps(cues_text, ensure_ascii=False)},
        ],
    }
    headers = {
        "Content-Type": "application/json",
        "Authorization": f"Bearer {api_key}",
    }
    try:
        req = urlrequest.Request(
            api_url, data=json.dumps(payload).encode("utf-8"), headers=headers, method="POST"
        )
        with urlrequest.urlopen(req, timeout=60) as resp:
            body = resp.read().decode("utf-8", errors="ignore")
    except (urlerror.URLError, urlerror.HTTPError, OSError) as exc:
        log(f"[AutoSu][WARN] spellfix urllib fallback failed: {exc}")
        return list(cues_text)
    try:
        data = json.loads(body)
    except json.JSONDecodeError:
        return list(cues_text)
    content = _extract_minimax_content(data, api_style="openai")
    parsed = _parse_minimax_spellfix_content(content, len(cues_text))
    if parsed and len(parsed) == len(cues_text):
        return parsed
    return list(cues_text)


def _apply_minimax_spellfix(
    cues: list[tuple[float, float, str]],
    settings: AutoSuSettings,
    log: LogCallback,
) -> list[tuple[float, float, str]]:
    """Apply M3 spellfix to the cues list (if enabled)."""
    if not cues:
        return cues
    if not bool(getattr(settings, "ai_spellfix_before_burn", False)):
        return cues
    if not _env_flag("AUTOSU_MINIMAX_SPELLFIX_ENABLED", "1"):
        return cues
    if not os.getenv("MINIMAX_API_KEY", "").strip():
        log("[AutoSu] minimax spell-fix skipped: MINIMAX_API_KEY not set")
        return cues
    texts = [str(t) for _, _, t in cues]
    if not texts:
        return cues
    fixed = _minimax_spellfix_batch(texts, settings, log)
    if len(fixed) != len(cues):
        return cues
    out: list[tuple[float, float, str]] = []
    for (s, e, _), new_text in zip(cues, fixed):
        out.append((s, e, new_text))
    return out
