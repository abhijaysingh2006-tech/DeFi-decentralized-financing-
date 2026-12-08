# Ethereum Mainnet Oracle & DEX Feeds (v1)

All Chainlink feeds are verified at indexer startup via `decimals()` and `description()`.

| Asset | Chainlink Aggregator (Mainnet) | Decimals | Heartbeat | Deviation | Primary DEX Reference |
| :--- | :--- | :--- | :--- | :--- | :--- |
| **ETH** | `0x5f4eC3Df9cbd43714FE2740f5E3616155c5b8419` | 8 | 3600s | 0.5% | Uniswap v3 USDC/ETH (`0x88e6A0c2dDD26FEEb64F039a2c41296FcB3f5640`) |
| **WBTC** | `0xF4030086522a5bEEa4988F8cA5B36dbC97BeE88c` | 8 | 3600s | 1.0% | Uniswap v3 WBTC/ETH (`0xCBCdF9626bC03E24f779434178A73a0B4bad62eD`) |
| **wstETH** | `0xCfE54B5cD566aB89272946F602D76Ea879CAb4a8` | 8 | 3600s | 0.5% | Curve stETH/ETH (`0xDC24316b9AE028F1497c275EB9192a3Ea0f67022`) |
| **CRV** | `0xCd627aA160A6fA45Eb793D19Ef54f5062F20f33f` | 8 | 3600s | 2.0% | Curve Tricrypto / CRV-ETH (`0x8301AE4fc9c624d1D396cbDAa1ed877821D7C511`) |
| **USDC** | `0x8fFfFfd4AfB6115b954Bd326cbe7B4BA576818f6` | 8 | 86400s | 0.25% | Curve 3pool (`0xbEbc44782C7dB0a1A60Cb6fe97d0b483032FF1C7`) |
