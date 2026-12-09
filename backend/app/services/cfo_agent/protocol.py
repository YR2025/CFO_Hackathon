"""Strict JSON protocol validation and bounded single-retry LLM helper."""
from __future__ import annotations

from typing import Any, TypeVar

from pydantic import BaseModel, ValidationError
from sqlalchemy.orm import Session

from app.services.cfo_agent.contracts import TOOL_NAMES_SET, AgentActionEnvelope
from app.services.local_ai.privacy import LocalPrivacyViolationError
from app.services.local_ai.provider import (
    LocalAIBusyError,
    LocalAIInvalidOutputError,
    LocalAITimeoutError,
    LocalAIUnavailableError,
)
from app.services.local_ai.service import LocalAIService

ModelT = TypeVar("ModelT", bound=BaseModel)


class ProtocolFallbackRequired(RuntimeError):
    """Raised when local AI cannot produce valid structured JSON and fallback must be used."""


def validate_action_envelope(raw: dict[str, Any]) -> AgentActionEnvelope:
    """Validate LLM Phase B output strictly against AgentActionEnvelope and TOOL_NAMES."""
    env = AgentActionEnvelope.model_validate(raw)
    if env.action == "call_tool":
        if env.tool_name not in TOOL_NAMES_SET:
            raise ValueError(f"Unregistered tool_name '{env.tool_name}'. Allowed tools only.")
    return env


def invoke_local_llm_structured(
    *,
    ai_service: LocalAIService,
    db: Session | None,
    company_id: Any | None,
    system_prompt: str,
    user_prompt: str,
    response_model: type[ModelT],
    timeout_seconds: int = 30,
) -> tuple[ModelT, int, str]:
    """
    Invoke strictly-local Ollama structured JSON inference with at most ONE retry
    on invalid JSON / schema mismatch. Any runtime unavailability, timeout, busy slot,
    privacy violation, or double schema failure raises ProtocolFallbackRequired.
    """
    last_error: str | None = None
    total_elapsed = 0
    model_name = ""

    for attempt in range(2):
        prompt = user_prompt
        if attempt == 1 and last_error:
            prompt = (
                f"{user_prompt}\n\n"
                f"CORRECTION: Previous output failed JSON validation ({last_error}). "
                "Return ONLY a single valid JSON object matching required_json_schema."
            )
        try:
            raw_json, elapsed_ms, model_name = ai_service.generate_structured_json(
                db=db,
                company_id=company_id,
                system_prompt=system_prompt,
                user_prompt=prompt,
                timeout_seconds=timeout_seconds,
            )
            total_elapsed += elapsed_ms
        except (
            LocalAIUnavailableError,
            LocalAITimeoutError,
            LocalAIBusyError,
            LocalPrivacyViolationError,
        ) as exc:
            raise ProtocolFallbackRequired(str(exc)) from exc
        except LocalAIInvalidOutputError as exc:
            last_error = str(exc)
            continue
        except Exception as exc:
            raise ProtocolFallbackRequired(f"Local AI call failed: {exc}") from exc

        try:
            if response_model is AgentActionEnvelope:
                parsed: Any = validate_action_envelope(raw_json)
            else:
                parsed = response_model.model_validate(raw_json)
            return parsed, total_elapsed, model_name
        except (ValidationError, ValueError) as exc:
            last_error = str(exc)
            continue

    raise ProtocolFallbackRequired(f"Local LLM returned invalid structured output after retry: {last_error}")
