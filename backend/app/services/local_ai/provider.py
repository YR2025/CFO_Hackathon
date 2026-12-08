"""
Local AI Provider Abstraction & Ollama Runtime Adapter.

Designed so Ollama can be replaced later (e.g., llama.cpp, vLLM, LM Studio)
without modifying the import engine or financial services.
"""
from __future__ import annotations

from abc import ABC, abstractmethod
import json
import re
import threading
import time
from typing import Any

import httpx

from app.services.local_ai.privacy import validate_local_ai_url
from app.services.local_ai.schemas import LocalAIModelInfo


class LocalAIUnavailableError(RuntimeError):
    """Raised when the local AI runtime cannot be reached."""


class LocalAITimeoutError(RuntimeError):
    """Raised when local AI inference exceeds the configured timeout."""


class LocalAIInvalidOutputError(ValueError):
    """Raised when the local LLM returns invalid or non-JSON output."""


class LocalAIBusyError(RuntimeError):
    """Raised when the local AI concurrency slot is already occupied."""


class LocalAIProvider(ABC):
    provider_name: str = "abstract"

    @abstractmethod
    def check_health(
        self,
        base_url: str,
        model_name: str,
        timeout_seconds: int = 5,
        deployment_mode: str = "local",
        allow_private_lan: bool = True,
    ) -> tuple[bool, bool, int | None, list[LocalAIModelInfo], str]:
        """Return (reachable, model_available, latency_ms, installed_models, message)."""

    @abstractmethod
    def generate_json(
        self,
        *,
        base_url: str,
        model_name: str,
        system_prompt: str,
        user_prompt: str,
        timeout_seconds: int,
        num_ctx: int,
        num_predict: int,
        keep_alive: str,
        deployment_mode: str = "local",
        allow_private_lan: bool = True,
    ) -> tuple[dict[str, Any], int]:
        """Execute structured JSON inference locally and return (parsed_json, elapsed_ms)."""


