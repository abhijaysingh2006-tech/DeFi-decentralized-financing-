"""Pydantic-validated read-only, SQL query, rich-UI, and proposal-only tools for Risk Copilot."""

import asyncio
from datetime import UTC, datetime
from typing import Any, Literal

import httpx
from pydantic import BaseModel, Field

from agent.metrics import AGENT_TOOL_CALLS_TOTAL
from agent.security import sanitize_untrusted_data
from agent.sql_query import run_safe_query
from risk_engine.config import get_settings
from risk_engine.logging_config import redact_secrets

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


class CompareProtocolsInput(BaseModel):
    protocol_ids: list[Literal["aave_v3", "compound_v3", "maker", "morpho_blue"]] = Field(
        default_factory=lambda: ["aave_v3", "compound_v3", "maker", "morpho_blue"]
    )


class SearchPositionsInput(BaseModel):
    protocol_id: Literal["aave_v3", "compound_v3", "maker", "morpho_blue"] = "aave_v3"
    tier: Literal["Safe", "Watch", "Danger", "Critical"] | None = None
    sort_by: Literal["health_factor", "debt_usd"] = "health_factor"
    limit: int = Field(default=15, ge=1, le=100)


class MarketTrajInput(BaseModel):
    market_id: str = Field(default="aave_v3_core", min_length=2, max_length=64)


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


class QueryDataInput(BaseModel):
    sql: str = Field(min_length=10, max_length=1000)


class RenderChartInput(BaseModel):
    type: Literal["line", "bar", "area", "donut"] = "bar"
    title: str = Field(min_length=1, max_length=120)
    x_label: str = Field(default="Category", max_length=60)
    y_label: str = Field(default="Value", max_length=60)
    unit: str = Field(default="", max_length=16)
    series: list[dict[str, Any]] = Field(min_length=1, max_length=50)


class RenderTableInput(BaseModel):
    title: str = Field(min_length=1, max_length=120)
    columns: list[str] = Field(min_length=1, max_length=10)
    rows: list[list[Any]] = Field(min_length=1, max_length=50)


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

READ_ONLY_TOOL_SCHEMAS: list[dict[str, str]] = [
    {"name": "get_overview_heatmap", "description": "Ecosystem risk scores, TVL, debt, and coverage across protocols.", "args": "{}"},
    {"name": "get_protocol_summary", "description": "Detailed risk metrics & breakdown for one protocol.", "args": '{"protocol_id": "aave_v3|compound_v3|maker|morpho_blue"}'},
    {"name": "compare_protocols", "description": "Side-by-side metrics for multiple protocols.", "args": '{"protocol_ids": ["aave_v3", "compound_v3"]}'},
    {"name": "search_positions", "description": "Search borrower positions by protocol, risk tier, and sort order.", "args": '{"protocol_id": "aave_v3", "tier": "Watch|Danger|Critical|Safe", "sort_by": "health_factor|debt_usd", "limit": 15}'},
    {"name": "top_borrowers", "description": "Largest borrowers by debt USD in a protocol.", "args": '{"protocol_id": "aave_v3", "limit": 10}'},
    {"name": "get_wallet_summary", "description": "Wallet health factor, debt, collateral, and 15% ETH drop check.", "args": '{"address": "0x..."}'},
    {"name": "get_oracle_deviations", "description": "Chainlink vs DEX prices, staleness seconds, and severity.", "args": "{}"},
    {"name": "run_cascade_simulation", "description": "Stress-test price shocks and compute liquidated USD, bad debt, and rounds.", "args": '{"shocks_pct": {"ETH": -0.3, "WBTC": -0.25}, "protocol_id": null}'},
    {"name": "explain_score", "description": "Component weights and contributions for a protocol composite score.", "args": '{"protocol_id": "aave_v3"}'},
    {"name": "get_history", "description": "Historical HF/collateral/debt trajectory for a market.", "args": '{"market_id": "aave_v3_core"}'},
    {"name": "get_recent_liquidations", "description": "Positions near or below liquidation (HF < 1.05) and liquidation alerts.", "args": '{"protocol_id": "aave_v3"}'},
    {"name": "get_alerts", "description": "Active and recent alerts.", "args": '{"limit": 20}'},
    {"name": "get_alert_rules", "description": "Configured alert rules.", "args": "{}"},
    {"name": "get_changes_last_24h", "description": "Combined heatmap, recent alerts, and flagged oracles.", "args": "{}"},
    {"name": "lookup_glossary", "description": "Plain-English definition of DeFi risk terms.", "args": '{"term": "Health Factor"}'},
    {"name": "get_mode_status", "description": "Availability, block lag, bootstrap progress, and freshness for Live & Demo.", "args": "{}"},
    {"name": "query_data", "description": "Read-only SQL SELECT against allowlisted tables (positions, oracle_feeds, protocol_metrics, alerts). Automatically filtered by active data_source, LIMIT <= 500.", "args": '{"sql": "SELECT protocol_id, COUNT(*) AS cnt FROM positions GROUP BY protocol_id"}'},
    {"name": "render_chart", "description": "Emit a validated chart block (line|bar|area|donut) built strictly from tool data.", "args": '{"type": "bar", "title": "...", "x_label": "...", "y_label": "...", "unit": "$|%|HF", "series": [{"label": "Aave v3", "value": 24.5}]}'},
    {"name": "render_table", "description": "Emit a structured Markdown/UI comparison table built strictly from tool data.", "args": '{"title": "...", "columns": ["Protocol", "Score"], "rows": [["Aave v3", 24.5]]}'},
]


