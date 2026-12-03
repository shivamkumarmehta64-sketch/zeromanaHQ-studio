"""ZeroManaHQ — Multi-Cloud LLM JSON Router (Gemini -> Cloudflare Workers AI -> Hugging Face).

Eliminates single-provider rate-limit/404 fallbacks by cascading across all configured
zero-cost/free-tier cloud inference providers without using any local RAM/VRAM.
"""

from __future__ import annotations

import json
import os
import re
import urllib.error
import urllib.request
from typing import Any

from app_paths import REPO_ROOT
from google_auth import load_dotenv_file


def _extract_json_object(raw_text: str) -> dict[str, Any] | None:
    """Parse strict JSON or extract the first JSON object from markdown-fenced LLM output."""
    txt = (raw_text or "").strip()
    if not txt:
        return None
    try:
        obj = json.loads(txt)
        return obj if isinstance(obj, dict) else None
    except json.JSONDecodeError:
        pass
    m = re.search(r"\{[\s\S]*\}", txt)
    if not m:
        return None
    try:
        obj = json.loads(m.group(0))
        return obj if isinstance(obj, dict) else None
    except json.JSONDecodeError:
        return None


def _try_omniroute_json(prompt: str, temperature: float, timeout: int) -> tuple[dict[str, Any] | None, str]:
    """Use local OmniRoute router (OpenAI-compatible /v1/chat/completions on port 20128) if running."""
    api_key = os.environ.get("OMNIROUTE_API_KEY", "").strip()
    base = (os.environ.get("OMNIROUTE_BASE_URL") or os.environ.get("ANTHROPIC_BASE_URL") or "").strip().rstrip("/")
    if not base and api_key:
        base = "http://localhost:20128"
    if not base:
        return None, ""
    url = f"{base}/v1/chat/completions" if not base.endswith("/v1") else f"{base}/chat/completions"
    model = os.environ.get("OMNIROUTE_MODEL", "auto").strip() or "auto"
    headers = {"Content-Type": "application/json"}
    if api_key:
        headers["Authorization"] = f"Bearer {api_key}"
    payload = json.dumps({
        "model": model,
        "messages": [
            {"role": "system", "content": "Always respond with a single valid JSON object and no extra commentary."},
            {"role": "user", "content": prompt},
        ],
        "temperature": temperature,
        "max_tokens": 1600,
    }).encode("utf-8")
    req = urllib.request.Request(url, data=payload, headers=headers, method="POST")
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            raw = json.loads(resp.read().decode("utf-8"))
        text = str(raw["choices"][0]["message"]["content"])
        parsed = _extract_json_object(text)
        if parsed is not None:
            return parsed, f"omniroute:{raw.get('model', model)}"
    except (urllib.error.HTTPError, urllib.error.URLError, TimeoutError, OSError, KeyError, IndexError, json.JSONDecodeError):
        pass
    return None, ""


def _try_gemini_json(prompt: str, temperature: float, timeout: int) -> tuple[dict[str, Any] | None, str]:
    api_key = os.environ.get("GEMINI_API_KEY", "").strip()
    if not api_key:
        return None, ""
    primary = os.environ.get("GEMINI_MODEL", "gemini-2.5-flash").strip() or "gemini-2.5-flash"
    models = [primary]
    for fb in ("gemini-2.5-flash", "gemini-2.0-flash", "gemini-flash-latest"):
        if fb not in models:
            models.append(fb)

    payload = json.dumps({
        "contents": [{"parts": [{"text": prompt}]}],
        "generationConfig": {"responseMimeType": "application/json", "temperature": temperature},
    }).encode("utf-8")

    for model in models:
        url = f"https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent?key={api_key}"
        req = urllib.request.Request(url, data=payload, headers={"Content-Type": "application/json"}, method="POST")
        try:
            with urllib.request.urlopen(req, timeout=timeout) as resp:
                raw = json.loads(resp.read().decode("utf-8"))
            text = raw["candidates"][0]["content"]["parts"][0]["text"]
            parsed = _extract_json_object(text)
            if parsed is not None:
                return parsed, f"gemini:{model}"
        except (urllib.error.HTTPError, urllib.error.URLError, TimeoutError, OSError, KeyError, json.JSONDecodeError):
            continue
    return None, ""


def _try_cloudflare_json(prompt: str, temperature: float, timeout: int) -> tuple[dict[str, Any] | None, str]:
    account_id = os.environ.get("CF_ACCOUNT_ID", "").strip()
    token = os.environ.get("CF_API_TOKEN", "").strip()
    if not account_id or not token:
        return None, ""

    model = os.environ.get("CF_LLM_MODEL", "@cf/meta/llama-3.1-8b-instruct").strip() or "@cf/meta/llama-3.1-8b-instruct"
    url = f"https://api.cloudflare.com/client/v4/accounts/{account_id}/ai/run/{model}"
    payload = json.dumps({
        "messages": [
            {"role": "system", "content": "Always respond with a single valid JSON object and no extra commentary."},
            {"role": "user", "content": prompt},
        ],
        "temperature": temperature,
        "max_tokens": 1400,
    }).encode("utf-8")
    req = urllib.request.Request(
        url,
        data=payload,
        headers={"Authorization": f"Bearer {token}", "Content-Type": "application/json"},
        method="POST",
    )
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            raw = json.loads(resp.read().decode("utf-8"))
        text = str((raw.get("result") or {}).get("response") or "")
        parsed = _extract_json_object(text)
        if parsed is not None:
            return parsed, f"cloudflare:{model}"
    except (urllib.error.HTTPError, urllib.error.URLError, TimeoutError, OSError, KeyError, json.JSONDecodeError):
        pass
    return None, ""


def _try_huggingface_json(prompt: str, temperature: float, timeout: int) -> tuple[dict[str, Any] | None, str]:
    hf_token = (os.environ.get("HF_TOKEN") or os.environ.get("HUGGINGFACE_TOKEN") or "").strip()
    if not hf_token:
        return None, ""

    model = os.environ.get("HF_LLM_MODEL", "Qwen/Qwen2.5-7B-Instruct").strip() or "Qwen/Qwen2.5-7B-Instruct"
    url = "https://router.huggingface.co/v1/chat/completions"
    payload = json.dumps({
        "model": model,
        "messages": [
            {"role": "system", "content": "Always respond with a single valid JSON object and no extra commentary."},
            {"role": "user", "content": prompt},
        ],
        "temperature": temperature,
        "max_tokens": 1400,
    }).encode("utf-8")
    req = urllib.request.Request(
        url,
        data=payload,
        headers={"Authorization": f"Bearer {hf_token}", "Content-Type": "application/json"},
        method="POST",
    )
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            raw = json.loads(resp.read().decode("utf-8"))
        text = str(raw["choices"][0]["message"]["content"])
        parsed = _extract_json_object(text)
        if parsed is not None:
            return parsed, f"huggingface:{model}"
    except (urllib.error.HTTPError, urllib.error.URLError, TimeoutError, OSError, KeyError, IndexError, json.JSONDecodeError):
        pass
    return None, ""


def call_cloud_json(prompt: str, temperature: float = 0.7, timeout: int = 22) -> tuple[dict[str, Any] | None, str]:
    """Cascade across OmniRoute -> Gemini -> Cloudflare Workers AI -> Hugging Face Inference Router."""
    load_dotenv_file(REPO_ROOT / ".env")
    for fn in (_try_omniroute_json, _try_gemini_json, _try_cloudflare_json, _try_huggingface_json):
        parsed, provider = fn(prompt, temperature, timeout)
        if parsed is not None:
            return parsed, provider
    return None, ""
