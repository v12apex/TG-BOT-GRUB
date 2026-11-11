"""Provider interface and explicit HTTP adapter for NSFW media classification.

Provider contract: POST JSON containing content_type and media_base64 with
Authorization: Bearer <key>. Return JSON {"is_nsfw": bool, "confidence": 0..1}.
No configured provider or invalid/uncertain response is always treated as unknown.
"""
from __future__ import annotations

import base64
from dataclasses import dataclass
from typing import Protocol

import httpx


@dataclass(frozen=True)
class Classification:
    is_nsfw: bool
    confidence: float


class MediaClassifier(Protocol):
    async def classify(self, content: bytes, content_type: str) -> Classification | None: ...


class HttpMediaClassifier:
    def __init__(self, endpoint: str, api_key: str, threshold: float = 0.90) -> None:
        self.endpoint = endpoint
        self.api_key = api_key
        self.threshold = threshold

    async def classify(self, content: bytes, content_type: str) -> Classification | None:
        if not self.endpoint or not self.api_key or not content:
            return None
        try:
            async with httpx.AsyncClient(timeout=45.0) as client:
                response = await client.post(self.endpoint,
                    headers={"Authorization": f"Bearer {self.api_key}"},
                    json={"content_type": content_type,
                          "media_base64": base64.b64encode(content).decode("ascii")})
                response.raise_for_status()
                payload = response.json()
            verdict, confidence = payload.get("is_nsfw"), payload.get("confidence")
            if not isinstance(verdict, bool) or isinstance(confidence, bool):
                return None
            confidence = float(confidence)
            if not 0 <= confidence <= 1:
                return None
            return Classification(verdict and confidence >= self.threshold, confidence)
        except (httpx.HTTPError, ValueError, TypeError, KeyError):
            return None
