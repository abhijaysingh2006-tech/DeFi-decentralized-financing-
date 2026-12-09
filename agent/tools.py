"""Pydantic-validated read-only and proposal-only tools for Risk Copilot."""

import asyncio
from typing import Any, Literal

import httpx
from pydantic import BaseModel, Field

from agent.metrics import AGENT_TOOL_CALLS_TOTAL
from agent.security import sanitize_untrusted_data
from risk_engine.config import get_settings

GLOSSARY_DICT: dict[str, dict[str, str]] = {
    "health factor": {
        "term": "Health Factor",
        "short": "A safety score for a loan. Above 1.5 is comfortable; below 1.0 means the loan can be liquidated.",
    },
    "liquidation": {
        "term": "Liquidation",
        "short": "Automatic sale of a borrower's collateral when their Health Factor drops below 1.0.",
    },
    "bad debt": {
        "term": "Bad Debt",
        "short": "Unpaid debt left behind when collateral loses value faster than liquidators can sell it.",
    },
    "oracle": {
        "term": "Oracle",
        "short": "A price feed telling smart contracts the current USD value of collateral and borrowed assets.",
    },
    "ltv": {
        "term": "LTV",
        "short": "Loan-to-Value: the percentage of collateral value currently borrowed.",
    },
    "utilization": {
        "term": "Utilization",
        "short": "The share of supplied pool funds currently borrowed by users.",
    },
    "slippage": {
        "term": "Slippage",
        "short": "How much a large sell order pushes down the market price on a decentralized exchange.",
    },
    "twap": {
        "term": "TWAP",
        "short": "Time-Weighted Average Price: an average token price over a recent window to smooth out spikes.",
    },
    "whale": {
        "term": "Whale",
        "short": "A single borrower holding a very large share of a lending market's total debt.",
    },
}


class ProtocolInput(BaseModel):
    protocol_id: Literal["aave_v3", "compound_v3", "maker", "morpho_blue"] = "aave_v3"


class MarketTrajInput(BaseModel):
    market_id: str = Field(min_length=2, max_length=64)


class WalletInput(BaseModel):
    address: str = Field(min_length=4, max_length=64)


class CascadeSimInput(BaseModel):
    shocks_pct: dict[str, float] = Field(
        default_factory=lambda: {"ETH": -0.25, "WBTC": -0.20, "wstETH": -0.25, "CRV": -0.30}
    )
    protocol_id: str | None = None


class AlertsInput(BaseModel):
    limit: int = Field(default=20, ge=1, le=100)


class GlossaryInput(BaseModel):
    term: str = Field(min_length=1, max_length=64)


class CreateAlertRuleProposalInput(BaseModel):
    name: str = Field(min_length=2, max_length=128)
    metric: Literal["health_factor", "composite_score", "oracle_severity"] = "health_factor"
    operator: Literal["lt", "lte", "gt", "gte"] = "lt"
    threshold: float = 1.15
    clear_threshold: float = 1.25
    severity: Literal["info", "warning", "critical"] = "warning"
    channels: list[str] = Field(default_factory=lambda: ["in_app"])


class SnoozeAlertProposalInput(BaseModel):
    alert_id: int = Field(ge=1)
    minutes: int = Field(default=30, ge=5, le=1440)


class DemoCrashProposalInput(BaseModel):
    scenario: Literal["instant_crash", "black_thursday_2020", "nov_2022_crv", "aug_2024_drop"] = "instant_crash"


WRITE_TOOLS = {"create_alert_rule", "snooze_alert", "run_demo_crash"}


