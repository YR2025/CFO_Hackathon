"""
SmartLedger Autonomous CFO Agent — Deterministic Financial Tool Registry (Person 2).

Implements `ToolRegistryProtocol` from frozen `contracts.py` v1.1:
- Registers ONLY explicitly allowed canonical tools in `TOOL_NAMES`.
- Validates every call with Pydantic v2 (`extra="forbid"`).
- Rejects `company_id` in LLM/caller arguments; always injects `db` and `TenantContext`.
- Rejects unknown tool names with `error_code="unknown_tool"`.
- Catches all unexpected exceptions and returns structured `ToolResult(ok=False, ...)`.
- Enforces compact JSON output size limits.
"""
from __future__ import annotations

import json
import logging
from dataclasses import dataclass
from typing import Any, Callable, TypeVar

from pydantic import BaseModel, ValidationError
from sqlalchemy.orm import Session

from app.api.deps import TenantContext
from app.services.cfo_agent.contracts import (
    SCENARIO_TOOL_ALIASES,
    TOOL_NAMES,
    TOOL_NAMES_SET,
    ToolResult,
)

logger = logging.getLogger(__name__)

TArgs = TypeVar("TArgs", bound=BaseModel)
ToolHandler = Callable[[Session, TenantContext, Any], ToolResult]

DEFAULT_MAX_OUTPUT_CHARS = 12_000


def _resolve_max_output_chars(explicit: int | None) -> int:
    if explicit is not None and explicit > 0:
        return explicit
    try:
        from app.core.config import get_settings

        configured = getattr(get_settings(), "cfo_agent_tool_output_max_chars", None)
        if isinstance(configured, int) and configured >= 1024:
            return configured
    except Exception:
        pass
    return DEFAULT_MAX_OUTPUT_CHARS


def _format_validation_error(exc: ValidationError) -> str:
    parts: list[str] = []
    for err in exc.errors()[:5]:
        loc = ".".join(str(p) for p in err.get("loc", ()))
        msg = str(err.get("msg", "invalid value"))
        parts.append(f"{loc}: {msg}" if loc else msg)
    return "; ".join(parts) or "Invalid tool arguments."


def _compact_value(value: Any, max_list_items: int, max_str_len: int) -> tuple[Any, bool]:
    truncated = False
    if isinstance(value, str):
        if len(value) > max_str_len:
            return value[: max_str_len - 3] + "...", True
        return value, False
    if isinstance(value, list):
        items = value
        if len(items) > max_list_items:
            items = items[:max_list_items]
            truncated = True
        out_list = []
        for item in items:
            c_item, c_trunc = _compact_value(item, max_list_items, max_str_len)
            out_list.append(c_item)
            truncated = truncated or c_trunc
        return out_list, truncated
    if isinstance(value, dict):
        out_dict: dict[str, Any] = {}
        for k, v in value.items():
            c_val, c_trunc = _compact_value(v, max_list_items, max_str_len)
            out_dict[k] = c_val
            truncated = truncated or c_trunc
        return out_dict, truncated
    return value, False


def _enforce_output_limit(result: ToolResult, max_chars: int) -> ToolResult:
    serialized = json.dumps(result.model_dump(mode="json"), ensure_ascii=False, separators=(",", ":"))
    if len(serialized) <= max_chars:
        return result

    compacted_data = result.data
    compacted_summary = result.summary
    truncated = False
    for list_cap, str_cap in ((10, 300), (5, 180), (3, 120)):
        compacted_data, was_trunc = _compact_value(compacted_data, list_cap, str_cap)
        truncated = truncated or was_trunc
        if len(compacted_summary) > 400:
            compacted_summary = compacted_summary[:397] + "..."
            truncated = True
        candidate = result.model_copy(
            update={
                "summary": compacted_summary,
                "data": compacted_data,
                "warnings": list(result.warnings)
                + (
                    [f"Output compacted to stay within {max_chars} character limit."]
                    if truncated
                    else []
                ),
            }
        )
        serialized = json.dumps(candidate.model_dump(mode="json"), ensure_ascii=False, separators=(",", ":"))
        if len(serialized) <= max_chars:
            return candidate

    # Final fallback: drop verbose evidence record_ids if still over budget
    slim_evidence = [
        ev.model_copy(update={"record_ids": ev.record_ids[:5]}) for ev in result.evidence[:5]
    ]
    return result.model_copy(
        update={
            "summary": compacted_summary[:300],
            "data": compacted_data if isinstance(compacted_data, dict) else {},
            "evidence": slim_evidence,
            "warnings": list(result.warnings)
            + [f"Output compacted to stay within {max_chars} character limit."],
        }
    )


@dataclass(frozen=True)
class RegisteredTool:
    """Immutable metadata and handler binding for one registered tool."""

    name: str
    description: str
    input_schema: type[BaseModel]
    handler: ToolHandler


