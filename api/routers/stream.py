"""Server-Sent Events (SSE) live stream for risk updates and alerts."""

import asyncio
import json
from collections.abc import AsyncGenerator
from datetime import UTC, datetime

from fastapi import APIRouter, Request
from sse_starlette.sse import EventSourceResponse

from api.auth import RequireRead

router = APIRouter(prefix="/v1", tags=["stream"])
STREAM_UPDATES = "stream:updates"


@router.get("/stream")
async def stream_updates(
    request: Request,
    api_key: str = RequireRead,
) -> EventSourceResponse:
    """SSE endpoint streaming live risk updates and alerts."""
    redis_client = getattr(request.app.state, "redis", None)

    async def event_generator() -> AsyncGenerator[dict[str, str], None]:
        last_id = "$"
        yield {
            "event": "connected",
            "data": json.dumps({"status": "connected", "as_of": datetime.now(UTC).isoformat()}),
        }
        while True:
            if await request.is_disconnected():
                break
            if redis_client is not None:
                try:
                    entries = await redis_client.xread({STREAM_UPDATES: last_id}, count=20, block=3000)
                    if entries:
                        for _stream, msgs in entries:
                            for msg_id, fields in msgs:
                                last_id = msg_id
                                yield {"event": "update", "data": fields.get("data", "{}")}
                        continue
                except Exception:
                    pass
            # Heartbeat every 3s if no new events
            yield {
                "event": "heartbeat",
                "data": json.dumps({"as_of": datetime.now(UTC).isoformat()}),
            }
            await asyncio.sleep(3.0)

    return EventSourceResponse(event_generator())
