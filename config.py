"""Runtime configuration for the contract review system.

All settings are environment-driven (see ``.env.example``). The module is
side-effect free apart from a ``load_dotenv()`` call so that ``run.py`` can
import it before any agent is constructed.
"""
from __future__ import annotations

import logging
import os
from dataclasses import dataclass

from dotenv import load_dotenv

load_dotenv()


def _bool(name: str, default: bool) -> bool:
    raw = os.getenv(name)
    if raw is None:
        return default
    return raw.strip().lower() in {"1", "true", "yes", "y", "on"}


@dataclass(frozen=True)
class Settings:
    llm_provider: str
    google_api_key: str | None
    gemini_model: str
    openai_api_key: str | None
    openai_model: str
    parallel_agents: bool
    use_deep_agent_supervisor: bool
    log_level: str

    @property
    def llm_enabled(self) -> bool:
        if self.llm_provider == "google":
            return bool(self.google_api_key)
        if self.llm_provider == "openai":
            return bool(self.openai_api_key)
        return False


def load_settings() -> Settings:
    provider = (os.getenv("LLM_PROVIDER") or "fallback").strip().lower()
    if provider not in {"google", "openai", "fallback"}:
        provider = "fallback"

    return Settings(
        llm_provider=provider,
        google_api_key=os.getenv("GOOGLE_API_KEY") or None,
        gemini_model=os.getenv("GEMINI_MODEL") or "gemini-2.5-flash-lite",
        openai_api_key=os.getenv("OPENAI_API_KEY") or None,
        openai_model=os.getenv("OPENAI_MODEL") or "gpt-4o-mini",
        parallel_agents=_bool("PARALLEL_AGENTS", True),
        use_deep_agent_supervisor=_bool("USE_DEEP_AGENT_SUPERVISOR", False),
        log_level=(os.getenv("LOG_LEVEL") or "INFO").upper(),
    )


def configure_logging(settings: Settings) -> None:
    logging.basicConfig(
        level=getattr(logging, settings.log_level, logging.INFO),
        format="%(asctime)s %(levelname)s [%(name)s] %(message)s",
    )


SETTINGS = load_settings()
configure_logging(SETTINGS)
