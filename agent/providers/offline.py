"""Offline (zero-key, scored intent-matching) Risk Copilot provider."""

import logging
import re
from difflib import SequenceMatcher
from typing import Any

from agent.providers.base import AgentReply, LLMProvider
from agent.tools import GLOSSARY_DICT, execute_tool
from risk_engine.config import get_settings

logger = logging.getLogger("agent.offline")

_WALLET_RE = re.compile(r"0x[0-9a-fA-F]{40}")
_DROP_PCT_RE = re.compile(r"(\d{1,2})\s*%")

FALLBACK_EXAMPLES = [
    "Is the market safe right now?",
    "How risky is Aave v3 and why?",
    "What happens if ETH drops 25%?",
    "Are any oracle feeds stale?",
    "Check wallet 0x0000000000000000000000000000000000000001",
]

INTENT_PHRASES: dict[str, list[str]] = {
    "create_alert_rule": ["create alert", "add alert", "new alert", "create an alert rule", "notify me when", "set up alert"],
    "snooze_alert": ["snooze alert", "mute alert", "silence alert"],
    "run_demo_crash": ["simulate crash", "demo crash", "trigger crash", "simulate a market crash", "run demo crash"],
    "lookup_glossary": ["what is", "what does", "define", "meaning of", "glossary", "explain"],
    "get_wallet_summary": ["check wallet", "my wallet", "my position", "how close is this wallet", "wallet safety", "close to liquidation"],
    "run_cascade_simulation": ["what happens if", "drops", "drop", "crash", "cascade", "stress test", "shock"],
    "get_oracle_deviations": ["oracle", "stale", "heartbeat", "dex spread", "manipulation", "price feed"],
    "get_alert_rules": ["show alert rules", "list alert rules", "active rules", "what rules", "alert rules"],
    "get_alerts": ["active alerts", "any alerts", "firing", "latest alerts", "alert history"],
    "get_changes_last_24h": ["changed in the last 24h", "last 24h", "24 hours", "what changed", "recent changes"],
    "explain_score": ["why is", "explain score", "composite score", "how risky is", "utilization", "whale dominance", "aave", "compound", "maker", "sky", "morpho"],
    "get_overview_heatmap": ["is the market safe", "market safe", "overview", "overall risk", "riskiest protocol", "which protocol is riskiest", "ecosystem safe"],
}


def _extract_protocol(msg: str, ctx: dict[str, Any]) -> str | None:
    low = msg.lower()
    if "aave" in low:
        return "aave_v3"
    if "compound" in low:
        return "compound_v3"
    if "maker" in low or "sky" in low:
        return "maker"
    if "morpho" in low:
        return "morpho_blue"
    ctx_proto = str(ctx.get("protocol_id", ""))
    return ctx_proto if ctx_proto in ("aave_v3", "compound_v3", "maker", "morpho_blue") else None


def _extract_glossary_term(msg: str) -> str | None:
    low = msg.lower()
    for term in GLOSSARY_DICT:
        if term in low:
            return term
    return None


def match_intent(message: str, page_context: dict[str, Any]) -> tuple[str, float]:
    """Score all intents using keyword hits, entity signals, and fuzzy similarity."""
    low = " ".join(message.lower().split())
    best_intent = "fallback"
    best_score = 0.0

    has_wallet = bool(_WALLET_RE.search(message) or _WALLET_RE.search(str(page_context.get("wallet", ""))))
    has_pct = bool(_DROP_PCT_RE.search(low))
    proto = _extract_protocol(low, page_context)
    glossary_term = _extract_glossary_term(low)

    for intent, phrases in INTENT_PHRASES.items():
        score = 0.0
        for phrase in phrases:
            if phrase in low:
                score = max(score, 0.85 + min(0.14, len(phrase) / 100.0))
            else:
                sim = SequenceMatcher(None, low, phrase).ratio()
                score = max(score, sim * 0.75)

        # Entity boosts & disambiguation
        if intent == "lookup_glossary" and glossary_term:
            if any(w in low for w in ("what", "define", "mean", "meaning", "explain", "glossary")):
                score = max(score, 0.96)
            elif len(low.split()) <= 3:
                score = max(score, 0.90)
        if intent == "get_alert_rules" and "rule" in low and any(w in low for w in ("show", "list", "what", "view", "get")):
            score = max(score, 0.97)
        if intent == "create_alert_rule" and "rule" in low and not any(w in low for w in ("create", "add", "new", "set", "notify")):
            score *= 0.4
        if intent == "get_wallet_summary" and has_wallet:
            score = max(score, 0.95)
        if intent == "run_cascade_simulation" and has_pct and any(w in low for w in ("drop", "crash", "fall", "shock", "if")):
            score = max(score, 0.95)
        if intent == "explain_score" and proto and not glossary_term and "market safe" not in low and "riskiest" not in low:
            score = max(score, 0.88)

        if score > best_score:
            best_score = score
            best_intent = intent

    if best_score < 0.38:
        return "fallback", round(best_score, 3)
    return best_intent, round(best_score, 3)


