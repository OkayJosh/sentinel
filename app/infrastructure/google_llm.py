from __future__ import annotations

import json
import re
import time
from dataclasses import dataclass
from typing import Any
from urllib import error, parse, request

from app.config import settings
from app.infrastructure.observability import metrics
from app.infrastructure.security import sanitize_error_text


@dataclass(frozen=True)
class LLMResponse:
    text: str


_CODE_FENCE_RE = re.compile(r"```(?:json)?\s*([\s\S]*?)```", re.IGNORECASE)


def extract_json_object(text: str) -> dict[str, Any] | None:
    """Safely parse JSON even when wrapped in markdown code fences."""
    if not text or not text.strip():
        return None
    raw = text.strip()
    try:
        parsed = json.loads(raw)
        return parsed if isinstance(parsed, dict) else None
    except json.JSONDecodeError:
        pass
    match = _CODE_FENCE_RE.search(raw)
    if match:
        try:
            parsed = json.loads(match.group(1).strip())
            return parsed if isinstance(parsed, dict) else None
        except json.JSONDecodeError:
            pass
    start = raw.find("{")
    end = raw.rfind("}")
    if start != -1 and end > start:
        try:
            parsed = json.loads(raw[start : end + 1])
            return parsed if isinstance(parsed, dict) else None
        except json.JSONDecodeError:
            pass
    return None


class GoogleWorkspaceLLMClient:
    def __init__(
        self,
        api_key: str | None = None,
        endpoint: str | None = None,
        model_id: str | None = None,
        thinking_budget: int | None = None,
        timeout_seconds: int | None = None,
        max_retries: int | None = None,
    ) -> None:
        self._api_key = api_key or settings.google_ai_workspace_api_key
        self._endpoint = endpoint or settings.google_ai_workspace_endpoint
        self._model_id = model_id or settings.google_ai_model_id
        self._thinking_budget = thinking_budget if thinking_budget is not None else settings.google_ai_thinking_budget
        self._timeout = timeout_seconds if timeout_seconds is not None else settings.google_ai_timeout_seconds
        self._max_retries = max_retries if max_retries is not None else settings.google_ai_max_retries

    def generate(
        self,
        prompt: str,
        *,
        response_mime_type: str | None = None,
        response_schema: dict[str, Any] | None = None,
    ) -> LLMResponse:
        if not self._api_key:
            raise RuntimeError("GOOGLE_AI_WORKSPACE_API_KEY is not configured")

        url = self._build_url()
        body: dict[str, Any] = {
            "contents": [{"parts": [{"text": prompt}]}],
        }
        gen_config: dict[str, Any] = {}
        if self._thinking_budget is not None:
            gen_config["thinkingConfig"] = {"thinkingBudget": self._thinking_budget}
        if response_mime_type:
            gen_config["responseMimeType"] = response_mime_type
        if response_schema:
            gen_config["responseSchema"] = response_schema
        if gen_config:
            body["generationConfig"] = gen_config

        data = json.dumps(body).encode("utf-8")
        last_exc: Exception | None = None
        for attempt in range(self._max_retries + 1):
            req = request.Request(url, data=data, method="POST")
            req.add_header("Content-Type", "application/json")
            try:
                with request.urlopen(req, timeout=self._timeout) as resp:  # noqa: S310
                    payload: dict[str, Any] = json.loads(resp.read().decode("utf-8"))
                metrics.inc("sentinel_llm_requests_total", labels={"status": "ok"})
                return LLMResponse(text=self._extract_text(payload))
            except (error.HTTPError, error.URLError, TimeoutError, OSError) as exc:
                last_exc = exc
                retryable = not isinstance(exc, error.HTTPError) or exc.code in {429, 500, 502, 503, 504}
                if not retryable or attempt >= self._max_retries:
                    break
                time.sleep(min(8.0, 0.5 * (2**attempt)))

        metrics.inc("sentinel_llm_requests_total", labels={"status": "error"})
        raise RuntimeError(f"LLM request failed: {sanitize_error_text(str(last_exc))}")

    def _build_url(self) -> str:
        endpoint = self._endpoint
        if "{model}" in endpoint:
            endpoint = endpoint.replace("{model}", self._model_id)
        return f"{endpoint}?{parse.urlencode({'key': self._api_key})}"

    def _extract_text(self, payload: dict[str, Any]) -> str:
        candidates = payload.get("candidates") or []
        if not candidates:
            return ""
        content = candidates[0].get("content", {})
        parts = content.get("parts", [])
        if not parts:
            return ""
        return parts[0].get("text", "")
