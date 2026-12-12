"""
SmartLedger CFO Agent — Financial & Operations-Research Tool Registration Package.

Registers all 21 canonical P2 read-only tools matching frozen `contracts.TOOL_NAMES`.
"""
from __future__ import annotations

from app.services.cfo_agent.tool_registry import ToolRegistry
from app.services.cfo_agent.tools.cashflow_budget_tools import register_cashflow_budget_tools
from app.services.cfo_agent.tools.change_drivers_tools import register_change_drivers_tools
from app.services.cfo_agent.tools.marketing_response_tools import register_marketing_response_tools
from app.services.cfo_agent.tools.dimensions_and_quality_tools import (
    register_dimensions_and_quality_tools,
)
from app.services.cfo_agent.tools.overview_tools import register_overview_tools
from app.services.cfo_agent.tools.pnl_and_comparison_tools import register_pnl_and_comparison_tools
from app.services.cfo_agent.tools.revenue_expense_tools import register_revenue_expense_tools
from app.services.cfo_agent.tools.scenario_tools import register_scenario_tools
from app.services.cfo_agent.tools.stats_tools import register_stats_tools
from app.services.cfo_agent.tools.transaction_tools import register_transaction_tools
from app.services.cfo_agent.tools.waterfall_tools import register_waterfall_tools


def register_all_tools(registry: ToolRegistry) -> None:
    """Register all 21 canonical financial and OR/statistical tools on `registry`."""
    register_overview_tools(registry)
    register_revenue_expense_tools(registry)
    register_cashflow_budget_tools(registry)
    register_pnl_and_comparison_tools(registry)
    register_transaction_tools(registry)
    register_dimensions_and_quality_tools(registry)
    register_waterfall_tools(registry)
    register_change_drivers_tools(registry)
    register_marketing_response_tools(registry)
    register_scenario_tools(registry)
    register_stats_tools(registry)


__all__ = ["register_all_tools"]
