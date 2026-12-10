"""FastAPI service for Risk Copilot (/agent)."""

import asyncio
import hashlib
import json
import time
import uuid
from collections import defaultdict
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager, suppress
from datetime import UTC, datetime
from typing import Any, Literal

import httpx
import redis.asyncio as aioredis
from fastapi import Depends, FastAPI, HTTPException, Request, status
from fastapi.middleware.cors import CORSMiddleware
from prometheus_client import make_asgi_app
from pydantic import BaseModel, Field
from sqlalchemy import select
from sse_starlette.sse import EventSourceResponse

from agent.db import ConversationModel, MessageModel, init_agent_db
from agent.grounding import (
    format_based_on,
    is_financial_advice_question,
    is_out_of_scope,
    redact_ungrounded_numbers,
)
from agent.metrics import AGENT_LATENCY_SECONDS, AGENT_MODE_REQUESTS_TOTAL, AGENT_REQUESTS_TOTAL
from agent.providers.external import run_llm_preflight, run_with_provider_or_fallback
from agent.security import detect_and_redact_secrets
from api.auth import require_scope
from risk_engine.config import get_settings
from risk_engine.db import AuditLogModel, get_async_session_factory
from risk_engine.logging_config import setup_logging

logger = setup_logging("agent", get_settings().log_level)
RequireAgent = Depends(require_scope("agent"))
_mem_min: dict[str, list[float]] = defaultdict(list)
_mem_day: dict[str, int] = defaultdict(int)


class ChatRequest(BaseModel):
    conversation_id: str | None = None
    message: str = Field(min_length=1, max_length=2000)
    page_context: dict[str, Any] = Field(default_factory=dict)
    language: str = "en"
    user_level: Literal["beginner", "advanced"] = "beginner"
    data_mode: Literal["demo", "live"] | None = None


def build_agent_cache_key(
    message: str,
    language: str,
    page_context: dict[str, Any],
    snapshot_version: str,
    provider: str,
    data_mode: str,
    engine: str = "rules",
) -> str:
    """Build deterministic cache key including normalized message, language, context, snapshot, mode, and engine."""
    norm_msg = " ".join(message.lower().split())
    raw = json.dumps(
        {
            "msg": norm_msg,
            "lang": language.lower().strip(),
            "ctx": page_context,
            "snap": snapshot_version,
            "provider": provider,
            "mode": data_mode,
            "engine": engine,
        },
        sort_keys=True,
    )
    return "agent:cache:" + hashlib.sha256(raw.encode("utf-8")).hexdigest()


class ConfirmActionRequest(BaseModel):
    action_type: str
    endpoint: str
    method: str = "POST"
    payload: dict[str, Any] = Field(default_factory=dict)


async def _enforce_agent_limits(request: Request, api_key: str) -> None:
    settings = get_settings()
    now = time.time()
    ip = request.client.host if request.client else "unknown"
    redis_client = getattr(request.app.state, "redis", None)

    for ident in (f"key:{api_key[:8]}", f"ip:{ip}"):
        min_key = f"agent:rl:min:{ident}:{int(now // 60)}"
        day_key = f"agent:rl:day:{ident}:{int(now // 86400)}"
        if redis_client is not None:
            try:
                c_min = await redis_client.incr(min_key)
                if c_min == 1:
                    await redis_client.expire(min_key, 65)
                c_day = await redis_client.incr(day_key)
                if c_day == 1:
                    await redis_client.expire(day_key, 86460)
                if c_min > settings.agent_rate_limit_per_min or c_day > settings.agent_rate_limit_per_day:
                    raise HTTPException(status_code=status.HTTP_429_TOO_MANY_REQUESTS, detail="Agent rate limit exceeded")
                continue
            except HTTPException:
                raise
            except Exception:
                pass

        hits = [t for t in _mem_min[min_key] if t >= now - 60.0]
        if len(hits) >= settings.agent_rate_limit_per_min or _mem_day[day_key] >= settings.agent_rate_limit_per_day:
            raise HTTPException(status_code=status.HTTP_429_TOO_MANY_REQUESTS, detail="Agent rate limit exceeded")
        hits.append(now)
        _mem_min[min_key] = hits
        _mem_day[day_key] += 1


