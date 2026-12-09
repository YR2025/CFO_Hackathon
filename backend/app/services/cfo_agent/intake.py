"""
Optional read-only wrapper over SmartLedger's existing Flexible Import Engine.

Per Master Guide Section 8.2 (Conflict #6), this is an optional internal helper
that never mutates import_engine behavior or ledger data.
"""
from __future__ import annotations

from pathlib import Path
from typing import Any

from app.services.cfo_agent.contracts import ToolEvidence, ToolResult
from app.services.import_engine.inspector import inspect_file_intelligently
from app.services.import_engine.mapper import compute_column_mapping_suggestions


def inspect_import_file_readonly(
    *,
    file_path: Path,
    file_type: str,
    sheet_name: str | None = None,
    dataset_type: str | None = None,
) -> ToolResult:
    """Inspect an uploaded CSV/XLSX file read-only and return a structured ToolResult summary."""
    try:
        report, headers, _sample_rows = inspect_file_intelligently(
            file_path=file_path,
            file_type=file_type,
            sheet_name=sheet_name,
        )
        chosen_type = dataset_type or (
            report.dataset_suggestions[0].dataset_type if report.dataset_suggestions else "transactions"
        )
        suggested_map, suggestions, needs_confirm = compute_column_mapping_suggestions(
            columns=headers,
            dataset_type=chosen_type,
            profiles=report.column_profiles,
        )
        data: dict[str, Any] = {
            "dataset_type": chosen_type,
            "total_rows_detected": report.total_rows_detected,
            "empty_rows_detected": report.empty_rows_detected,
            "duplicate_headers": report.duplicate_headers,
            "detected_currencies": report.detected_currencies,
            "date_format_ambiguous": report.date_format_ambiguous,
            "requires_mapping_confirmation": needs_confirm,
            "suggested_mapping": suggested_map,
            "headers_count": len(headers),
            "mapped_fields_count": len(suggested_map),
        }
        return ToolResult(
            tool_name="inspect_data_quality",
            ok=True,
            currency=report.detected_currencies[0] if len(report.detected_currencies) == 1 else None,
            summary=(
                f"Read-only intake inspection ({chosen_type}): {report.total_rows_detected} rows, "
                f"{len(headers)} columns, {len(report.duplicate_headers)} duplicate headers."
            ),
            data=data,
            evidence=[
                ToolEvidence(
                    source_type="import_intake_readonly",
                    label=f"Import File Inspection ({file_path.name})",
                    metrics={
                        "total_rows_detected": report.total_rows_detected,
                        "empty_rows_detected": report.empty_rows_detected,
                        "duplicate_headers_count": len(report.duplicate_headers),
                        "mapped_fields_count": len(suggestions),
                    },
                )
            ],
            warnings=(
                ["Date format appears ambiguous; explicit date format confirmation required."]
                if report.date_format_ambiguous
                else []
            ),
        )
    except Exception as exc:
        return ToolResult(
            tool_name="inspect_data_quality",
            ok=False,
            error_code="intake_inspection_error",
            error_message=f"Read-only intake inspection failed: {exc}",
        )
