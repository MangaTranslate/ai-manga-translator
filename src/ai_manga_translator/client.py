"""Zero-dependency sync and async client for MangaTranslate API v3."""

from __future__ import annotations

import asyncio
import json
import os
import urllib.error
import urllib.parse
import urllib.request
from collections.abc import Callable, Mapping
from dataclasses import dataclass
from typing import Any

DEFAULT_API_BASE_URL = "https://www.mangatranslate.com/api/v3"
MAX_RESPONSE_BYTES = 10 * 1024 * 1024  # 10 MiB hard cap

TransportFn = Callable[[str, str, dict[str, str], bytes | None, float], tuple[int, bytes]]


class MangaTranslateError(RuntimeError):
    """Error raised when MangaTranslate API returns a non-2xx or invalid response."""

    def __init__(self, message: str, *, status: int | None = None, body: Any = None) -> None:
        super().__init__(message)
        self.status = status
        self.body = body


def _validate_http_url(url: str) -> str:
    parsed = urllib.parse.urlsplit(url)
    if parsed.scheme not in {"http", "https"} or not parsed.netloc:
        raise ValueError(f"Only http:// and https:// URLs are permitted, got {url!r}")
    return url


def _read_bounded(stream: Any, max_bytes: int = MAX_RESPONSE_BYTES) -> bytes:
    data = stream.read(max_bytes + 1)
    if len(data) > max_bytes:
        raise MangaTranslateError(f"Response body exceeded maximum allowed size ({max_bytes} bytes)")
    return bytes(data)


def _default_urllib_transport(
    method: str, url: str, headers: dict[str, str], body: bytes | None, timeout: float
) -> tuple[int, bytes]:
    _validate_http_url(url)
    req = urllib.request.Request(url, data=body, headers=headers, method=method)
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            return int(resp.status), _read_bounded(resp)
    except urllib.error.HTTPError as exc:
        return int(exc.code), _read_bounded(exc)


@dataclass
class MangaTranslateClient:
    """Synchronous client for MangaTranslate REST API v3."""

    api_key: str = ""
    base_url: str = DEFAULT_API_BASE_URL
    timeout: float = 30.0
    max_response_bytes: int = MAX_RESPONSE_BYTES
    transport: TransportFn | None = None

    def __post_init__(self) -> None:
        if not self.api_key:
            self.api_key = os.environ.get("MANGA_API_KEY", "")
        self.base_url = _validate_http_url(self.base_url).rstrip("/")
        if self.timeout <= 0:
            raise ValueError("timeout must be positive")
        if self.max_response_bytes <= 0:
            raise ValueError("max_response_bytes must be positive")

    def build_translation_payload(
        self,
        *,
        target_lang: str,
        image_url: str | None = None,
        image_base64: str | None = None,
        source_lang: str = "auto",
        ocr_engine: str = "manga",
        direction: str = "rtl",
        glossary: Mapping[str, str] | None = None,
    ) -> dict[str, Any]:
        if not target_lang:
            raise ValueError("target_lang is required")
        if not image_url and not image_base64:
            raise ValueError("Provide either image_url or image_base64")
        if image_url:
            _validate_http_url(image_url)
        payload: dict[str, Any] = {
            "source_lang": source_lang,
            "target_lang": target_lang,
            "ocr_engine": ocr_engine,
            "reading_direction": direction,
        }
        if image_url:
            payload["image_url"] = image_url
        if image_base64:
            payload["image_base64"] = image_base64
        if glossary:
            payload["glossary"] = dict(glossary)
        return payload

    def _request(self, method: str, path: str, body: dict[str, Any] | None = None) -> Any:
        headers = {"Accept": "application/json"}
        if self.api_key:
            headers["Authorization"] = f"Bearer {self.api_key}"
        raw_body: bytes | None = None
        if body is not None:
            headers["Content-Type"] = "application/json"
            raw_body = json.dumps(body, ensure_ascii=False).encode("utf-8")

        url = _validate_http_url(f"{self.base_url}{path}")
        fn = self.transport or _default_urllib_transport
        status, raw = fn(method, url, headers, raw_body, self.timeout)
        if len(raw) > self.max_response_bytes:
            raise MangaTranslateError(
                f"Response body exceeded maximum allowed size ({self.max_response_bytes} bytes)",
                status=status,
            )
        parsed: Any = None
        if raw:
            try:
                parsed = json.loads(raw.decode("utf-8"))
            except Exception:
                parsed = {"raw": raw.decode("utf-8", errors="replace")}
        if status < 200 or status >= 300:
            raise MangaTranslateError(
                f"MangaTranslate API request failed ({status}) on {method} {path}",
                status=status,
                body=parsed,
            )
        return parsed

    def submit_translation(self, **kwargs: Any) -> Any:
        payload = self.build_translation_payload(**kwargs)
        return self._request("POST", "/translate", body=payload)

    def get_task_status(self, task_id: str) -> Any:
        if not task_id:
            raise ValueError("task_id must be non-empty")
        return self._request("GET", f"/tasks/{urllib.parse.quote(task_id, safe='')}")


class AsyncMangaTranslateClient:
    """Asyncio wrapper around MangaTranslateClient (zero external dependencies)."""

    def __init__(
        self,
        api_key: str = "",
        base_url: str = DEFAULT_API_BASE_URL,
        timeout: float = 30.0,
        max_response_bytes: int = MAX_RESPONSE_BYTES,
        transport: TransportFn | None = None,
    ) -> None:
        self._sync = MangaTranslateClient(
            api_key=api_key,
            base_url=base_url,
            timeout=timeout,
            max_response_bytes=max_response_bytes,
            transport=transport,
        )

    def build_translation_payload(self, **kwargs: Any) -> dict[str, Any]:
        return self._sync.build_translation_payload(**kwargs)

    async def submit_translation(self, **kwargs: Any) -> Any:
        return await asyncio.to_thread(self._sync.submit_translation, **kwargs)

    async def get_task_status(self, task_id: str) -> Any:
        return await asyncio.to_thread(self._sync.get_task_status, task_id)
