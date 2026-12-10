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


_TIER1_VERBOSE_LIST_KEYS: frozenset[str] = frozenset(
    {
        "recent_entries",
        "recent_import_jobs",
        "account_details",
        "by_vendor",
        "by_customer",
        "by_product_service",
        "by_department",
    }
)
_TIER2_SECONDARY_LIST_KEYS: frozenset[str] = frozenset(
    {
        "by_category",
        "points",
        "history",
        "histogram",
        "top_error_codes",
        "customers",
        "vendors",
    }
)
_RECENT_TAIL_LIST_KEYS: frozenset[str] = frozenset({"trend", "history", "points"})


def _serialize_tool_result(result: ToolResult) -> str:
    return json.dumps(result.model_dump(mode="json"), ensure_ascii=False, separators=(",", ":"))


def _trim_strings(value: Any, max_str_len: int) -> tuple[Any, bool]:
    if isinstance(value, str):
        if len(value) > max_str_len:
            return value[: max(12, max_str_len - 3)] + "...", True
        return value, False
    if isinstance(value, list):
        changed = False
        out = []
        for item in value:
            c_item, c_chg = _trim_strings(item, max_str_len)
            out.append(c_item)
            changed = changed or c_chg
        return out, changed
    if isinstance(value, dict):
        changed = False
        out_d: dict[str, Any] = {}
        for k, v in value.items():
            c_val, c_chg = _trim_strings(v, max_str_len)
            out_d[k] = c_val
            changed = changed or c_chg
        return out_d, changed
    return value, False


def _compact_data_with_tiers(
    data: dict[str, Any],
    *,
    tool_name: str,
    tier1_cap: int | None,
    tier2_cap: int | None,
    tier3_cap: int | None,
    max_str_len: int,
) -> tuple[dict[str, Any], dict[str, dict[str, Any]], bool]:
    """
    Structure-preserving compaction that preserves all scalar financial fields
    (totals, currency, period, variances, assumptions) and trims lists by priority.
    """
    tier1_keys = set(_TIER1_VERBOSE_LIST_KEYS)
    if tool_name == "search_transactions":
        tier1_keys.add("items")

    out: dict[str, Any] = {}
    omitted_fields: dict[str, dict[str, Any]] = {}
    any_truncated = False

    for key, value in data.items():
        if key in ("truncated", "truncation_details"):
            continue
        if isinstance(value, list):
            orig_len = len(value)
            if key in tier1_keys:
                cap = tier1_cap
            elif key in _TIER2_SECONDARY_LIST_KEYS:
                cap = tier2_cap
            else:
                cap = tier3_cap

            if cap is not None and orig_len > cap:
                if key in _RECENT_TAIL_LIST_KEYS and cap > 0:
                    kept_raw = value[-cap:]
                    omitted_raw = value[:-cap]
                else:
                    kept_raw = value[:cap]
                    omitted_raw = value[cap:]
                kept_clean, _ = _trim_strings(kept_raw, max_str_len)
                out[key] = kept_clean
                info: dict[str, Any] = {
                    "kept": len(kept_clean),
                    "total": orig_len,
                    "omitted": orig_len - len(kept_clean),
                }
                if key in _RECENT_TAIL_LIST_KEYS:
                    omitted_periods = [
                        str(it["period"])
                        for it in omitted_raw
                        if isinstance(it, dict) and it.get("period")
                    ]
                    if omitted_periods:
                        info["omitted_periods"] = omitted_periods[:12]
                omitted_fields[key] = info
                any_truncated = True
            else:
                cleaned_list, str_trunc = _trim_strings(value, max_str_len)
                out[key] = cleaned_list
                any_truncated = any_truncated or str_trunc
        else:
            cleaned_val, str_trunc = _trim_strings(value, max_str_len)
            out[key] = cleaned_val
            any_truncated = any_truncated or str_trunc

    return out, omitted_fields, any_truncated


def _format_omitted_summary(omitted_fields: dict[str, dict[str, Any]], max_chars: int) -> str:
    if omitted_fields:
        parts = []
        for field_name, meta in omitted_fields.items():
            detail = f"{field_name} ({meta['omitted']} of {meta['total']} omitted)"
            if meta.get("omitted_periods"):
                detail += f" [periods: {', '.join(meta['omitted_periods'][:4])}]"
            parts.append(detail)
        return (
            f"INCOMPLETE OUTPUT: Compacted to stay within {max_chars} character limit; "
            f"omitted: {', '.join(parts)}. Summary totals and key metrics remain intact."
        )
    return (
        f"INCOMPLETE OUTPUT: Output text fields compacted to stay within {max_chars} character limit. "
        "Summary totals and key metrics remain intact."
    )


