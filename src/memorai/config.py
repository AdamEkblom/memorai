"""Application configuration via Pydantic Settings."""

from __future__ import annotations

from pathlib import Path

from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_prefix="MEMORAI_",
        toml_file=str(Path.home() / ".memorai" / "config.toml"),
        toml_file_encoding="utf-8",
        extra="ignore",
    )

    graph_db_path: Path = Field(default=Path.home() / ".memorai" / "memorai.lbug")

    data_dir: Path = Field(default=Path.home() / ".memorai")
    images_dir: Path = Field(default=Path.home() / ".memorai" / "images")
    db_path: Path = Field(default=Path.home() / ".memorai" / "memorai.db")

    ollama_base_url: str = Field(default="http://localhost:11434")
    ollama_model: str = Field(default="gemma4:e4b")

    delivery_hour: int = Field(default=8, ge=0, le=23)
    retention_window_days: int = Field(default=7, ge=1)


settings = Settings()
