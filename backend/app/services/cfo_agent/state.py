"""In-memory execution state & progress callback manager for CFO Agent runs."""
from __future__ import annotations

from datetime import datetime, timezone
import json
import time
from typing import Any

from app.services.cfo_agent.contracts import (
    AgentRunState,
    CancelChecker,
    CFOAgentRunCreateRequest,
    PeriodWindow,
    PlanStep,
    ProgressCallback,
    ProgressEvent,
    RunResult,
    ToolCallRecord,
    ToolResult,
)


def _truncate_payload(payload: dict[str, Any], max_chars: int) -> dict[str, Any]:
    """Keep persisted/forwarded tool payloads within safe memory/token ceilings."""
    try:
        raw = json.dumps(payload, default=str, ensure_ascii=False)
    except Exception:
        return {"truncated": True}
    if len(raw) <= max_chars:
        return payload
    trimmed: dict[str, Any] = {}
    for key, value in payload.items():
        if isinstance(value, list) and len(value) > 10:
            trimmed[key] = value[:10]
            trimmed[f"{key}_truncated_count"] = len(value) - 10
        else:
            trimmed[key] = value
    try:
        if len(json.dumps(trimmed, default=str, ensure_ascii=False)) <= max_chars:
            return trimmed
    except Exception:
        pass
    return {"summary_truncated": raw[: max(200, max_chars - 32)] + "..."}


