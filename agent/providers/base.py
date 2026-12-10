"""Base classes for Risk Copilot LLM providers."""

from abc import ABC, abstractmethod
from collections.abc import Awaitable, Callable
from typing import Any

from pydantic import BaseModel, Field

StatusCallback = Callable[[str], Awaitable[None]]


class AgentReply(BaseModel):
    text: str
    provider: str
    engine: str = "rules"
    tool_traces: list[dict[str, Any]] = Field(default_factory=list)
    tool_outputs: list[Any] = Field(default_factory=list)
    rich_blocks: list[dict[str, Any]] = Field(default_factory=list)
    proposed_action: dict[str, Any] | None = None
    fallback_notice: str | None = None


class LLMProvider(ABC):
    name: str

    @abstractmethod
    async def answer(
        self,
        message: str,
        page_context: dict[str, Any],
        api_key: str,
        data_mode: str = "demo",
    ) -> AgentReply:
        """Execute tool-calling loop and return grounded reply."""