class ToolRegistry:
    """
    Deterministic, read-only Financial & Operations-Research Tool Registry.

    Satisfies `ToolRegistryProtocol` (`list()` and `execute_tool(db, ctx, name, raw_args)`).
    """

    def __init__(self, *, max_output_chars: int | None = None) -> None:
        self._tools: dict[str, RegisteredTool] = {}
        self._max_output_chars = _resolve_max_output_chars(max_output_chars)

    @property
    def names(self) -> tuple[str, ...]:
        """Return registered tool names ordered canonically by `TOOL_NAMES`."""
        return tuple(name for name in TOOL_NAMES if name in self._tools)

    def has(self, name: str) -> bool:
        return name in self._tools

    def register(
        self,
        name: str,
        description: str,
        input_schema: type[BaseModel],
        handler: ToolHandler,
    ) -> None:
        """Register an explicitly allowed canonical tool from `TOOL_NAMES`."""
        if name not in TOOL_NAMES_SET:
            raise ValueError(
                f"Tool '{name}' is not in frozen TOOL_NAMES. Only canonical tools may be registered."
            )
        if name in self._tools:
            raise ValueError(f"Tool '{name}' is already registered.")
        if "company_id" in input_schema.model_fields:
            raise ValueError(
                f"Security violation: schema for '{name}' must not declare a company_id field."
            )
        extra_policy = input_schema.model_config.get("extra")
        if extra_policy != "forbid":
            raise ValueError(
                f"Security violation: schema for '{name}' must configure extra='forbid'."
            )
        self._tools[name] = RegisteredTool(
            name=name,
            description=description.strip(),
            input_schema=input_schema,
            handler=handler,
        )

    def list(self) -> list[dict[str, Any]]:
        """List registered tools and their JSON schemas (backs `GET /api/v1/cfo-agent/tools`)."""
        return [
            {
                "name": self._tools[name].name,
                "description": self._tools[name].description,
                "parameters": self._tools[name].input_schema.model_json_schema(),
            }
            for name in self.names
        ]

    def execute_tool(
        self,
        db: Session | None,
        ctx: TenantContext,
        name: str,
        raw_args: dict[str, Any] | None,
    ) -> ToolResult:
        """
        Validate arguments, inject backend `db` and `TenantContext`, invoke handler,
        and return a compact, validated `ToolResult` without leaking raw exceptions.
        """
        tool_name = str(name or "").strip()

        if tool_name not in self._tools:
            return ToolResult(
                tool_name=tool_name or "unknown",
                ok=False,
                error_code="unknown_tool",
                error_message=f"Tool '{tool_name}' is not registered in ToolRegistry.",
            )

        if raw_args is None:
            args_dict: dict[str, Any] = {}
        elif isinstance(raw_args, dict):
            args_dict = raw_args
        else:
            return ToolResult(
                tool_name=tool_name,
                ok=False,
                error_code="invalid_args",
                error_message="Tool arguments must be a JSON object.",
            )

        # Defense-in-depth: explicitly block any attempt to inject tenant scope from caller/LLM.
        if "company_id" in args_dict:
            return ToolResult(
                tool_name=tool_name,
                ok=False,
                error_code="invalid_args",
                error_message="company_id is injected from TenantContext and must not be supplied in arguments.",
            )

        if ctx is None or getattr(ctx, "company", None) is None:
            return ToolResult(
                tool_name=tool_name,
                ok=False,
                error_code="missing_tenant_context",
                error_message="Valid TenantContext is required to execute financial tools.",
            )

        entry = self._tools[tool_name]
        try:
            validated_args = entry.input_schema.model_validate(args_dict)
        except ValidationError as exc:
            return ToolResult(
                tool_name=tool_name,
                ok=False,
                error_code="invalid_args",
                error_message=_format_validation_error(exc),
            )

        try:
            result = entry.handler(db, ctx, validated_args)  # type: ignore[arg-type]
        except Exception:
            logger.exception(
                "CFO Agent tool '%s' raised an unexpected error for company_id=%s",
                tool_name,
                getattr(ctx.company, "id", None),
            )
            return ToolResult(
                tool_name=tool_name,
                ok=False,
                error_code="tool_execution_error",
                error_message=f"Tool '{tool_name}' failed to execute safely.",
            )

        if not isinstance(result, ToolResult):
            logger.error("CFO Agent tool '%s' returned invalid type %s", tool_name, type(result).__name__)
            return ToolResult(
                tool_name=tool_name,
                ok=False,
                error_code="tool_execution_error",
                error_message=f"Tool '{tool_name}' returned an invalid response envelope.",
            )

        return _enforce_output_limit(result, self._max_output_chars)


def resolve_scenario_tool_name(slug_or_name: str) -> str | None:
    """
    Map Scenario Lab URL slugs (`lp`, `spc`, `roi`) and canonical names to canonical `TOOL_NAMES`.
    Used by P3's `POST /api/v1/cfo-agent/scenarios/{type}` per Master Guide Section 8.2 Conflict #1.
    """
    cleaned = str(slug_or_name or "").strip().lower()
    return SCENARIO_TOOL_ALIASES.get(cleaned)


def build_default_tool_registry(*, max_output_chars: int | None = None) -> ToolRegistry:
    """Create a fresh `ToolRegistry` populated with all implemented P2 deterministic tools."""
    from app.services.cfo_agent.tools import register_all_tools

    registry = ToolRegistry(max_output_chars=max_output_chars)
    register_all_tools(registry)
    return registry


default_tool_registry: ToolRegistry = build_default_tool_registry()


def get_tool_registry() -> ToolRegistry:
    """Return the singleton default financial ToolRegistry (discovered by P1 runtime & P3 API)."""
    return default_tool_registry


def get_default_tool_registry() -> ToolRegistry:
    """Alias for `get_tool_registry()` for consumer ergonomics."""
    return default_tool_registry


__all__ = [
    "RegisteredTool",
    "ToolHandler",
    "ToolRegistry",
    "SCENARIO_TOOL_ALIASES",
    "resolve_scenario_tool_name",
    "build_default_tool_registry",
    "default_tool_registry",
    "get_tool_registry",
    "get_default_tool_registry",
]
