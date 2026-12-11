"""Application configuration loaded from environment variables."""

from functools import lru_cache
from typing import Literal

from pydantic import Field, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    """Global settings for the DeFi Protocol Risk Engine."""

    model_config = SettingsConfigDict(env_file=".env", env_file_encoding="utf-8", extra="ignore")

    # Data mode
    data_mode: Literal["demo", "live"] = "demo"

    # Live RPC URLs
    rpc_url_http: str = ""
    rpc_url_ws: str = ""
    rpc_url_http_fallback: str = ""
    rpc_url_ws_fallback: str = ""
    chain_id: int = 1
    start_block: int | None = None
    start_block_offset: int = 100
    finality_depth: int = 12
    rpc_max_requests_per_sec: float = 10.0
    getlogs_max_block_range: int = 10
    bootstrap_lookback_days: int = 7
    rpc_url_ethereum: str = ""
    rpc_url_arbitrum: str = ""
    rpc_url_base: str = ""
    ponder_start_block_ethereum: int = 19000000

    @field_validator("start_block", mode="before")
    @classmethod
    def _empty_to_none(cls, v: object) -> object:
        return None if v == "" else v

    @property
    def effective_rpc_http(self) -> str:
        return self.rpc_url_http or self.rpc_url_ethereum

    # Database
    database_url: str = (
        "postgresql+asyncpg://risk_user:risk_password_dev_only@localhost:5432/defi_risk"
    )
    database_url_sync: str = (
        "postgresql+psycopg://risk_user:risk_password_dev_only@localhost:5432/defi_risk"
    )
    ponder_schema: str = "ponder"

    # Redis
    redis_url: str = "redis://localhost:6379/0"

    # Health Factor tiers
    hf_tier_safe: float = 1.5
    hf_tier_watch: float = 1.2
    hf_tier_danger: float = 1.05

    # Composite score weights
    weight_oracle: float = 25.0
    weight_liquidity: float = 20.0
    weight_concentration: float = 15.0
    weight_cascade: float = 25.0
    weight_near_liquidation: float = 15.0

    # Write volume control & TimescaleDB
    trajectory_hf_epsilon: float = 0.01
    trajectory_max_interval_seconds: int = 300
    timescale_retention_days: int = 90
    timescale_compression_days: int = 7

    # Latency & Reorg
    warm_interval_seconds: int = 20
    cold_interval_seconds: int = 300
    reorg_finality_depth: int = 12

    # API & Security
    api_host: str = "0.0.0.0"
    api_port: int = 8000
    cors_origins: str = "http://localhost:5173,http://localhost:3000,http://localhost:8080"
    api_keys: str = "dev-admin-key:read,simulate,admin,agent;dev-read-key:read"
    rate_limit_read_per_min: int = 120
    rate_limit_simulate_per_min: int = 10

    # Risk Copilot Agent
    agent_engine: str = ""  # "llm" | "rules" (auto-defaults to llm if LLM_API_KEY is set)
    llm_provider: str = "gemini"  # gemini|groq|openrouter|openai_compatible|anthropic|ollama|offline
    llm_model: str = "gemini-3.5-flash-lite"
    llm_base_url: str = ""
    llm_api_key: str = ""
    llm_timeout_seconds: float = 20.0
    llm_max_tokens: int = 800
    llm_temperature: float = 0.2
    agent_api_base_url: str = "http://localhost:8000"
    agent_retention_days: int = 30
    agent_rate_limit_per_min: int = 20
    agent_rate_limit_per_day: int = 200
    agent_max_message_len: int = 1000
    agent_request_timeout_s: float = 20.0
    agent_temperature: float = 0.2
    agent_debug: bool = False

    @property
    def effective_agent_engine(self) -> str:
        eng = self.agent_engine.strip().lower()
        if eng in ("llm", "rules"):
            return eng
        if self.llm_provider.strip().lower() == "offline":
            return "rules"
        if self.llm_api_key.strip() or self.llm_provider.strip().lower() == "ollama":
            return "llm"
        return "rules"

    @property
    def effective_llm_timeout(self) -> float:
        return self.llm_timeout_seconds or self.agent_request_timeout_s

    @property
    def effective_llm_temperature(self) -> float:
        return self.llm_temperature if self.llm_temperature is not None else self.agent_temperature

    # Alerting channels (with env var aliases for convenience)
    alert_webhook_url: str = ""
    alert_webhook_secret: str = "dev-webhook-hmac-secret"
    alert_discord_webhook_url: str = ""
    discord_webhook_url: str = ""
    alert_telegram_bot_token: str = ""
    telegram_bot_token: str = ""
    alert_telegram_chat_id: str = ""
    telegram_chat_id: str = ""
    telegram_mode: str = "polling"  # polling | webhook
    telegram_webhook_secret: str = ""
    telegram_send_alarm_audio: bool = False
    telegram_rate_limit_per_sec: float = 25.0
    alarm_repeat_interval_minutes: int = 2
    alarm_repeat_cap: int = 10
    alarm_callback_secret: str = "dev-alarm-callback-secret"
    dashboard_base_url: str = "http://localhost:5173"
    api_public_base_url: str = "http://localhost:8000"
    alert_pagerduty_routing_key: str = ""
    ntfy_topic: str = ""
    ntfy_server: str = "https://ntfy.sh"
    ntfy_token: str = ""
    smtp_host: str = ""
    smtp_port: int = 587
    smtp_user: str = ""
    smtp_password: str = ""
    alert_email_to: str = ""
    vapid_public_key: str = ""
    vapid_private_key: str = ""
    vapid_subject: str = "mailto:alerts@defirisk.local"
    twilio_account_sid: str = ""
    twilio_auth_token: str = ""
    twilio_from: str = ""
    alert_phone_to: str = ""
    alert_timezone: str = "Asia/Kolkata"
    alert_quiet_hours_start: str = "23:00"
    alert_quiet_hours_end: str = "07:00"
    allow_demo_external_alerts: bool = False
    alert_channel_rate_per_min: int = 20

    @property
    def effective_telegram_token(self) -> str:
        return self.alert_telegram_bot_token or self.telegram_bot_token

    @property
    def effective_telegram_chat_id(self) -> str:
        ids = self.effective_telegram_chat_ids
        return ids[0] if ids else ""

    @property
    def effective_telegram_chat_ids(self) -> list[str]:
        raw = self.alert_telegram_chat_id or self.telegram_chat_id
        return [c.strip() for c in raw.split(",") if c.strip()]

    @property
    def effective_discord_url(self) -> str:
        return self.alert_discord_webhook_url or self.discord_webhook_url

    # Alert cooldowns (seconds)
    alert_cooldown_info: int = 300
    alert_cooldown_warning: int = 120
    alert_cooldown_critical: int = 60

    # Demo feeder
    demo_position_count: int = 20000
    demo_tick_interval_ms: int = 1500
    demo_seed: int = 42

    # Logging
    log_level: str = Field(default="INFO")

    @property
    def cors_origin_list(self) -> list[str]:
        return [o.strip() for o in self.cors_origins.split(",") if o.strip()]

    @property
    def parsed_api_keys(self) -> dict[str, set[str]]:
        result: dict[str, set[str]] = {}
        for entry in self.api_keys.split(";"):
            entry = entry.strip()
            if not entry or ":" not in entry:
                continue
            key, scopes = entry.split(":", 1)
            result[key.strip()] = {s.strip() for s in scopes.split(",") if s.strip()}
        return result


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    """Return cached application settings."""
    return Settings()


_RUNTIME_DATA_MODE: str | None = None


def get_active_mode() -> str:
    """Return active data mode ('demo' or 'live'), supporting runtime switching."""
    if _RUNTIME_DATA_MODE in ("demo", "live"):
        return _RUNTIME_DATA_MODE
    return get_settings().data_mode


def set_active_mode(mode: str) -> str:
    """Set runtime active data mode ('demo' or 'live')."""
    global _RUNTIME_DATA_MODE
    if mode not in ("demo", "live"):
        raise ValueError(f"Invalid mode: {mode}")
    _RUNTIME_DATA_MODE = mode
    return mode
