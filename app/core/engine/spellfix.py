"""AutoSu engine — spellfix content parsing + batch API calls.

Public:
- _strip_think_and_code_fence — strip <think>...</think> and ```...```
- _extract_json_object_text — find first {...} in text
- _parse_minimax_spellfix_content — parse the per-cue spell-fixed text
- _minimax_spellfix_batch — call the M3 spellfix API for a batch of cues
"""
from __future__ import annotations

import json
import re
from typing import Any

from ..autosu_settings import AutoSuSettings
from ._common import LogCallback


def _strip_think_and_code_fence(text: str) -> str:
    """Strip <think>...</think> blocks and ```...``` code fences."""
    if not text:
        return ""
    s = str(text)
    s = re.sub(r"<think>.*?</think>", "", s, flags=re.DOTALL)
    s = re.sub(r"```[a-zA-Z]*\n.*?```", "", s, flags=re.DOTALL)
    return s.strip()


def _extract_json_object_text(text: str) -> str:
    """Find the first {...} substring in text (greedy)."""
    if not text:
        return ""
    m = re.search(r"\{.*\}", text, flags=re.DOTALL)
    return m.group(0) if m else ""


def _parse_minimax_spellfix_content(raw_content: str, expected_count: int) -> list[str] | None:
    """Parse the M3 spellfix response into a list of N corrected strings."""
    if not raw_content:
        return None
    text = _strip_think_and_code_fence(raw_content)
    try:
        v = json.loads(text)
        if isinstance(v, list) and len(v) == expected_count and all(isinstance(x, str) for x in v):
            return [str(x) for x in v]
        if isinstance(v, dict):
            for k in ("cues", "results", "lines", "texts", "items"):
                if k in v and isinstance(v[k], list) and len(v[k]) == expected_count:
                    return [str(x) for x in v[k]]
            string_vals = [v[k] for k in v if isinstance(v[k], str)]
            if len(string_vals) == expected_count:
                return string_vals
    except (json.JSONDecodeError, ValueError):
        pass
    obj_text = _extract_json_object_text(text)
    if obj_text:
        try:
            v = json.loads(obj_text)
            if isinstance(v, dict):
                for k in ("cues", "results", "lines", "texts", "items"):
                    if k in v and isinstance(v[k], list) and len(v[k]) == expected_count:
                        return [str(x) for x in v[k]]
        except (json.JSONDecodeError, ValueError):
            pass
    lines = [ln.strip() for ln in text.splitlines() if ln.strip()]
    if len(lines) == expected_count:
        return lines
    return None


def _minimax_spellfix_batch(
    cues_text: list[str],
    settings: AutoSuSettings,
    log: LogCallback,
) -> list[str]:
    """Call the M3 spellfix API for a batch of cue strings."""
    if not cues_text:
        return []
    api_key = getattr(settings, "spellfix_api_key", "") or ""
    if not api_key:
        return list(cues_text)
    system_prompt = getattr(settings, "spellfix_system_prompt", "") or ""
    user_prompt_template = getattr(settings, "spellfix_user_prompt_template", "") or ""
    try:
        from urllib import request as urlrequest
        from urllib import error as urlerror
    except Exception:
        return list(cues_text)
    payload = {
        "model": getattr(settings, "spellfix_model", "MiniMax-M3") or "MiniMax-M3",
        "system": system_prompt or "You are a Thai subtitle spellfixer.",
        "user": (user_prompt_template or "Fix Thai spelling: {cues}\nReturn JSON list of {n} strings.").format(
            cues=json.dumps(cues_text, ensure_ascii=False),
            n=len(cues_text),
        ),
        "max_tokens": min(2048, 64 * len(cues_text) + 64),
    }
    headers = {
        "Content-Type": "application/json",
        "x-api-key": api_key,
        "anthropic-version": "2023-06-01",
    }
    url = getattr(settings, "spellfix_api_url", "") or ""
    if not url:
        return list(cues_text)
    try:
        req = urlrequest.Request(
            url, data=json.dumps(payload).encode("utf-8"), headers=headers, method="POST"
        )
        with urlrequest.urlopen(req, timeout=60) as resp:
            body = resp.read().decode("utf-8", errors="ignore")
    except (urlerror.URLError, urlerror.HTTPError, OSError) as exc:
        log(f"[AutoSu][WARN] spellfix call failed: {exc}")
        return list(cues_text)
    except Exception as exc:
        log(f"[AutoSu][WARN] spellfix unexpected: {exc}")
        return list(cues_text)
    try:
        data = json.loads(body)
    except json.JSONDecodeError:
        log("[AutoSu][WARN] spellfix response not JSON")
        return list(cues_text)
    content = ""
    if isinstance(data, dict):
        if "content" in data and isinstance(data["content"], list):
            for block in data["content"]:
                if isinstance(block, dict) and block.get("type") == "text":
                    content += str(block.get("text", ""))
        if not content and "choices" in data:
            choices = data["choices"]
            if choices and isinstance(choices, list):
                msg = choices[0].get("message", {}) if isinstance(choices[0], dict) else {}
                content = str(msg.get("content", ""))
    parsed = _parse_minimax_spellfix_content(content, len(cues_text))
    if parsed and len(parsed) == len(cues_text):
        log(f"[AutoSu] spellfix: corrected {len(cues_text)} cues")
        return parsed
    log("[AutoSu][WARN] spellfix returned unexpected shape; keeping originals")
    return list(cues_text)
