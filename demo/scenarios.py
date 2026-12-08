"""Recorded historical stress-event replay scenarios."""

from dataclasses import dataclass


@dataclass(frozen=True)
class ScenarioStep:
    step: int
    label: str
    price_multipliers: dict[str, float]
    oracle_staleness_s: float = 10.0
    dex_spread_pct: float = 0.002


HISTORICAL_SCENARIOS: dict[str, list[ScenarioStep]] = {
    "black_thursday_2020": [
        ScenarioStep(1, "Initial selloff (-15% ETH)", {"ETH": 0.85, "wstETH": 0.85, "WBTC": 0.88, "CRV": 0.85}, 120.0, 0.015),
        ScenarioStep(2, "Mempool congestion & oracle lag (-30% ETH)", {"ETH": 0.70, "wstETH": 0.69, "WBTC": 0.74, "CRV": 0.70}, 4200.0, 0.045),
        ScenarioStep(3, "Peak crash (-45% ETH, 0-bid auctions)", {"ETH": 0.55, "wstETH": 0.54, "WBTC": 0.60, "CRV": 0.50}, 4800.0, 0.08),
    ],
    "nov_2022_crv": [
        ScenarioStep(1, "CRV borrow surge (-20% CRV)", {"ETH": 0.95, "wstETH": 0.95, "WBTC": 0.96, "CRV": 0.80}, 30.0, 0.03),
        ScenarioStep(2, "Thin DEX liquidity & spread (-40% CRV)", {"ETH": 0.88, "wstETH": 0.88, "WBTC": 0.90, "CRV": 0.60}, 60.0, 0.12),
        ScenarioStep(3, "CRV bad-debt event (-55% CRV)", {"ETH": 0.85, "wstETH": 0.84, "WBTC": 0.88, "CRV": 0.45}, 90.0, 0.18),
    ],
    "aug_2024_drop": [
        ScenarioStep(1, "Yen carry unwind (-12% ETH)", {"ETH": 0.88, "wstETH": 0.87, "WBTC": 0.90, "CRV": 0.85}, 25.0, 0.01),
        ScenarioStep(2, "Weekend liquidity gap (-24% ETH)", {"ETH": 0.76, "wstETH": 0.75, "WBTC": 0.82, "CRV": 0.70}, 45.0, 0.035),
    ],
    "instant_crash": [
        ScenarioStep(1, "Flash crash triggered (-28% ETH, -35% CRV)", {"ETH": 0.72, "wstETH": 0.71, "WBTC": 0.78, "CRV": 0.65}, 4100.0, 0.09),
    ],
}
