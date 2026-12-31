from pydantic_settings import BaseSettings
from typing import List, Optional
import os


class Settings(BaseSettings):
    APP_NAME: str = "Finance Tracker API"
    VERSION: str = "1.1.0"
    DEBUG: bool = False

    DATABASE_URL: str = "postgresql+asyncpg://finance_user:finance_pass@localhost:5432/finance_db"
    DATABASE_URL_SYNC: str = "postgresql+psycopg2://finance_user:finance_pass@localhost:5432/finance_db"

    SECRET_KEY: str = ""
    ALGORITHM: str = "HS256"
    ACCESS_TOKEN_EXPIRE_MINUTES: int = 30
    REFRESH_TOKEN_EXPIRE_DAYS: int = 7

    # Whether anyone who finds the site can create an account. The very first
    # account can always be created, so a new install is never locked out.
    ALLOW_SIGN_UPS: bool = False

    # The account that emails password reset links. Without it, only an admin or
    # the server can make them.
    SMTP_HOST: str = "smtp.gmail.com"
    SMTP_PORT: int = 587
    SMTP_USER: str = ""
    SMTP_PASSWORD: str = ""
    # The address emails come from, when it isn't SMTP_USER.
    MAIL_FROM: str = ""

    REDIS_URL: str = f"redis://:{os.getenv('REDIS_PASSWORD', '')}@localhost:6379/0"
    CELERY_BROKER_URL: str = f"redis://:{os.getenv('REDIS_PASSWORD', '')}@localhost:6379/1"
    CELERY_RESULT_BACKEND: str = f"redis://:{os.getenv('REDIS_PASSWORD', '')}@localhost:6379/2"

    OLLAMA_BASE_URL: str = "https://ollama.com"
    OLLAMA_MODEL: str = "gpt-oss:120b-cloud"
    OLLAMA_API_KEY: str = ""
    EMBEDDING_MODEL: str = "mxbai-embed-large"
    EMBEDDING_DIMENSION: int = 1024
    CONVERSATION_TTL_HOURS: int = 24

    WHISPER_MODEL: str = "base.en"
    WHISPER_DEVICE: str = "cpu"
    WHISPER_COMPUTE_TYPE: str = "int8"
    # Three of a Raspberry Pi 5's four cores, so the API and database keep one.
    WHISPER_CPU_THREADS: int = 3
    WHISPER_LANGUAGE: str = ""

    UPLOAD_DIR: str = "uploads"
    CORS_ORIGINS: str = "http://localhost:5173"

    # OCR engine: "auto" probes PaddleOCR in a subprocess and falls back to
    # EasyOCR if it is unusable, "paddle" forces PaddleOCR, "easyocr" forces
    # EasyOCR. PaddlePaddle's native inference segfaults on some arm64 CPUs,
    # which cannot be caught in-process, hence the subprocess probe.
    OCR_ENGINE: str = "auto"

    LOG_LEVEL: str = "INFO"

    class Config:
        env_file = ".env"
        case_sensitive = True

    @property
    def can_email(self) -> bool:
        return bool(self.SMTP_USER and self.SMTP_PASSWORD)

    @property
    def cors_origins_list(self) -> List[str]:
        return [o.strip() for o in self.CORS_ORIGINS.split(",") if o.strip()]


settings = Settings()
