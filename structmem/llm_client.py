# -*- coding: utf-8 -*-
"""Zero-dependency OpenAI-compatible BYOK client with localhost proxy bypass & disk cache."""
from __future__ import annotations

import hashlib
import json
import os
import re
import time
import urllib.request
from typing import Any


def load_dotenv(path: str) -> None:
    if not os.path.exists(path):
        return
    with open(path, encoding="utf-8") as f:
        for line in f:
            s = line.strip()
            if not s or s.startswith("#") or "=" not in s:
                continue
            k, v = s.split("=", 1)
            k, v = k.strip(), v.strip().strip('"').strip("'")
            if k and k not in os.environ:
                os.environ[k] = v


class OpenAICompatClient:
    """Minimal BYOK client supporting OpenAI, DeepSeek, or local OAI gateways (e.g., 127.0.0.1)."""

    def __init__(
        self,
        base_url: str | None = None,
        api_key: str | None = None,
        fast_model: str | None = None,
        strong_model: str | None = None,
        disable_thinking: bool | None = None,
        cache_dir: str | None = None,
        timeout_sec: float = 45.0,
    ) -> None:
        self.base_url = (base_url or os.environ.get("LLM_BASE_URL") or "https://api.openai.com/v1").rstrip("/")
        self.api_key = api_key if api_key is not None else os.environ.get("LLM_API_KEY", "")
        self.fast_model = fast_model or os.environ.get("FAST_MODEL") or "gpt-4o-mini"
        self.strong_model = strong_model or os.environ.get("STRONG_MODEL") or "gpt-4o"
        if disable_thinking is None:
            self.disable_thinking = os.environ.get("LLM_DISABLE_THINKING", "false").lower() in ("1", "true", "yes")
        else:
            self.disable_thinking = disable_thinking
        self.cache_dir = cache_dir
        self.timeout_sec = timeout_sec
        self._is_local = ("127.0.0.1" in self.base_url) or ("localhost" in self.base_url)
        self._opener = (
            urllib.request.build_opener(urllib.request.ProxyHandler({}))
            if self._is_local
            else urllib.request.build_opener()
        )

    @property
    def enabled(self) -> bool:
        return bool(self.api_key) or self._is_local

    def chat(self, messages: list[dict[str, str]], model: str | None = None, temp: float = 0.2) -> tuple[str, float, bool]:
        mdl = model or self.fast_model
        payload: dict[str, Any] = {"model": mdl, "messages": messages, "temperature": temp, "stream": False}
        if self.disable_thinking:
            payload["thinking"] = {"type": "disabled"}

        cache_file = None
        if self.cache_dir:
            os.makedirs(self.cache_dir, exist_ok=True)
            key = hashlib.sha256(json.dumps({"url": self.base_url, "payload": payload}, sort_keys=True).encode("utf-8")).hexdigest()[:24]
            cache_file = os.path.join(self.cache_dir, f"{key}.json")
            if os.path.exists(cache_file):
                cached = json.load(open(cache_file, encoding="utf-8"))
                return cached["content"], 0.0, True

        headers = {"Content-Type": "application/json"}
        if self.api_key and not self._is_local:
            headers["Authorization"] = f"Bearer {self.api_key}"

        req = urllib.request.Request(
            f"{self.base_url}/chat/completions",
            data=json.dumps(payload, ensure_ascii=False).encode("utf-8"),
            headers=headers,
            method="POST",
        )
        t0 = time.time()
        with self._opener.open(req, timeout=self.timeout_sec) as resp:
            data = json.loads(resp.read().decode("utf-8"))
        dt = round(time.time() - t0, 3)
        content = (data["choices"][0]["message"].get("content") or "").strip()

        if cache_file:
            with open(cache_file, "w", encoding="utf-8") as f:
                json.dump({"content": content, "dt": dt}, f, ensure_ascii=False)
        return content, dt, False


def extract_json_object(text: str) -> dict[str, Any]:
    cleaned = re.sub(r"```(?:json)?\s*([\s\S]*?)```", r"\1", text or "").strip()
    for candidate in (cleaned, text or ""):
        m = re.search(r"\{[\s\S]*\}", candidate)
        if not m:
            continue
        try:
            obj = json.loads(m.group(0))
            if isinstance(obj, dict):
                return obj
        except Exception:
            continue
    return {}
