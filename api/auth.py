"""Scoped API-key authentication dependency."""

from fastapi import Depends, Header, HTTPException, Query, status

from risk_engine.config import get_settings


def require_scope(scope: str):
    """Dependency factory enforcing X-API-Key (or ?api_key= for SSE) and required scope."""

    async def _check(
        x_api_key: str | None = Header(default=None, alias="X-API-Key"),
        api_key_query: str | None = Query(default=None, alias="api_key"),
    ) -> str:
        key = x_api_key or api_key_query
        if not key:
            raise HTTPException(
                status_code=status.HTTP_401_UNAUTHORIZED,
                detail="Missing API key (provide X-API-Key header)",
            )
        keys = get_settings().parsed_api_keys
        scopes = keys.get(key)
        if scopes is None:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="Invalid API key",
            )
        if scope not in scopes and "admin" not in scopes:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail=f"API key lacks required scope: {scope}",
            )
        return key

    return _check


RequireRead = Depends(require_scope("read"))
RequireSimulate = Depends(require_scope("simulate"))
RequireAdmin = Depends(require_scope("admin"))
