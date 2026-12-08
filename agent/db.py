"""Conversation and message persistence in the `agent` schema (SQLite-compatible)."""

from datetime import UTC, datetime, timedelta
from typing import Any

from sqlalchemy import JSON, DateTime, ForeignKey, Integer, String, Text, delete, text
from sqlalchemy.ext.asyncio import AsyncAttrs, AsyncSession, async_sessionmaker, create_async_engine
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column

from risk_engine.config import get_settings


def utcnow() -> datetime:
    return datetime.now(UTC)


class AgentBase(AsyncAttrs, DeclarativeBase):
    """Base for agent persistence tables."""


class ConversationModel(AgentBase):
    __tablename__ = "agent_conversations"

    id: Mapped[str] = mapped_column(String(64), primary_key=True)
    api_key_prefix: Mapped[str] = mapped_column(String(16), nullable=False, default="anon")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=utcnow)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=utcnow, onupdate=utcnow)


class MessageModel(AgentBase):
    __tablename__ = "agent_messages"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    conversation_id: Mapped[str] = mapped_column(
        String(64), ForeignKey("agent_conversations.id", ondelete="CASCADE"), index=True, nullable=False
    )
    role: Mapped[str] = mapped_column(String(16), nullable=False)  # user, assistant
    content: Mapped[str] = mapped_column(Text, nullable=False)
    provider: Mapped[str] = mapped_column(String(32), nullable=False, default="offline")
    tool_traces: Mapped[list[dict[str, Any]]] = mapped_column(JSON, nullable=False, default=list)
    rich_blocks: Mapped[list[dict[str, Any]]] = mapped_column(JSON, nullable=False, default=list)
    proposed_action: Mapped[dict[str, Any] | None] = mapped_column(JSON, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=utcnow)


async def init_agent_db() -> async_sessionmaker[AsyncSession]:
    settings = get_settings()
    engine = create_async_engine(settings.database_url, pool_pre_ping=True)
    async with engine.begin() as conn:
        if not settings.database_url.startswith("sqlite"):
            await conn.execute(text("CREATE SCHEMA IF NOT EXISTS agent"))
        await conn.run_sync(AgentBase.metadata.create_all)
    return async_sessionmaker(engine, expire_on_commit=False)


async def prune_old_conversations(session: AsyncSession, retention_days: int) -> int:
    cutoff = datetime.now(UTC) - timedelta(days=retention_days)
    res = await session.execute(
        delete(ConversationModel).where(ConversationModel.updated_at < cutoff)
    )
    await session.commit()
    return int(res.rowcount or 0)
