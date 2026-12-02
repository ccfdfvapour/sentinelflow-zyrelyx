import os
from dataclasses import dataclass, field
from pathlib import Path


@dataclass
class Settings:
    database: Path = field(
        default_factory=lambda: Path(
            os.getenv("SENTINELFLOW_DB", "data/sentinelflow.sqlite3")
        )
    )
    api_token: str = field(
        default_factory=lambda: os.getenv("SENTINELFLOW_API_TOKEN", "")
    )
    origins: list[str] = field(
        default_factory=lambda: os.getenv(
            "SENTINELFLOW_ORIGINS",
            "http://localhost:5173,http://127.0.0.1:5173,http://localhost:8000,http://127.0.0.1:8000,http://localhost:8787,http://127.0.0.1:8787,http://localhost:8080,http://127.0.0.1:8080",
        ).split(",")
    )
    max_active_runs: int = 4
    sandbox_timeout: float = 20.0
    max_attempts: int = 3
    allow_private_llm: bool = field(
        default_factory=lambda: os.getenv("SENTINELFLOW_ALLOW_PRIVATE_LLM", "0") == "1"
    )
    llm_base_url: str = field(
        default_factory=lambda: os.getenv("LLM_BASE_URL", "https://api.openai.com/v1")
    )
    llm_model: str = field(
        default_factory=lambda: os.getenv("LLM_MODEL", "gpt-4o-mini")
    )
    llm_api_key: str = field(default_factory=lambda: os.getenv("LLM_API_KEY", ""))
