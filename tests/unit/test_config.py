"""Settings read ~/.memorai/config.toml, and env vars win over it."""

from __future__ import annotations

from pathlib import Path

from pydantic_settings import SettingsConfigDict

from memorai.config import Settings


def _settings_class(toml_file: Path) -> type[Settings]:
    class TestSettings(Settings):
        model_config = SettingsConfigDict(
            env_prefix="MEMORAI_TEST_",
            toml_file=str(toml_file),
            extra="ignore",
        )

    return TestSettings


def test_toml_values_override_defaults(tmp_path: Path) -> None:
    cfg = tmp_path / "config.toml"
    cfg.write_text('delivery_hour = 9\nollama_model = "tiny:1b"\n')

    settings = _settings_class(cfg)()

    assert settings.delivery_hour == 9
    assert settings.ollama_model == "tiny:1b"


def test_env_var_overrides_toml(tmp_path: Path, monkeypatch) -> None:
    cfg = tmp_path / "config.toml"
    cfg.write_text("delivery_hour = 9\n")
    monkeypatch.setenv("MEMORAI_TEST_DELIVERY_HOUR", "11")

    settings = _settings_class(cfg)()

    assert settings.delivery_hour == 11


def test_missing_toml_uses_defaults(tmp_path: Path) -> None:
    settings = _settings_class(tmp_path / "missing.toml")()

    assert settings.delivery_hour == 8
    assert settings.retention_window_days == 7
