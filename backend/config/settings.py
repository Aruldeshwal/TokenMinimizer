"""Application settings loaded from environment variables and .env."""

from pathlib import Path

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    """Runtime configuration for the TokenMinimizer backend."""

    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )

    DATA_DIR: Path = Path("./data")
    DATABASE_URL: str = "sqlite:///./state/finops.db"
    CORS_ORIGINS: str = "http://localhost:3000"
    PROMPT_HASH_SALT: str = "dev-salt-change-me"
    RULES_CONFIG: Path = Path("./config/rules.yaml")
    WINDOW_DAYS: int = 30
    SEED: int = 42

    @property
    def cors_origins_list(self) -> list[str]:
        """Return parsed CORS origins as a stripped list."""
        return [origin.strip() for origin in self.CORS_ORIGINS.split(",") if origin.strip()]


settings = Settings()