async def execute_tool(
    tool_name: str,
    args: dict[str, Any],
    api_key: str,
    http_client: httpx.AsyncClient | None = None,
    data_mode: str = "demo",
) -> dict[str, Any]:
    """Execute a validated read-only tool or return a proposal for write tools."""
    settings = get_settings()
    base_url = settings.agent_api_base_url.rstrip("/")
    headers = {"X-API-Key": api_key, "X-Data-Mode": data_mode}

    try:
        # Write-capable tools NEVER execute directly
        if tool_name == "create_alert_rule":
            validated = CreateAlertRuleProposalInput(**args)
            AGENT_TOOL_CALLS_TOTAL.labels(tool_name=tool_name, status="proposed").inc()
            return {
                "proposed_action": {
                    "action_type": "create_alert_rule",
                    "title": f"Create alert rule: {validated.name}",
                    "description": f"Trigger {validated.severity} alert when {validated.metric} {validated.operator} {validated.threshold} (auto-clear at {validated.clear_threshold}).",
                    "endpoint": "/v1/alert-rules",
                    "method": "POST",
                    "payload": {
                        "name": validated.name,
                        "metric": validated.metric,
                        "operator": validated.operator,
                        "threshold": validated.threshold,
                        "clear_threshold": validated.clear_threshold,
                        "severity": validated.severity,
                        "scope_type": "wallet" if validated.metric == "health_factor" else "protocol",
                        "scope_value": "*",
                        "channels": validated.channels,
                    },
                }
            }

        if tool_name == "snooze_alert":
            snooze_in = SnoozeAlertProposalInput(**args)
            AGENT_TOOL_CALLS_TOTAL.labels(tool_name=tool_name, status="proposed").inc()
            return {
                "proposed_action": {
                    "action_type": "snooze_alert",
                    "title": f"Snooze alert #{snooze_in.alert_id} for {snooze_in.minutes}m",
                    "description": f"Mute alert #{snooze_in.alert_id} for {snooze_in.minutes} minutes.",
                    "endpoint": f"/v1/alerts/{snooze_in.alert_id}/snooze",
                    "method": "POST",
                    "payload": {"minutes": snooze_in.minutes},
                }
            }

        if tool_name == "run_demo_crash":
            crash_in = DemoCrashProposalInput(**args)
            AGENT_TOOL_CALLS_TOTAL.labels(tool_name=tool_name, status="proposed").inc()
            return {
                "proposed_action": {
                    "action_type": "run_demo_crash",
                    "title": f"Simulate market crash ({crash_in.scenario})",
                    "description": f"Inject synthetic stress scenario '{crash_in.scenario}' in Demo Mode so alerts and cascade metrics light up.",
                    "endpoint": "/v1/demo/crash",
                    "method": "POST",
                    "payload": {"scenario": crash_in.scenario},
                }
            }

        if tool_name == "lookup_glossary":
            g_in = GlossaryInput(**args)
            key = g_in.term.lower().strip()
            entry = GLOSSARY_DICT.get(key) or next(
                (v for k, v in GLOSSARY_DICT.items() if key in k or k in key),
                None,
            )
            AGENT_TOOL_CALLS_TOTAL.labels(tool_name=tool_name, status="ok").inc()
            return {"entry": entry or {"term": g_in.term, "short": "Term not found in local glossary."}}

        close_client = False
        if http_client is None:
            http_client = httpx.AsyncClient(base_url=base_url, timeout=10.0)
            close_client = True

        try:
            if tool_name == "get_overview_heatmap":
                r = await http_client.get("/v1/protocols/heatmap", headers=headers)
                r.raise_for_status()
                data = r.json()
            elif tool_name in ("get_protocol_summary", "explain_score"):
                p_in = ProtocolInput(**args)
                r = await http_client.get(f"/v1/protocols/{p_in.protocol_id}/summary", headers=headers)
                r.raise_for_status()
                data = r.json()
            elif tool_name == "get_market_trajectories":
                m_in = MarketTrajInput(**args)
                r = await http_client.get(f"/v1/markets/{m_in.market_id}/trajectories", headers=headers)
                r.raise_for_status()
                data = r.json()
            elif tool_name == "get_wallet_summary":
                w_in = WalletInput(**args)
                r = await http_client.get(f"/v1/wallets/{w_in.address}/summary", headers=headers)
                r.raise_for_status()
                data = r.json()
            elif tool_name == "get_oracle_deviations":
                r = await http_client.get("/v1/oracles/deviations", headers=headers)
                r.raise_for_status()
                data = r.json()
            elif tool_name == "get_alerts":
                a_in = AlertsInput(**args)
                r = await http_client.get(f"/v1/alerts?limit={a_in.limit}", headers=headers)
                r.raise_for_status()
                data = r.json()
            elif tool_name == "get_alert_rules":
                r = await http_client.get("/v1/alert-rules", headers=headers)
                r.raise_for_status()
                data = r.json()
            elif tool_name == "get_changes_last_24h":
                hm, al, oc = await asyncio.gather(
                    http_client.get("/v1/protocols/heatmap", headers=headers),
                    http_client.get("/v1/alerts?limit=10", headers=headers),
                    http_client.get("/v1/oracles/deviations", headers=headers),
                )
                hm.raise_for_status()
                al.raise_for_status()
                oc.raise_for_status()
                hm_j = hm.json()
                data = {
                    "as_of": hm_j.get("as_of"),
                    "data_freshness_seconds": hm_j.get("data_freshness_seconds", 0.0),
                    "heatmap": hm_j,
                    "recent_alerts": al.json().get("alerts", [])[:5],
                    "flagged_oracles": [
                        f for f in oc.json().get("feeds", []) if f.get("severity", 0) >= 20
                    ],
                }
            elif tool_name == "run_cascade_simulation":
                sim_in = CascadeSimInput(**args)
                r = await http_client.post(
                    "/v1/simulations/cascade",
                    headers=headers,
                    json={"shocks_pct": sim_in.shocks_pct, "protocol_id": sim_in.protocol_id},
                )
                r.raise_for_status()
                job = r.json()
                if job.get("status") != "completed":
                    job_id = job["job_id"]
                    for _ in range(20):
                        await asyncio.sleep(0.35)
                        pr = await http_client.get(f"/v1/simulations/cascade/{job_id}", headers=headers)
                        pr.raise_for_status()
                        job = pr.json()
                        if job.get("status") in ("completed", "failed"):
                            break
                data = job
            else:
                raise ValueError(f"Unknown tool: {tool_name}")

            AGENT_TOOL_CALLS_TOTAL.labels(tool_name=tool_name, status="ok").inc()
            return dict(sanitize_untrusted_data(data))
        finally:
            if close_client:
                await http_client.aclose()
    except Exception as exc:
        AGENT_TOOL_CALLS_TOTAL.labels(tool_name=tool_name, status="error").inc()
        return {"error": str(exc)}