class OllamaProvider(LocalAIProvider):
    """
    HTTP adapter for local Ollama runtime (CPU or GPU).
    Enforces:
      - Strict local/private-LAN URL validation before every request
      - Conservative single-concurrency semaphore (default=1 for 8GB RAM dev)
      - Request timeout & idle model unloading via keep_alive
      - Strict JSON extraction & parsing
    """

    provider_name = "ollama"

    def __init__(self, max_concurrency: int = 1):
        self._semaphore = threading.BoundedSemaphore(max(1, int(max_concurrency)))

    def check_health(
        self,
        base_url: str,
        model_name: str,
        timeout_seconds: int = 5,
        deployment_mode: str = "local",
        allow_private_lan: bool = True,
    ) -> tuple[bool, bool, int | None, list[LocalAIModelInfo], str]:
        safe_url = validate_local_ai_url(base_url, deployment_mode=deployment_mode, allow_private_lan=allow_private_lan)
        t0 = time.perf_counter()
        try:
            with httpx.Client(timeout=min(timeout_seconds, 10)) as client:
                resp = client.get(f"{safe_url}/api/tags")
                resp.raise_for_status()
                payload = resp.json()
        except httpx.TimeoutException:
            return False, False, None, [], f"Local Ollama at {safe_url} timed out during health check."
        except httpx.HTTPError as exc:
            return False, False, None, [], f"Local Ollama at {safe_url} is unavailable ({exc.__class__.__name__})."
        except Exception as exc:
            return False, False, None, [], f"Failed to inspect local Ollama runtime: {exc}"

        latency_ms = int((time.perf_counter() - t0) * 1000)
        models: list[LocalAIModelInfo] = []
        raw_models = payload.get("models") if isinstance(payload, dict) else []
        for m in raw_models or []:
            if not isinstance(m, dict):
                continue
            details = m.get("details") if isinstance(m.get("details"), dict) else {}
            models.append(
                LocalAIModelInfo(
                    name=str(m.get("name", "")),
                    size_bytes=m.get("size"),
                    modified_at=m.get("modified_at"),
                    parameter_size=details.get("parameter_size"),
                    quantization_level=details.get("quantization_level"),
                )
            )

        target = model_name.strip().lower()
        installed_names = {m.name.strip().lower() for m in models}
        # Match exact tag or implicit ':latest'
        model_available = target in installed_names or f"{target}:latest" in installed_names or any(
            n.startswith(f"{target}:") for n in installed_names
        )
        if model_available:
            msg = f"Ollama is online ({latency_ms} ms) and configured model '{model_name}' is ready."
        else:
            msg = (
                f"Ollama is online ({latency_ms} ms), but configured model '{model_name}' is not installed. "
                f"Provision it locally via: ollama pull {model_name}"
            )
        return True, model_available, latency_ms, models, msg

    def generate_json(
        self,
        *,
        base_url: str,
        model_name: str,
        system_prompt: str,
        user_prompt: str,
        timeout_seconds: int,
        num_ctx: int,
        num_predict: int,
        keep_alive: str,
        deployment_mode: str = "local",
        allow_private_lan: bool = True,
    ) -> tuple[dict[str, Any], int]:
        safe_url = validate_local_ai_url(base_url, deployment_mode=deployment_mode, allow_private_lan=allow_private_lan)
        acquired = self._semaphore.acquire(timeout=min(5.0, float(timeout_seconds)))
        if not acquired:
            raise LocalAIBusyError(
                "Local AI inference is already running another request (max concurrency = 1 for memory safety). Please retry shortly."
            )

        t0 = time.perf_counter()
        try:
            body = {
                "model": model_name,
                "system": system_prompt,
                "prompt": user_prompt,
                "format": "json",
                "stream": False,
                "keep_alive": keep_alive,
                "options": {
                    "temperature": 0.0,
                    "num_ctx": num_ctx,
                    "num_predict": num_predict,
                },
            }
            with httpx.Client(timeout=float(timeout_seconds)) as client:
                resp = client.post(f"{safe_url}/api/generate", json=body)
                if resp.status_code == 404:
                    raise LocalAIUnavailableError(
                        f"Configured model '{model_name}' is not installed in Ollama. Provision it via 'ollama pull {model_name}'."
                    )
                resp.raise_for_status()
                raw_payload = resp.json()
        except httpx.TimeoutException as exc:
            raise LocalAITimeoutError(
                f"Local AI model '{model_name}' timed out after {timeout_seconds}s. Deterministic rules remain available."
            ) from exc
        except LocalAIUnavailableError:
            raise
        except httpx.HTTPError as exc:
            raise LocalAIUnavailableError(
                f"Unable to connect to local Ollama at {safe_url} ({exc.__class__.__name__})."
            ) from exc
        finally:
            self._semaphore.release()

        elapsed_ms = int((time.perf_counter() - t0) * 1000)
        if not isinstance(raw_payload, dict) or "response" not in raw_payload:
            raise LocalAIInvalidOutputError("Ollama returned an unexpected response envelope without 'response'.")

        raw_text = str(raw_payload.get("response", "")).strip()
        if not raw_text:
            raise LocalAIInvalidOutputError("Ollama returned an empty response.")

        parsed = _extract_json_object(raw_text)
        return parsed, elapsed_ms


def _extract_json_object(text: str) -> dict[str, Any]:
    """Strictly parse a JSON object from model text, stripping optional markdown fences."""
    cleaned = text.strip()
    if cleaned.startswith("```"):
        cleaned = re.sub(r"^```(?:json)?\s*", "", cleaned)
        cleaned = re.sub(r"\s*```$", "", cleaned)
    try:
        obj = json.loads(cleaned)
    except json.JSONDecodeError as exc:
        # Attempt single outermost brace extraction if extra commentary wrapped valid JSON
        start = cleaned.find("{")
        end = cleaned.rfind("}")
        if start != -1 and end != -1 and end > start:
            try:
                obj = json.loads(cleaned[start : end + 1])
            except json.JSONDecodeError:
                raise LocalAIInvalidOutputError(f"Model returned invalid JSON: {exc}") from exc
        else:
            raise LocalAIInvalidOutputError(f"Model returned invalid JSON: {exc}") from exc

    if not isinstance(obj, dict):
        raise LocalAIInvalidOutputError("Model JSON output must be a JSON object.")
    return obj