class OfflineProvider(LLMProvider):
    """Rule-based/scored-intent engine covering 25+ common risk questions using real tools."""

    name = "offline"

    async def answer(
        self,
        message: str,
        page_context: dict[str, Any],
        api_key: str,
        data_mode: str = "demo",
    ) -> AgentReply:
        settings = get_settings()
        intent, confidence = match_intent(message, page_context)
        if settings.agent_debug:
            logger.info("Offline intent matched: intent=%s confidence=%.3f", intent, confidence)

        traces: list[dict[str, Any]] = []
        outputs: list[Any] = []
        rich_blocks: list[dict[str, Any]] = []

        async def call(tool: str, args: dict[str, Any]) -> dict[str, Any]:
            res = await execute_tool(tool, args, api_key=api_key, data_mode=data_mode)
            traces.append(
                {
                    "tool": tool,
                    "args": args,
                    "as_of": res.get("as_of"),
                    "data_freshness_seconds": res.get("data_freshness_seconds", 0.0),
                    **({"error": res["error"]} if "error" in res else {}),
                }
            )
            outputs.append(res)
            return res

        if intent == "fallback":
            examples = "\n".join(f"- *{ex}*" for ex in FALLBACK_EXAMPLES)
            text = (
                "**Basic mode:** I'm not sure which risk check you meant. Here are a few questions I can answer right now:\n"
                f"{examples}"
            )
            return AgentReply(text=text, provider=self.name, tool_traces=traces, tool_outputs=outputs)

        if intent == "create_alert_rule":
            thresh_m = re.search(r"(\d+(?:\.\d+)?)", message)
            thresh = float(thresh_m.group(1)) if thresh_m else 1.15
            res = await call(
                "create_alert_rule",
                {
                    "name": f"Copilot Rule (HF < {thresh})",
                    "metric": "health_factor",
                    "operator": "lt",
                    "threshold": thresh,
                    "clear_threshold": round(thresh + 0.1, 2),
                    "severity": "warning",
                },
            )
            return AgentReply(
                text=f"**Basic mode:** I prepared an alert rule proposal (trigger when Health Factor drops below **{thresh}**). Click **Confirm** below to create it.",
                provider=self.name,
                tool_traces=traces,
                tool_outputs=outputs,
                proposed_action=res.get("proposed_action"),
            )

        if intent == "run_demo_crash":
            res = await call("run_demo_crash", {"scenario": "instant_crash"})
            return AgentReply(
                text="**Basic mode:** I prepared a Demo Mode crash simulation (`instant_crash`). Click **Confirm** below to run it.",
                provider=self.name,
                tool_traces=traces,
                tool_outputs=outputs,
                proposed_action=res.get("proposed_action"),
            )

        if intent == "snooze_alert":
            id_m = re.search(r"#?(\d+)", message)
            alert_id = int(id_m.group(1)) if id_m else 1
            res = await call("snooze_alert", {"alert_id": alert_id, "minutes": 30})
            return AgentReply(
                text=f"**Basic mode:** I prepared a proposal to snooze alert **#{alert_id}** for **30** minutes.",
                provider=self.name,
                tool_traces=traces,
                tool_outputs=outputs,
                proposed_action=res.get("proposed_action"),
            )

        if intent == "lookup_glossary":
            term = _extract_glossary_term(message) or "health factor"
            res = await call("lookup_glossary", {"term": term})
            entry = res.get("entry", {})
            return AgentReply(
                text=f"**Basic mode:** **{entry.get('term', term)}** — {entry.get('short', '')}",
                provider=self.name,
                tool_traces=traces,
                tool_outputs=outputs,
            )

        if intent == "get_wallet_summary":
            w_match = _WALLET_RE.search(message) or _WALLET_RE.search(str(page_context.get("wallet", "")))
            addr = w_match.group(0) if w_match else "0x0000000000000000000000000000000000000001"
            res = await call("get_wallet_summary", {"address": addr})
            if res.get("error"):
                return AgentReply(text=f"**Basic mode:** {res['error']}", provider=self.name, tool_traces=traces, tool_outputs=outputs)
            rich_blocks.append(
                {
                    "type": "status_summary",
                    "status": res.get("overall_status", "Safe"),
                    "title": f"Wallet {addr[:10]}...",
                    "metrics": [
                        {"label": "Min Health Factor", "value": str(res.get("min_health_factor") or "—")},
                        {"label": "Total Debt", "value": f"${res.get('total_debt_usd', 0):,.0f}"},
                    ],
                    "link": {"label": "Inspect Wallet", "to": f"/wallets/1/aave_v3/{addr}"},
                }
            )
            return AgentReply(
                text=f"**Basic mode:** {res.get('plain_english', '')} {res.get('eth_15_drop_message', '')}",
                provider=self.name,
                tool_traces=traces,
                tool_outputs=outputs,
                rich_blocks=rich_blocks,
            )

        if intent == "run_cascade_simulation":
            pct_m = _DROP_PCT_RE.search(message)
            pct = min(70, max(5, int(pct_m.group(1)))) if pct_m else 25
            shock = -pct / 100.0
            shocks = {"ETH": shock, "WBTC": shock, "wstETH": shock, "CRV": min(-0.05, shock * 1.1)}
            res = await call("run_cascade_simulation", {"shocks_pct": shocks})
            sim = res.get("result") or {}
            rounds = sim.get("rounds", [])
            if rounds:
                rich_blocks.append(
                    {
                        "type": "cascade_chart",
                        "title": f"-{pct}% Shock Waves",
                        "data": [
                            {"round": f"R{r['round_num']}", "liquidated": r["liquidated_debt_usd"], "bad_debt": r["bad_debt_usd"]}
                            for r in rounds[:8]
                        ],
                        "link": {"label": "Open in Simulator", "to": f"/simulator?ETH=-{pct}&WBTC=-{pct}"},
                    }
                )
            return AgentReply(
                text=f"**Basic mode:** {sim.get('summary_text', 'Simulation finished.')} It ran **{sim.get('iterations', 0)}** round(s).",
                provider=self.name,
                tool_traces=traces,
                tool_outputs=outputs,
                rich_blocks=rich_blocks,
            )

        if intent == "get_oracle_deviations":
            res = await call("get_oracle_deviations", {})
            feeds = res.get("feeds", [])
            flagged = [f for f in feeds if f.get("severity", 0) >= 20]
            rich_blocks.append(
                {
                    "type": "table",
                    "title": "Oracle Feeds",
                    "headers": ["Asset", "Spot", "Spread %", "Severity"],
                    "rows": [[f["symbol"], f"${f['spot_price']:,.2f}", f"{f['deviation_pct']:.2f}%", f"{f['severity']:.0f}/100"] for f in feeds[:5]],
                    "link": {"label": "Open Oracle Monitor", "to": "/oracles"},
                }
            )
            msg = (
                f"**Basic mode:** Out of **{len(feeds)}** feeds, **{len(flagged)}** ({', '.join(f['symbol'] for f in flagged)}) show elevated spread or staleness."
                if flagged
                else f"**Basic mode:** All **{len(feeds)}** oracle feeds are fresh and aligned with DEX market prices."
            )
            return AgentReply(text=msg, provider=self.name, tool_traces=traces, tool_outputs=outputs, rich_blocks=rich_blocks)

        if intent == "get_alert_rules":
            res = await call("get_alert_rules", {})
            rules = res.get("rules", [])
            return AgentReply(
                text=f"**Basic mode:** There are **{len(rules)}** configured alert rule(s): " + ", ".join(r["name"] for r in rules[:4]),
                provider=self.name,
                tool_traces=traces,
                tool_outputs=outputs,
            )

        if intent == "get_alerts":
            res = await call("get_alerts", {"limit": 10})
            alerts = res.get("alerts", [])
            active = [a for a in alerts if a.get("status") == "active"]
            if not alerts:
                return AgentReply(
                    text="**Basic mode:** No alerts right now, which is good news. All monitored thresholds are within safe limits.",
                    provider=self.name,
                    tool_traces=traces,
                    tool_outputs=outputs,
                )
            rich_blocks.append(
                {
                    "type": "status_summary",
                    "status": "Critical" if any(a["severity"] == "critical" for a in active) else "Watch",
                    "title": "Alert Center",
                    "metrics": [{"label": "Active", "value": str(len(active))}, {"label": "Total Recent", "value": str(len(alerts))}],
                    "link": {"label": "Open Alerts", "to": "/alerts"},
                }
            )
            return AgentReply(
                text=f"**Basic mode:** There are **{len(active)}** active alert(s) out of **{len(alerts)}** recent alerts. Latest: {alerts[0]['message']}",
                provider=self.name,
                tool_traces=traces,
                tool_outputs=outputs,
                rich_blocks=rich_blocks,
            )

        if intent == "get_changes_last_24h":
            res = await call("get_changes_last_24h", {})
            hm = res.get("heatmap", {})
            return AgentReply(
                text=f"**Basic mode:** Overall ecosystem risk is **{hm.get('overall_score', 0):.1f}/100** ({hm.get('overall_status', 'Safe')}). There are **{len(res.get('recent_alerts', []))}** recent alert(s) and **{len(res.get('flagged_oracles', []))}** flagged oracle feed(s).",
                provider=self.name,
                tool_traces=traces,
                tool_outputs=outputs,
            )

        if intent == "explain_score":
            proto_id = _extract_protocol(message, page_context) or "aave_v3"
            res = await call("explain_score", {"protocol_id": proto_id})
            comps = res.get("score_breakdown", {}).get("components", [])
            if comps:
                rich_blocks.append(
                    {
                        "type": "table",
                        "title": f"{proto_id} Score Breakdown",
                        "headers": ["Driver", "Raw", "Contribution"],
                        "rows": [[c["label"], f"{c['raw_score']:.0f}/100", f"+{c['contribution']:.1f}"] for c in comps],
                        "link": {"label": "Open Protocol", "to": f"/protocols/{proto_id}"},
                    }
                )
            return AgentReply(
                text=f"**Basic mode:** **{proto_id}** has a composite risk score of **{res.get('composite_score', 0):.1f}/100** ({res.get('status', 'Safe')}), with **{res.get('near_liquidation_count', 0)}** positions near liquidation and **{res.get('utilization_pct', 0):.1f}%** utilization.",
                provider=self.name,
                tool_traces=traces,
                tool_outputs=outputs,
                rich_blocks=rich_blocks,
            )

        # get_overview_heatmap
        res = await call("get_overview_heatmap", {})
        rows = res.get("rows", [])
        riskiest = max(rows, key=lambda r: r.get("composite_score", 0), default=None)
        if rows:
            rich_blocks.append(
                {
                    "type": "status_summary",
                    "status": res.get("overall_status", "Safe"),
                    "title": "Ecosystem Risk",
                    "metrics": [
                        {"label": "Overall Score", "value": f"{res.get('overall_score', 0):.1f}/100"},
                        {"label": "Riskiest", "value": riskiest["protocol_name"] if riskiest else "—"},
                    ],
                    "link": {"label": "Open Overview", "to": "/"},
                }
            )
        riskiest_note = f" The highest-scoring protocol is **{riskiest['protocol_name']}** at **{riskiest['composite_score']:.1f}/100**." if riskiest else ""
        return AgentReply(
            text=f"**Basic mode:** {res.get('headline', 'Markets are being monitored.')}{riskiest_note}",
            provider=self.name,
            tool_traces=traces,
            tool_outputs=outputs,
            rich_blocks=rich_blocks,
        )
