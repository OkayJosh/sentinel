from __future__ import annotations

import json
from dataclasses import dataclass
from typing import Any
from urllib import parse, request

from app.config import settings


@dataclass(frozen=True)
class LLMResponse:
    text: str


class GoogleWorkspaceLLMClient:
    def __init__(
        self,
        api_key: str | None = None,
        endpoint: str | None = None,
        model_id: str | None = None,
        thinking_budget: int | None = None,
    ) -> None:
        self._api_key = api_key or settings.google_ai_workspace_api_key
        self._endpoint = endpoint or settings.google_ai_workspace_endpoint
        self._model_id = model_id or settings.google_ai_model_id
        self._thinking_budget = thinking_budget if thinking_budget is not None else settings.google_ai_thinking_budget

    def generate(self, prompt: str) -> LLMResponse:
        if not self._api_key:
            raise RuntimeError("GOOGLE_AI_WORKSPACE_API_KEY is not configured")

        url = self._build_url()
        body = {
            "contents": [
                {
                    "parts": [
                        {"text": prompt}
                    ]
                }
            ]
        }
        if self._thinking_budget is not None:
            body["generationConfig"] = {
                "thinkingConfig": {
                    "thinkingBudget": self._thinking_budget,
                }
            }
        data = json.dumps(body).encode("utf-8")
        req = request.Request(url, data=data, method="POST")
        req.add_header("Content-Type", "application/json")

        with request.urlopen(req, timeout=15) as resp:  # noqa: S310
            payload: dict[str, Any] = json.loads(resp.read().decode("utf-8"))
        text = self._extract_text(payload)
        return LLMResponse(text=text)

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
