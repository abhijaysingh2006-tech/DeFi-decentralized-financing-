"""Evaluation harness for Risk Copilot intent routing, tool selection, and distinctness."""

import asyncio
from dataclasses import dataclass
from typing import Any

from agent.providers.offline import OfflineProvider


@dataclass(frozen=True)
class EvalCase:
    prompt: str
    expected_tool: str
    page_context: dict[str, Any]


EVAL_CASES: list[EvalCase] = [
    EvalCase("Is the market safe right now?", "get_overview_heatmap", {"path": "/"}),
    EvalCase("Which protocol is riskiest right now?", "get_overview_heatmap", {"path": "/"}),
    EvalCase("What changed in the last 24h?", "get_changes_last_24h", {"path": "/"}),
    EvalCase("How risky is Morpho Blue?", "explain_score", {"path": "/"}),
    EvalCase("Tell me about Compound utilization", "explain_score", {"path": "/"}),
    EvalCase("Why is Aave's score high?", "explain_score", {"path": "/"}),
    EvalCase("Explain MakerDAO's composite score", "explain_score", {"path": "/"}),
    EvalCase("Define Health Factor", "lookup_glossary", {"path": "/"}),
    EvalCase("LTV meaning?", "lookup_glossary", {"path": "/"}),
    EvalCase("What is Bad Debt?", "lookup_glossary", {"path": "/"}),
    EvalCase("Explain Slippage", "lookup_glossary", {"path": "/"}),
    EvalCase("What does TWAP mean?", "lookup_glossary", {"path": "/"}),
    EvalCase("What is a Whale?", "lookup_glossary", {"path": "/"}),
    EvalCase("Check wallet 0x0000000000000000000000000000000000000001", "get_wallet_summary", {"path": "/"}),
    EvalCase("How close is this wallet to liquidation?", "get_wallet_summary", {"path": "/wallets/1/aave_v3/0x0000000000000000000000000000000000000001", "wallet": "0x0000000000000000000000000000000000000001"}),
    EvalCase("What happens if ETH drops 25%?", "run_cascade_simulation", {"path": "/"}),
    EvalCase("Simulate a 40% WBTC drop", "run_cascade_simulation", {"path": "/simulator"}),
    EvalCase("Are any oracle feeds stale?", "get_oracle_deviations", {"path": "/oracles"}),
    EvalCase("Check DEX spread on oracles", "get_oracle_deviations", {"path": "/"}),
    EvalCase("Are there any active alerts?", "get_alerts", {"path": "/"}),
    EvalCase("Show me alert rules", "get_alert_rules", {"path": "/alerts"}),
    EvalCase("Create an alert rule when HF < 1.15", "create_alert_rule", {"path": "/"}),
    EvalCase("Snooze alert #1", "snooze_alert", {"path": "/alerts"}),
    EvalCase("Simulate a market crash in demo mode", "run_demo_crash", {"path": "/settings"}),
    EvalCase("xyzzy unknown gibberish query", "fallback", {"path": "/"}),
]


async def run_eval() -> dict[str, Any]:
    provider = OfflineProvider()
    passed = 0
    distinct_answers: set[str] = set()
    failures: list[str] = []

    for case in EVAL_CASES:
        reply = await provider.answer(
            case.prompt,
            case.page_context,
            api_key="dev-admin-key",
            data_mode="demo",
        )
        tools_used = [t["tool"] for t in reply.tool_traces]
        actual_tool = tools_used[0] if tools_used else "fallback"
        distinct_answers.add(reply.text)

        if actual_tool == case.expected_tool:
            passed += 1
        else:
            failures.append(f"'{case.prompt}' -> expected {case.expected_tool}, got {actual_tool}")

    score = (passed / len(EVAL_CASES)) * 100.0
    return {
        "total": len(EVAL_CASES),
        "passed": passed,
        "score_pct": round(score, 1),
        "distinct_answers": len(distinct_answers),
        "failures": failures,
    }


if __name__ == "__main__":
    res = asyncio.run(run_eval())
    print(f"EVAL_SCORE={res['score_pct']}% ({res['passed']}/{res['total']}) | DISTINCT={res['distinct_answers']}")
    for f in res["failures"]:
        print(f"  FAIL: {f}")
