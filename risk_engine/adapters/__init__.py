"""Protocol adapter registry."""

from risk_engine.adapters.aave_v3 import AaveV3Adapter
from risk_engine.adapters.base import Position, ProtocolAdapter
from risk_engine.adapters.compound_v3 import CompoundV3Adapter
from risk_engine.adapters.maker import MakerAdapter
from risk_engine.adapters.morpho_blue import MorphoBlueAdapter

ADAPTERS: dict[str, ProtocolAdapter] = {
    "aave_v3": AaveV3Adapter(),
    "compound_v3": CompoundV3Adapter(),
    "maker": MakerAdapter(),
    "morpho_blue": MorphoBlueAdapter(),
}


def get_adapter(protocol_id: str) -> ProtocolAdapter:
    """Retrieve adapter instance by protocol_id."""
    if protocol_id not in ADAPTERS:
        raise ValueError(f"Unsupported protocol_id: {protocol_id}")
    return ADAPTERS[protocol_id]


__all__ = [
    "ADAPTERS",
    "AaveV3Adapter",
    "CompoundV3Adapter",
    "MakerAdapter",
    "MorphoBlueAdapter",
    "Position",
    "ProtocolAdapter",
    "get_adapter",
]