def get_tool_catalog(data_mode: str) -> list[dict[str, str]]:
    """Return available tool schemas for the active data_mode (run_demo_crash hidden in Live mode)."""
    tools = list(READ_ONLY_TOOL_SCHEMAS) + [
        {"name": "create_alert_rule", "description": "Propose a new alert rule (requires user confirmation).", "args": '{"name": "...", "metric": "health_factor|composite_score|oracle_severity", "operator": "lt|gt", "threshold": 1.15, "clear_threshold": 1.25, "severity": "warning|critical"}'},
        {"name": "snooze_alert", "description": "Propose snoozing an alert ID (requires user confirmation).", "args": '{"alert_id": 1, "minutes": 30}'},
    ]
    if data_mode == "demo":
        tools.append(
            {"name": "run_demo_crash", "description": "Propose triggering a synthetic market crash in Demo Mode (requires confirmation).", "args": '{"scenario": "instant_crash|black_thursday_2020|nov_2022_crv|aug_2024_drop"}'}
        )
    return tools


def _enrich_result(data: dict[str, Any], data_mode: str) -> dict[str, Any]:
    """Ensure every tool output includes data_source, as_of, row_count, and coverage."""
    out = dict(data)
    out.setdefault("data_source", data_mode)
    out.setdefault("as_of", datetime.now(UTC).isoformat())
    if "row_count" not in out:
        for key in ("rows", "items", "feeds", "alerts", "rules", "positions", "points", "protocols"):
            if isinstance(out.get(key), list):
                out["row_count"] = len(out[key])
                break
        else:
            out["row_count"] = 1
    out.setdefault(
        "coverage",
        out.get("coverage_note")
        or ("Synthetic Demo dataset" if data_mode == "demo" else "Live Ethereum mainnet dataset"),
    )
    return out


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
                "data_source": data_mode,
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
                },
            }

        if tool_name == "snooze_alert":
            snooze_in = SnoozeAlertProposalInput(**args)
            AGENT_TOOL_CALLS_TOTAL.labels(tool_name=tool_name, status="proposed").inc()
            return {
                "data_source": data_mode,
                "proposed_action": {
                    "action_type": "snooze_alert",
                    "title": f"Snooze alert #{snooze_in.alert_id} for {snooze_in.minutes}m",
                    "description": f"Mute alert #{snooze_in.alert_id} for {snooze_in.minutes} minutes.",
                    "endpoint": f"/v1/alerts/{snooze_in.alert_id}/snooze",
                    "method": "POST",
                    "payload": {"minutes": snooze_in.minutes},
                },
            }

        if tool_name == "run_demo_crash":
            if data_mode != "demo":
                AGENT_TOOL_CALLS_TOTAL.labels(tool_name=tool_name, status="blocked").inc()
                return {"error": "run_demo_crash is only available in Demo mode.", "data_source": data_mode}
            crash_in = DemoCrashProposalInput(**args)
            AGENT_TOOL_CALLS_TOTAL.labels(tool_name=tool_name, status="proposed").inc()
            return {
                "data_source": data_mode,
                "proposed_action": {
                    "action_type": "run_demo_crash",
                    "title": f"Simulate market crash ({crash_in.scenario})",
                    "description": f"Inject synthetic stress scenario '{crash_in.scenario}' in Demo Mode so alerts and cascade metrics light up.",
                    "endpoint": "/v1/demo/crash",
                    "method": "POST",
                    "payload": {"scenario": crash_in.scenario},
                },
            }

        if tool_name == "lookup_glossary":
            g_in = GlossaryInput(**args)
            key = g_in.term.lower().strip()
            entry = GLOSSARY_DICT.get(key) or next(
                (v for k, v in GLOSSARY_DICT.items() if key in k or k in key),
                None,
            )
            AGENT_TOOL_CALLS_TOTAL.labels(tool_name=tool_name, status="ok").inc()
            return _enrich_result(
                {"entry": entry or {"term": g_in.term, "short": "Term not found in local glossary."}},
                data_mode,
            )

        if tool_name == "query_data":
            q_in = QueryDataInput(**args)
            res = await run_safe_query(q_in.sql, data_source=data_mode)
            AGENT_TOOL_CALLS_TOTAL.labels(tool_name=tool_name, status="ok").inc()
            return res

        if tool_name == "render_chart":
            ch_in = RenderChartInput(**args)
            AGENT_TOOL_CALLS_TOTAL.labels(tool_name=tool_name, status="ok").inc()
            return {
                "data_source": data_mode,
                "as_of": datetime.now(UTC).isoformat(),
                "row_count": len(ch_in.series),
                "rich_block": {
                    "type": "chart",
                    "chart_type": ch_in.type,
                    "title": ch_in.title,
                    "x_label": ch_in.x_label,
                    "y_label": ch_in.y_label,
                    "unit": ch_in.unit,
                    "data": ch_in.series,
                },
            }

        if tool_name == "render_table":
            tb_in = RenderTableInput(**args)
            AGENT_TOOL_CALLS_TOTAL.labels(tool_name=tool_name, status="ok").inc()
            return {
                "data_source": data_mode,
                "as_of": datetime.now(UTC).isoformat(),
                "row_count": len(tb_in.rows),
                "rich_block": {
                    "type": "table",
                    "title": tb_in.title,
                    "columns": tb_in.columns,
                    "rows": tb_in.rows,
                },
            }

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
            elif tool_name == "compare_protocols":
                c_in = CompareProtocolsInput(**args)
                resps = await asyncio.gather(
                    *[http_client.get(f"/v1/protocols/{pid}/summary", headers=headers) for pid in c_in.protocol_ids],
                    return_exceptions=True,
                )
                summaries = []
                for pid, resp in zip(c_in.protocol_ids, resps, strict=False):
                    if isinstance(resp, httpx.Response) and resp.status_code == 200:
                        summaries.append(resp.json())
                    else:
                        summaries.append({"protocol_id": pid, "status": "unavailable"})
                data = {"protocols": summaries}
            elif tool_name == "search_positions":
                s_in = SearchPositionsInput(**args)
                q = f"limit={s_in.limit}&sort_by={s_in.sort_by}"
                if s_in.tier:
                    q += f"&tier={s_in.tier}"
                r = await http_client.get(f"/v1/protocols/{s_in.protocol_id}/positions?{q}", headers=headers)
                r.raise_for_status()
                data = r.json()
            elif tool_name == "top_borrowers":
                p_in = ProtocolInput(**{k: v for k, v in args.items() if k == "protocol_id"})
                lim = min(50, max(1, int(args.get("limit", 10))))
                r = await http_client.get(
                    f"/v1/protocols/{p_in.protocol_id}/positions?limit={lim}&sort_by=debt_usd",
                    headers=headers,
                )
                r.raise_for_status()
                data = r.json()
            elif tool_name == "get_recent_liquidations":
                pid = str(args.get("protocol_id", "aave_v3"))
                pos_r, al_r = await asyncio.gather(
                    http_client.get(f"/v1/protocols/{pid}/positions?limit=20&sort_by=health_factor", headers=headers),
                    http_client.get("/v1/alerts?limit=15", headers=headers),
                )
                pos_r.raise_for_status()
                al_r.raise_for_status()
                at_risk = [p for p in pos_r.json().get("items", []) if float(p.get("health_factor", 999)) < 1.15]
                data = {"positions": at_risk, "alerts": al_r.json().get("alerts", [])[:5]}
            elif tool_name in ("get_market_trajectories", "get_history"):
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
            elif tool_name == "get_mode_status":
                r = await http_client.get("/v1/mode/status", headers=headers)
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
                    for _ in range(30):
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
            sanitized = sanitize_untrusted_data(data)
            return _enrich_result(dict(sanitized) if isinstance(sanitized, dict) else {"value": sanitized}, data_mode)
        finally:
            if close_client:
                await http_client.aclose()
    except Exception as exc:
        AGENT_TOOL_CALLS_TOTAL.labels(tool_name=tool_name, status="error").inc()
        return {"error": redact_secrets(str(exc)), "data_source": data_mode}