class RuntimeStateManager:
    """Tracks steps, evidence IDs (E1..En), budgets, cancellation, and progress callbacks."""

    def __init__(
        self,
        request: CFOAgentRunCreateRequest,
        previous_period: PeriodWindow | None,
        *,
        max_steps: int = 6,
        max_tool_calls: int = 10,
        run_timeout_seconds: int = 120,
        tool_output_max_chars: int = 4000,
        on_progress: ProgressCallback | None = None,
        should_cancel: CancelChecker | None = None,
    ) -> None:
        self.state = AgentRunState(
            objective=request.objective,
            currency=request.currency,
            period=PeriodWindow(start_date=request.start_date, end_date=request.end_date),
            previous_period=previous_period,
            decision=request.decision,
            demo_plant_wrong_number=request.demo_plant_wrong_number,
            status="running",
            max_steps=max_steps,
            max_tool_calls=max_tool_calls,
        )
        self.run_timeout_seconds = max(5, int(run_timeout_seconds))
        self.tool_output_max_chars = max(500, int(tool_output_max_chars))
        self._on_progress = on_progress
        self._should_cancel = should_cancel
        self._t0 = time.perf_counter()
        self.evidence_map: dict[str, ToolCallRecord] = {}
        self.tool_results_by_id: dict[str, ToolResult] = {}

    def elapsed_ms(self) -> int:
        return max(0, int((time.perf_counter() - self._t0) * 1000))

    def is_timed_out(self) -> bool:
        return (time.perf_counter() - self._t0) >= float(self.run_timeout_seconds)

    def is_cancelled(self) -> bool:
        if self._should_cancel is None:
            return False
        try:
            return bool(self._should_cancel())
        except Exception:
            return False

    def can_take_step(self) -> bool:
        return self.state.step_count < self.state.max_steps

    def can_call_tool(self) -> bool:
        return self.state.tool_call_count < self.state.max_tool_calls

    def emit(self, event: ProgressEvent) -> None:
        if self._on_progress is None:
            return
        try:
            self._on_progress(event.model_dump(mode="json"))
        except Exception:
            # Progress callback failures must never crash financial execution.
            pass

    def register_plan(self, steps: list[PlanStep]) -> None:
        self.state.steps = steps
        self.emit(
            ProgressEvent(
                event_type="run_started",
                status="running",
                step_index=0,
                message=f"Initialized investigation plan with {len(steps)} steps.",
            )
        )

    def _get_or_create_step(self, step_index: int, title: str, rationale: str | None = None) -> PlanStep:
        for step in self.state.steps:
            if step.step_index == step_index:
                return step
        step = PlanStep(step_index=step_index, title=title, rationale=rationale)
        self.state.steps.append(step)
        return step

    def start_step(self, step_index: int, title: str, rationale: str | None = None) -> PlanStep:
        step = self._get_or_create_step(step_index, title, rationale)
        step.status = "running"
        step.started_at = datetime.now(timezone.utc)
        self.state.step_count += 1
        self.emit(
            ProgressEvent(
                event_type="step_started",
                status="running",
                step_index=step.step_index,
                step_title=step.title,
                step_status="running",
                message=step.rationale or step.title,
            )
        )
        return step

    def complete_step(self, step_index: int, message: str = "") -> None:
        for step in self.state.steps:
            if step.step_index == step_index:
                step.status = "completed"
                step.completed_at = datetime.now(timezone.utc)
                self.emit(
                    ProgressEvent(
                        event_type="step_completed",
                        status="running",
                        step_index=step.step_index,
                        step_title=step.title,
                        step_status="completed",
                        message=message or f"Completed {step.title}",
                    )
                )
                return

    def fail_step(self, step_index: int, message: str) -> None:
        for step in self.state.steps:
            if step.step_index == step_index:
                step.status = "failed"
                step.completed_at = datetime.now(timezone.utc)
                self.emit(
                    ProgressEvent(
                        event_type="step_failed",
                        status="running",
                        step_index=step.step_index,
                        step_title=step.title,
                        step_status="failed",
                        message=message,
                    )
                )
                return

    def record_tool_call(
        self,
        *,
        step_index: int,
        tool_name: str,
        input_payload: dict[str, Any],
        result: ToolResult,
        elapsed_ms: int,
    ) -> ToolCallRecord:
        self.state.tool_call_count += 1
        eid = f"E{self.state.tool_call_count}"
        safe_output = _truncate_payload(result.data, self.tool_output_max_chars)
        record = ToolCallRecord(
            evidence_id=eid,
            step_index=step_index,
            tool_name=tool_name,
            input_payload={k: str(v) if not isinstance(v, (int, float, bool, str, list, dict, type(None))) else v for k, v in input_payload.items()},
            output_summary=result.summary,
            output_payload=safe_output,
            ok=result.ok,
            error_code=result.error_code,
            error_message=result.error_message,
            elapsed_ms=max(0, int(elapsed_ms)),
            evidence=result.evidence,
            warnings=result.warnings,
        )
        self.state.tool_calls.append(record)
        self.evidence_map[eid] = record
        self.tool_results_by_id[eid] = result
        for w in result.warnings:
            if w and w not in self.state.warnings:
                self.state.warnings.append(w)

        self.emit(
            ProgressEvent(
                event_type="tool_called",
                status="running",
                step_index=step_index,
                tool_call=record,
                message=f"[{eid}] {tool_name} -> {'ok' if result.ok else result.error_code}",
            )
        )
        return record

    def add_warning(self, message: str) -> None:
        if message and message not in self.state.warnings:
            self.state.warnings.append(message)

    def mark_cancelled(self) -> RunResult:
        self.state.status = "cancelled"
        for step in self.state.steps:
            if step.status in ("pending", "running"):
                step.status = "skipped"
        self.add_warning("Run cancelled upon user request.")
        self.emit(
            ProgressEvent(
                event_type="run_cancelled",
                status="cancelled",
                step_index=self.state.step_count,
                message="Run cancelled safely.",
            )
        )
        return self.to_run_result()

    def mark_failed(self, error_message: str) -> RunResult:
        self.state.status = "failed"
        self.state.error_message = error_message
        self.emit(
            ProgressEvent(
                event_type="run_failed",
                status="failed",
                step_index=self.state.step_count,
                message=error_message,
            )
        )
        return self.to_run_result()

    def mark_completed(self) -> RunResult:
        self.state.status = "completed"
        self.emit(
            ProgressEvent(
                event_type="run_completed",
                status="completed",
                step_index=self.state.step_count,
                message="CFO Agent run completed.",
            )
        )
        return self.to_run_result()

    def to_run_result(self) -> RunResult:
        status: str = self.state.status
        if status not in ("completed", "failed", "cancelled"):
            status = "completed"
        return RunResult(
            status=status,  # type: ignore[arg-type]
            execution_mode=self.state.execution_mode,
            model_name=self.state.model_name,
            currency=self.state.currency,
            period=self.state.period,
            previous_period=self.state.previous_period,
            executive_summary=self.state.executive_summary,
            steps=self.state.steps,
            tool_calls=self.state.tool_calls,
            waterfall=self.state.waterfall,
            findings=self.state.findings,
            recommendations=self.state.recommendations,
            agents=self.state.agents,
            verifier_events=self.state.verifier_events,
            memo=self.state.memo,
            insights=self.state.insights,
            warnings=self.state.warnings,
            error_message=self.state.error_message,
            elapsed_ms=self.elapsed_ms(),
        )