def _enforce_output_limit(result: ToolResult, max_chars: int) -> ToolResult:
    serialized = _serialize_tool_result(result)
    if len(serialized) <= max_chars:
        return result

    base_data = result.data if isinstance(result.data, dict) else {}
    base_summary = result.summary
    base_warnings = list(result.warnings)

    # Progressive compaction schedule: exhaust Tier 1 verbose detail lists (`recent_entries`,
    # transaction `items`, etc.) and Tier 2 secondary lists BEFORE touching Tier 3 primary
    # financial lists (`lines`, monthly `trend`, `forecasts`, `anomalies`, `channels`).
    schedules: tuple[tuple[int | None, int | None, int | None, int, bool], ...] = (
        (None, None, None, 160, False),
        (10, None, None, 150, False),
        (5, 10, None, 140, True),
        (3, 6, None, 120, True),
        (1, 6, None, 110, True),
        (0, 6, None, 100, True),
        (0, 3, None, 90, True),
        (0, 0, None, 80, True),
        (0, 0, 8, 80, True),
        (0, 0, 5, 75, True),
        (0, 0, 3, 70, True),
        (0, 0, 0, 60, True),
    )

    last_candidate = result
    for tier1_cap, tier2_cap, tier3_cap, str_cap, trim_evidence in schedules:
        compacted_data, omitted_fields, _ = _compact_data_with_tiers(
            base_data,
            tool_name=result.tool_name,
            tier1_cap=tier1_cap,
            tier2_cap=tier2_cap,
            tier3_cap=tier3_cap,
            max_str_len=str_cap,
        )
        msg = _format_omitted_summary(omitted_fields, max_chars)
        compacted_data["truncated"] = True
        compacted_data["truncation_details"] = {
            "max_chars": max_chars,
            "omitted_fields": omitted_fields,
            "message": msg,
        }

        compacted_summary = base_summary
        if len(compacted_summary) > 360:
            compacted_summary = compacted_summary[:357] + "..."

        evidence = result.evidence
        if trim_evidence and evidence:
            evidence = [
                ev.model_copy(update={"record_ids": ev.record_ids[:5]})
                for ev in evidence[:5]
            ]

        warnings = [w for w in base_warnings if "compacted to stay within" not in w.lower()]
        warnings.append(msg)

        candidate = result.model_copy(
            update={
                "summary": compacted_summary,
                "data": compacted_data,
                "evidence": evidence,
                "warnings": warnings,
            }
        )
        last_candidate = candidate
        if len(_serialize_tool_result(candidate)) <= max_chars:
            return candidate

    # Final ultra-compact fallback: preserve all scalar financial keys + explicit truncation marker
    scalar_data: dict[str, Any] = {}
    omitted_fields = {}
    for k, v in base_data.items():
        if k in ("truncated", "truncation_details"):
            continue
        if isinstance(v, list):
            omitted_fields[k] = {"kept": 0, "total": len(v), "omitted": len(v)}
            scalar_data[k] = []
        elif isinstance(v, dict):
            scalar_data[k] = {
                sk: (sv[:60] + "..." if isinstance(sv, str) and len(sv) > 60 else sv)
                for sk, sv in v.items()
                if not isinstance(sv, (list, dict))
            }
        elif isinstance(v, str) and len(v) > 80:
            scalar_data[k] = v[:77] + "..."
        else:
            scalar_data[k] = v
    msg = _format_omitted_summary(omitted_fields, max_chars)
    scalar_data["truncated"] = True
    scalar_data["truncation_details"] = {
        "max_chars": max_chars,
        "omitted_fields": omitted_fields,
        "message": msg,
    }
    slim_evidence = [
        ev.model_copy(update={"record_ids": []}) for ev in result.evidence[:2]
    ]
    return result.model_copy(
        update={
            "summary": base_summary[:240],
            "data": scalar_data,
            "evidence": slim_evidence,
            "warnings": base_warnings[:3] + [msg],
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
