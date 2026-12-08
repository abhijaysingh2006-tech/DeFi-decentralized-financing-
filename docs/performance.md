# Performance & Latency Benchmarks

Measured on local Python 3.13 / NumPy 2.5 environment using `tests/benchmarks.py` at **50,000 positions**:

| Path | Target | Measured (50k positions) | Notes |
| :--- | :--- | :--- | :--- |
| **HOT** (adapter + trajectory check) | `< 3.0s` | **0.080 ms** / event | Incremental update of affected positions only |
| **WARM** (concentration + composite) | `< 15.0s` | **0.043 s** | Vectorized NumPy HHI, top-k, and composite score |
| **COLD** (full cascade simulation) | `< 5.0s` | **1.087 s** | Full iterative liquidation + DEX slippage loop |

To re-run benchmarks:
```bash
python tests/benchmarks.py
```
