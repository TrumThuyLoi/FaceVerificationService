"""Application settings loaded from environment variables."""

from functools import lru_cache

from pydantic import Field, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

from app.core.paths import resolve_repo_path


class Settings(BaseSettings):
    """Service configuration; paths default to container layout in docs/MODELS.md."""

    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )

    insightface_buffalo_l_path: str = Field(
        default="models/insightface/buffalo_l",
        validation_alias="INSIGHTFACE_BUFFALO_L_PATH",
    )
    anti_spoof_model_path: str = Field(
        default="models/anti_spoofing/2.7_80x80_MiniFASNetV2.pth",
        validation_alias="ANTI_SPOOF_MODEL_PATH",
    )
    anti_spoof_threshold: float = Field(
        default=0.3,
        validation_alias="ANTI_SPOOF_THRESHOLD",
    )
    face_match_threshold: float = Field(
        default=0.25,
        validation_alias="FACE_MATCH_THRESHOLD",
    )

    minio_bucket_verify: str = Field(
        default="verify-images",
        validation_alias="MINIO_BUCKET_VERIFY",
    )
    minio_bucket_register: str = Field(
        default="register-images",
        validation_alias="MINIO_BUCKET_REGISTER",
    )
    minio_bucket_drivers: str = Field(
        default="driver-avatars",
        validation_alias="MINIO_BUCKET_DRIVERS",
    )
    minio_endpoint: str = Field(
        default="http://localhost:9000",
        validation_alias="MINIO_ENDPOINT",
    )
    minio_access_key: str = Field(
        default="minioadmin",
        validation_alias="MINIO_ACCESS_KEY",
    )
    minio_secret_key: str = Field(
        default="minioadmin",
        validation_alias="MINIO_SECRET_KEY",
    )

    api_key: str = Field(default="", validation_alias="API_KEY")
    max_image_size_mb: int = Field(default=3, validation_alias="MAX_IMAGE_SIZE_MB")
    log_level: str = Field(default="INFO", validation_alias="LOG_LEVEL")
    demo_ui_enabled: bool = Field(default=False, validation_alias="DEMO_UI_ENABLED")
    demo_admin_username: str = Field(default="admin", validation_alias="DEMO_ADMIN_USERNAME")
    demo_admin_password: str = Field(
        default="admin-change-me",
        validation_alias="DEMO_ADMIN_PASSWORD",
    )
    demo_jwt_secret: str = Field(
        default="demo-jwt-change-me-use-32-chars-min",
        validation_alias="DEMO_JWT_SECRET",
    )
    demo_jwt_expire_minutes: int = Field(
        default=60,
        validation_alias="DEMO_JWT_EXPIRE_MINUTES",
    )
    demo_presign_expire_seconds: int = Field(
        default=300,
        validation_alias="DEMO_PRESIGN_EXPIRE_SECONDS",
    )

    postgres_host: str = Field(default="localhost", validation_alias="POSTGRES_HOST")
    postgres_port: int = Field(default=5432, validation_alias="POSTGRES_PORT")
    postgres_user: str = Field(default="faceverify", validation_alias="POSTGRES_USER")
    postgres_password: str = Field(default="faceverify_pw", validation_alias="POSTGRES_PASSWORD")
    postgres_db: str = Field(default="faceverify_db", validation_alias="POSTGRES_DB")

    @field_validator("postgres_host", mode="before")
    @classmethod
    def default_postgres_host(cls, value: object) -> object:
        if value == "" or value is None:
            return "localhost"
        return value

    @field_validator("postgres_port", mode="before")
    @classmethod
    def default_postgres_port(cls, value: object) -> object:
        if value == "" or value is None:
            return 5432
        return value

    @field_validator("minio_endpoint", mode="before")
    @classmethod
    def default_minio_endpoint(cls, value: object) -> object:
        if value == "" or value is None:
            return "http://localhost:9000"
        return value

    @field_validator("insightface_buffalo_l_path", mode="after")
    @classmethod
    def resolve_insightface_path(cls, value: str) -> str:
        return resolve_repo_path(value)

    @field_validator("anti_spoof_model_path", mode="after")
    @classmethod
    def resolve_anti_spoof_path(cls, value: str) -> str:
        return resolve_repo_path(value)

    @property
    def database_url(self) -> str:
        """PostgreSQL DSN for SQLAlchemy (psycopg2 driver)."""
        return (
            f"postgresql+psycopg2://{self.postgres_user}:{self.postgres_password}"
            f"@{self.postgres_host}:{self.postgres_port}/{self.postgres_db}"
        )


@lru_cache
def get_settings() -> Settings:
    """Return cached settings instance (load once per process)."""
    return Settings()
