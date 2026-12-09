"""Per-request data mode resolution ('live' | 'demo') from header or query param."""

from typing import Annotated, Literal

from fastapi import Depends, HTTPException, Query, Request, status

from risk_engine.config import get_active_mode

DataMode = Literal["demo", "live"]


def resolve_request_mode(
    request: Request,
    mode: str | None = Query(default=None, description="Optional data mode override ('live' or 'demo')"),
) -> DataMode:
    """Resolve data mode from X-Data-Mode header -> ?mode= query param -> server default."""
    raw = request.headers.get("X-Data-Mode") or mode or get_active_mode()
    normalized = raw.strip().lower()
    if normalized not in ("demo", "live"):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Invalid data mode '{raw}'. Expected 'live' or 'demo'.",
        )
    return normalized  # type: ignore[return-value]


RequestMode = Annotated[DataMode, Depends(resolve_request_mode)]
