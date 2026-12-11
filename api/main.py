"""FastAPI application entrypoint for DeFi Protocol Risk Engine."""

from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from datetime import UTC, datetime

import redis.asyncio as aioredis
from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from prometheus_client import make_asgi_app
from sqlalchemy import text

from api.routers import alerts, oracles, positions, protocols, settings, simulations, stream
from api.schemas import HealthResponse
from risk_engine.config import get_settings
from risk_engine.db import Base, get_async_engine, get_async_session_factory
from risk_engine.logging_config import setup_logging

logger = setup_logging("api", get_settings().log_level)


@asynccontextmanager
async def lifespan(app: FastAPI) -> AsyncIterator[None]:
    cfg = get_settings()
    app.state.session_factory = get_async_session_factory()
    if cfg.database_url.startswith("sqlite"):
        engine = get_async_engine()
        async with engine.begin() as conn:
            await conn.run_sync(Base.metadata.create_all)
            for tbl in ("alert_rules", "simulation_jobs", "alert_deliveries"):
                cols = (await conn.execute(text(f"PRAGMA table_info({tbl})"))).fetchall()
                col_names = {c[1] for c in cols}
                if "data_source" not in col_names:
                    await conn.execute(
                        text(f"ALTER TABLE {tbl} ADD COLUMN data_source VARCHAR(16) NOT NULL DEFAULT 'demo'")
                    )
                if tbl == "alert_deliveries" and "latency_ms" not in col_names:
                    await conn.execute(
                        text("ALTER TABLE alert_deliveries ADD COLUMN latency_ms FLOAT NOT NULL DEFAULT 0.0")
                    )
        from demo.local_seed import seed_local_demo

        await seed_local_demo(app.state.session_factory)
    try:
        app.state.redis = aioredis.from_url(cfg.redis_url, decode_responses=True)
        await app.state.redis.ping()
    except Exception as exc:
        logger.warning("Redis unavailable at startup: %s", exc)
        app.state.redis = None
    yield
    if getattr(app.state, "redis", None) is not None:
        await app.state.redis.aclose()


def create_app() -> FastAPI:
    cfg = get_settings()
    app = FastAPI(
        title="DeFi Protocol Risk Engine API",
        version="1.0.0",
        description="Real-time on-chain risk monitoring platform for DeFi lending protocols.",
        docs_url="/docs",
        lifespan=lifespan,
    )

    app.add_middleware(
        CORSMiddleware,
        allow_origins=cfg.cors_origin_list,
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )

    app.include_router(protocols.router)
    app.include_router(positions.router)
    app.include_router(simulations.router)
    app.include_router(oracles.router)
    app.include_router(alerts.router)
    app.include_router(settings.router)
    app.include_router(stream.router)

    # Mount Prometheus /metrics
    metrics_app = make_asgi_app()
    app.mount("/metrics", metrics_app)

    @app.get("/v1/health", response_model=HealthResponse, tags=["ops"])
    async def health() -> HealthResponse:
        now = datetime.now(UTC)
        db_ok = False
        redis_ok = False
        try:
            async with app.state.session_factory() as session:
                await session.execute(text("SELECT 1"))
            db_ok = True
        except Exception:
            db_ok = False
        if getattr(app.state, "redis", None) is not None:
            try:
                await app.state.redis.ping()
                redis_ok = True
            except Exception:
                redis_ok = False
        return HealthResponse(
            as_of=now,
            data_freshness_seconds=0.0,
            status="ok" if (db_ok and redis_ok) else "degraded",
            data_mode=cfg.data_mode,
            db_ok=db_ok,
            redis_ok=redis_ok,
        )

    return app


app = create_app()
