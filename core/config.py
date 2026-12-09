"""Runtime configuration, read from environment variables and validated at startup.

No secret has a default value. Production mode fails closed when it is not
configured safely. See `.env.example` for the documented variable names.
"""
from __future__ import annotations

import os
import pathlib
from dataclasses import dataclass, field

PROJECT_ROOT = pathlib.Path(__file__).resolve().parents[1]
DEFAULT_DB = PROJECT_ROOT / "data" / "private" / "trikal.sqlite3"
ENVIRONMENTS = ("local", "test", "production")
MIN_TOKEN_LENGTH = 32


class ConfigError(RuntimeError):
    pass


def _flag(value: str | None, default: bool) -> bool:
    if value is None or value.strip() == "":
        return default
    if value.strip().lower() in ("1", "true", "yes", "on"):
        return True
    if value.strip().lower() in ("0", "false", "no", "off"):
        return False
    raise ConfigError(f"Boolean setting must be true or false, got {value!r}")


@dataclass(frozen=True)
class Settings:
    app_env: str = "local"
    db_path: pathlib.Path = DEFAULT_DB
    api_token: str | None = None
    max_upload_bytes: int = 10_000_000
    allowed_hosts: tuple[str, ...] = field(default=("localhost", "127.0.0.1"))
    enable_url_ingestion: bool = False
    enable_worker: bool = False
    enable_scheduler: bool = False
    enable_media: bool = False
    rate_limit_per_minute: int = 600
    parser_timeout_seconds: float = 60.0

    def __post_init__(self) -> None:
        if self.app_env not in ENVIRONMENTS:
            raise ConfigError(f"APP_ENV must be one of {ENVIRONMENTS}, got {self.app_env!r}")
        if self.api_token is not None and len(self.api_token) < MIN_TOKEN_LENGTH:
            raise ConfigError(f"TRIKAL_API_TOKEN must be at least {MIN_TOKEN_LENGTH} characters")
        if self.app_env == "production" and not self.api_token:
            raise ConfigError("APP_ENV=production requires TRIKAL_API_TOKEN")
        if not 1 <= self.max_upload_bytes <= 200_000_000:
            raise ConfigError("MAX_UPLOAD_BYTES must be between 1 and 200000000")
        if not 0 <= self.rate_limit_per_minute <= 100_000:
            raise ConfigError("RATE_LIMIT_PER_MINUTE must be between 0 (off) and 100000")
        if not 1 <= self.parser_timeout_seconds <= 600:
            raise ConfigError("PARSER_TIMEOUT_SECONDS must be between 1 and 600")

    @property
    def auth_mode(self) -> str:
        return "bearer-token" if self.api_token else "loopback-only (no token)"

    @classmethod
    def from_env(cls) -> "Settings":
        env = os.environ
        hosts = tuple(h.strip() for h in env.get("ALLOWED_HOSTS", "localhost,127.0.0.1").split(",")
                      if h.strip())
        for extra in (env.get("RAILWAY_PUBLIC_DOMAIN"), env.get("RAILWAY_PRIVATE_DOMAIN")):
            if extra and extra.strip() and extra.strip() not in hosts:   # Railway sets these for its own URL
                hosts += (extra.strip(),)
        try:
            max_upload = int(env.get("MAX_UPLOAD_BYTES", "10000000"))
        except ValueError as exc:
            raise ConfigError("MAX_UPLOAD_BYTES must be an integer") from exc
        app_env = env.get("APP_ENV", "local")
        try:
            parser_timeout = float(env.get("PARSER_TIMEOUT_SECONDS", "60"))
        except ValueError as exc:
            raise ConfigError("PARSER_TIMEOUT_SECONDS must be a number") from exc
        try:
            rate_limit = int(env.get("RATE_LIMIT_PER_MINUTE", "600"))
        except ValueError as exc:
            raise ConfigError("RATE_LIMIT_PER_MINUTE must be an integer") from exc
        return cls(
            rate_limit_per_minute=rate_limit,
            enable_url_ingestion=_flag(env.get("ENABLE_URL_INGESTION"), False),
            enable_worker=_flag(env.get("ENABLE_WORKER"), app_env != "test"),
            enable_scheduler=_flag(env.get("ENABLE_SCHEDULER"), app_env != "test"),
            enable_media=_flag(env.get("ENABLE_MEDIA"), False),
            parser_timeout_seconds=parser_timeout,
            app_env=app_env,
            db_path=pathlib.Path(env.get("TRIKAL_DB") or DEFAULT_DB),
            api_token=env.get("TRIKAL_API_TOKEN") or None,
            max_upload_bytes=max_upload,
            allowed_hosts=hosts,
        )