@asynccontextmanager
async def lifespan(app: FastAPI) -> AsyncIterator[None]:
    cfg = get_settings()
    app.state.agent_session_factory = await init_agent_db()
    app.state.core_session_factory = get_async_session_factory()
    try:
        app.state.redis = aioredis.from_url(cfg.redis_url, decode_responses=True)
        await app.state.redis.ping()
    except Exception:
        app.state.redis = None
    app.state.preflight = await run_llm_preflight()
    yield
    if getattr(app.state, "redis", None) is not None:
        await app.state.redis.aclose()


def create_agent_app() -> FastAPI:
    cfg = get_settings()
    app = FastAPI(title="Risk Copilot Agent API", version="1.0.0", lifespan=lifespan)

    app.add_middleware(
        CORSMiddleware,
        allow_origins=cfg.cors_origin_list,
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )
    app.mount("/metrics", make_asgi_app())

    @app.get("/v1/agent/health")
    async def agent_health(request: Request) -> dict[str, Any]:
        preflight = getattr(request.app.state, "preflight", {"status": "unknown", "ok": True})
        return {
            "status": "ok",
            "engine": cfg.effective_agent_engine,
            "llm_provider": cfg.llm_provider,
            "llm_model": cfg.llm_model,
            "preflight": preflight,
            "data_mode": cfg.data_mode,
            "as_of": datetime.now(UTC).isoformat(),
        }

    @app.get("/v1/agent/conversations/{conversation_id}")
    async def get_conversation(conversation_id: str, request: Request, api_key: str = RequireAgent) -> dict[str, Any]:
        async with request.app.state.agent_session_factory() as session:
            msgs = (
                await session.execute(
                    select(MessageModel)
                    .where(MessageModel.conversation_id == conversation_id)
                    .order_by(MessageModel.id.asc())
                )
            ).scalars().all()
        return {
            "conversation_id": conversation_id,
            "messages": [
                {
                    "id": m.id,
                    "role": m.role,
                    "content": m.content,
                    "provider": m.provider,
                    "tool_traces": m.tool_traces,
                    "rich_blocks": m.rich_blocks,
                    "proposed_action": m.proposed_action,
                    "created_at": m.created_at.isoformat(),
                }
                for m in msgs
            ],
        }

    @app.post("/v1/agent/confirm")
    async def confirm_proposed_action(
        body: ConfirmActionRequest,
        request: Request,
        api_key: str = RequireAgent,
    ) -> dict[str, Any]:
        """Execute an explicitly confirmed write proposal and record audit log."""
        allowed_prefixes = ("/v1/alert-rules", "/v1/alerts/", "/v1/demo/crash")
        if not any(body.endpoint.startswith(p) for p in allowed_prefixes):
            raise HTTPException(status_code=400, detail="Unsupported action endpoint")

        req_mode = (request.headers.get("X-Data-Mode") or cfg.data_mode).strip().lower()
        if req_mode not in ("demo", "live"):
            req_mode = cfg.data_mode

        async with httpx.AsyncClient(base_url=cfg.agent_api_base_url.rstrip("/"), timeout=10.0) as client:
            r = await client.request(
                body.method.upper(),
                body.endpoint,
                headers={"X-API-Key": api_key, "X-Data-Mode": req_mode},
                json=body.payload,
            )
            r.raise_for_status()
            result = r.json()

        # Audit log
        try:
            async with request.app.state.core_session_factory() as session:
                session.add(
                    AuditLogModel(
                        actor=f"copilot:{api_key[:8]}",
                        action=f"copilot_confirm_{body.action_type}",
                        resource=body.endpoint,
                        details=body.payload,
                        created_at=datetime.now(UTC),
                    )
                )
                await session.commit()
        except Exception:
            pass

        return {"status": "executed", "result": result}

    @app.post("/v1/agent/chat")
    async def chat_stream(
        body: ChatRequest,
        request: Request,
        api_key: str = RequireAgent,
    ) -> EventSourceResponse:
        if len(body.message) > cfg.agent_max_message_len:
            raise HTTPException(status_code=400, detail=f"Message exceeds {cfg.agent_max_message_len} characters")
        await _enforce_agent_limits(request, api_key)

        conv_id = body.conversation_id or str(uuid.uuid4())
        found_secret, redacted_msg = detect_and_redact_secrets(body.message)
        raw_mode = request.headers.get("X-Data-Mode") or body.data_mode or cfg.data_mode
        req_mode = raw_mode.strip().lower() if raw_mode.strip().lower() in ("demo", "live") else cfg.data_mode

        async def event_stream() -> AsyncIterator[dict[str, str]]:
            t0 = time.perf_counter()
            if found_secret:
                warn_text = (
                    "⚠️ I detected what looks like a private key or seed phrase and did **not** process or store it. "
                    "Risk Copilot is strictly read-only and never needs private keys. Treat any exposed key or seed phrase as compromised and move funds to a new wallet."
                )
                yield {"event": "token", "data": json.dumps({"text": warn_text})}
                yield {"event": "done", "data": json.dumps({"conversation_id": conv_id, "provider": "security_guard", "data_source": req_mode})}
                return

            if is_out_of_scope(redacted_msg):
                redirect_text = (
                    "I'm **Risk Copilot**, focused on DeFi lending-protocol risk (Aave v3, Compound v3, MakerDAO/Sky, Morpho Blue), "
                    "wallet health factors, oracles, alerts, and crash simulations. Try asking: *\"Is the market safe right now?\"*\n\n"
                    f"{format_based_on([], req_mode)}"
                )
                yield {"event": "token", "data": json.dumps({"text": redirect_text})}
                yield {"event": "done", "data": json.dumps({"conversation_id": conv_id, "provider": "offline", "data_source": req_mode})}
                return

            # Check Redis cache for identical question + language + context + snapshot + mode
            redis_client = getattr(request.app.state, "redis", None)
            snapshot_ver = "static"
            if redis_client is not None:
                with suppress(Exception):
                    snapshot_ver = str((await redis_client.get(f"risk:last_warm_ts:{req_mode}")) or int(time.time() // 20))
            cache_key = build_agent_cache_key(
                redacted_msg,
                body.language,
                body.page_context,
                snapshot_ver,
                cfg.llm_provider,
                req_mode,
                cfg.effective_agent_engine,
            )
            if cfg.agent_debug:
                logger.info("Copilot request conv=%s mode=%s engine=%s cache_key=%s", conv_id, req_mode, cfg.effective_agent_engine, cache_key[:28])

            reply_dict: dict[str, Any] | None = None
            if redis_client is not None:
                try:
                    cached = await redis_client.get(cache_key)
                    if cached:
                        reply_dict = json.loads(cached)
                        if cfg.agent_debug:
                            logger.info("Copilot cache HIT key=%s", cache_key[:28])
                except Exception:
                    pass

            if reply_dict is None:
                history: list[dict[str, Any]] = []
                try:
                    async with request.app.state.agent_session_factory() as session:
                        prev_msgs = (
                            await session.execute(
                                select(MessageModel)
                                .where(MessageModel.conversation_id == conv_id)
                                .order_by(MessageModel.id.asc())
                            )
                        ).scalars().all()
                        history = [
                            {
                                "role": m.role,
                                "content": m.content,
                                "data_source": (m.tool_traces[0].get("data_source", req_mode) if m.tool_traces else req_mode),
                            }
                            for m in prev_msgs[-10:]
                        ]
                except Exception:
                    history = []

                status_queue: asyncio.Queue[str | None] = asyncio.Queue()

                async def _on_status(msg_text: str) -> None:
                    await status_queue.put(msg_text)

                async def _run_reply() -> Any:
                    try:
                        return await run_with_provider_or_fallback(
                            redacted_msg,
                            body.page_context,
                            api_key=api_key,
                            data_mode=req_mode,
                            language=body.language,
                            user_level=body.user_level,
                            history=history,
                            status_cb=_on_status,
                        )
                    finally:
                        await status_queue.put(None)

                reply_task = asyncio.create_task(_run_reply())
                while True:
                    st = await status_queue.get()
                    if st is None:
                        break
                    yield {"event": "status", "data": json.dumps({"text": st})}
                reply = await reply_task

                # Grounding check: selectively blank only unverified numbers
                if reply.provider != "offline" and reply.tool_outputs:
                    cleaned_text, bad_nums = redact_ungrounded_numbers(reply.text, reply.tool_outputs)
                    if bad_nums:
                        logger.warning("Blanked ungrounded numbers %s in %s reply", bad_nums, reply.provider)
                        reply.text = cleaned_text

                final_text = reply.text
                if reply.fallback_notice:
                    final_text = f"*{reply.fallback_notice}*\n\n{final_text}"
                if is_financial_advice_question(redacted_msg):
                    final_text += "\n\n*This is risk analytics, not financial advice.*"
                final_text += f"\n\n_{format_based_on(reply.tool_traces, req_mode)}_"

                reply_dict = {
                    "text": final_text,
                    "provider": reply.provider,
                    "engine": reply.engine,
                    "tool_traces": reply.tool_traces,
                    "rich_blocks": reply.rich_blocks,
                    "proposed_action": reply.proposed_action,
                }
                if redis_client is not None and not reply.proposed_action:
                    with suppress(Exception):
                        await redis_client.set(cache_key, json.dumps(reply_dict), ex=15)

            # Persist conversation & messages
            try:
                async with request.app.state.agent_session_factory() as session:
                    conv = (
                        await session.execute(select(ConversationModel).where(ConversationModel.id == conv_id))
                    ).scalars().first()
                    if conv is None:
                        session.add(ConversationModel(id=conv_id, api_key_prefix=api_key[:8]))
                    session.add(
                        MessageModel(conversation_id=conv_id, role="user", content=redacted_msg, provider="user")
                    )
                    session.add(
                        MessageModel(
                            conversation_id=conv_id,
                            role="assistant",
                            content=reply_dict["text"],
                            provider=reply_dict["provider"],
                            tool_traces=reply_dict["tool_traces"],
                            rich_blocks=reply_dict["rich_blocks"],
                            proposed_action=reply_dict["proposed_action"],
                        )
                    )
                    await session.commit()
            except Exception as exc:
                logger.warning("Failed persisting conversation: %s", exc)

            # Stream response chunks smoothly
            words = reply_dict["text"].split(" ")
            for i in range(0, len(words), 6):
                chunk = " ".join(words[i : i + 6]) + (" " if i + 6 < len(words) else "")
                yield {"event": "token", "data": json.dumps({"text": chunk})}
                await asyncio.sleep(0.01)

            if reply_dict["tool_traces"]:
                yield {"event": "tool_traces", "data": json.dumps(reply_dict["tool_traces"])}
            if reply_dict["rich_blocks"]:
                yield {"event": "rich_blocks", "data": json.dumps(reply_dict["rich_blocks"])}
            if reply_dict["proposed_action"]:
                yield {"event": "proposed_action", "data": json.dumps(reply_dict["proposed_action"])}

            AGENT_REQUESTS_TOTAL.labels(provider=reply_dict["provider"], status="ok").inc()
            AGENT_MODE_REQUESTS_TOTAL.labels(
                engine=reply_dict.get("engine", "rules"),
                provider=reply_dict["provider"],
                data_source=req_mode,
                status="ok",
            ).inc()
            AGENT_LATENCY_SECONDS.observe(time.perf_counter() - t0)
            yield {
                "event": "done",
                "data": json.dumps(
                    {
                        "conversation_id": conv_id,
                        "provider": reply_dict["provider"],
                        "engine": reply_dict.get("engine", "rules"),
                        "data_source": req_mode,
                    }
                ),
            }

        return EventSourceResponse(event_stream())

    return app


app = create_agent_app()
