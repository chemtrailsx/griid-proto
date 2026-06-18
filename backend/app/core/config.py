"""
Application configuration loaded from environment variables / .env file.

All settings map 1-to-1 with the variables documented in .env.example.
Defaults are intentionally kept close to the development values so the app
boots without a .env file in test/CI environments.
"""

from __future__ import annotations

from typing import List

from pydantic import Field, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    """Central settings object.  Import and use the ``settings`` singleton below."""

    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        case_sensitive=False,
        extra="ignore",
    )

    # ── Application ──────────────────────────────────────────────────────────
    app_env: str = Field(default="development", description="development | staging | production")
    secret_key: str = Field(default="CHANGE_ME_32_CHAR_RANDOM_STRING", description="JWT signing secret")
    api_v1_prefix: str = Field(default="/api/v1")
    allowed_origins: str = Field(default="http://localhost:3000")

    @property
    def allowed_origins_list(self) -> List[str]:
        """Return allowed origins as a list, splitting on commas."""
        return [o.strip() for o in self.allowed_origins.split(",") if o.strip()]

    # ── Database (PostgreSQL + TimescaleDB) ──────────────────────────────────
    postgres_host: str = Field(default="postgres")
    postgres_port: int = Field(default=5432)
    postgres_db: str = Field(default="atvds")
    postgres_user: str = Field(default="atvds")
    postgres_password: str = Field(default="CHANGE_ME")

    # Full async DSN; if not set explicitly it is derived from the individual
    # POSTGRES_* variables so either style works in .env.
    database_url: str = Field(
        default="postgresql+asyncpg://atvds:CHANGE_ME@postgres:5432/atvds"
    )

    # ── Redis ─────────────────────────────────────────────────────────────────
    redis_url: str = Field(default="redis://redis:6379/0")
    celery_broker_url: str = Field(default="redis://redis:6379/1")
    celery_result_backend: str = Field(default="redis://redis:6379/2")

    # ── MinIO / S3-compatible object storage ─────────────────────────────────
    minio_endpoint: str = Field(default="minio:9000")
    minio_access_key: str = Field(default="minioadmin")
    minio_secret_key: str = Field(default="CHANGE_ME")
    minio_bucket_frames: str = Field(default="raw-frames")
    minio_bucket_annotated: str = Field(default="annotated-images")
    minio_bucket_xai: str = Field(default="xai-overlays")
    minio_secure: bool = Field(default=False)

    # ── ML Models ─────────────────────────────────────────────────────────────
    models_dir: str = Field(default="/app/models")
    yolo_detector_model: str = Field(default="yolov9c.pt")
    yolo_edge_model: str = Field(default="yolov8n.pt")
    efficientnet_helmet_model: str = Field(default="helmet_efficientnet_b2.pt")
    efficientnet_seatbelt_model: str = Field(default="seatbelt_efficientnet_b2.pt")
    yolo_lpr_model: str = Field(default="lpr_yolov8n.pt")
    quantize_mode: str = Field(default="fp32", description="fp32 | int8")

    # ── Pipeline settings ─────────────────────────────────────────────────────
    detector_confidence_threshold: float = Field(default=0.50, ge=0.0, le=1.0)
    detector_nms_iou_threshold: float = Field(default=0.45, ge=0.0, le=1.0)
    preprocessor_timeout_ms: int = Field(default=150)
    detector_timeout_ms: int = Field(default=200)
    evidence_timeout_ms: int = Field(default=500)

    # ── Authentication ────────────────────────────────────────────────────────
    jwt_algorithm: str = Field(default="HS256")
    access_token_expire_minutes: int = Field(default=60)
    refresh_token_expire_hours: int = Field(default=8)
    session_inactivity_timeout_hours: int = Field(default=8)

    # ── Rate limiting ─────────────────────────────────────────────────────────
    rate_limit_per_minute: int = Field(default=100)

    # ── Data retention (days) ─────────────────────────────────────────────────
    retention_raw_frames_days: int = Field(default=7)
    retention_annotated_images_days: int = Field(default=90)
    retention_violation_records_days: int = Field(default=365)

    # ── Privacy / GDPR ────────────────────────────────────────────────────────
    gdpr_mode: bool = Field(default=False, description="When True, facial blur is applied to stored images")

    # ── Prometheus / Grafana ──────────────────────────────────────────────────
    prometheus_port: int = Field(default=9090)
    grafana_port: int = Field(default=3001)
    grafana_admin_password: str = Field(default="CHANGE_ME")

    # ── Webhook (severity-5 alerts) ───────────────────────────────────────────
    severity5_webhook_urls: str = Field(
        default="",
        description="Comma-separated list of webhook URLs for severity-5 push notifications",
    )

    @property
    def severity5_webhook_list(self) -> List[str]:
        """Return severity-5 webhook URLs as a list."""
        return [u.strip() for u in self.severity5_webhook_urls.split(",") if u.strip()]

    # ── Edge / offline mode ───────────────────────────────────────────────────
    edge_mode: bool = Field(default=False)
    edge_sync_interval_seconds: int = Field(default=300)

    # ── Derived helpers ───────────────────────────────────────────────────────
    @field_validator("database_url", mode="before")
    @classmethod
    def _ensure_asyncpg_driver(cls, v: str) -> str:
        """Guarantee the DATABASE_URL uses the asyncpg driver prefix."""
        if v.startswith("postgresql://"):
            return v.replace("postgresql://", "postgresql+asyncpg://", 1)
        return v


# Module-level singleton — import this throughout the application.
settings = Settings()
