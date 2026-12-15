from pathlib import Path
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", env_file_encoding="utf-8", extra="ignore")

    app_env: str = "development"
    app_secret_key: str = "dev-secret-change-in-production"
    frontend_base_url: str = "http://localhost:3000"
    cors_origins: str = ""
    show_dev_mfa_hint: bool = False

    database_url: str = "sqlite:///./data/nm_health_dev.db"

    storage_backend: str = "local"  # local | s3
    local_storage_dir: str = "./data/private_storage"
    max_upload_bytes: int = 15 * 1024 * 1024  # 15 MB

    whatsapp_mode: str = "simulator"  # simulator | meta
    meta_verify_token: str = "nm-health-webhook-verify"
    meta_app_secret: str = ""
    meta_phone_number_id: str = "demo-phone-number-id"
    meta_access_token: str = ""

    ai_provider: str = "heuristic"  # heuristic | gemini
    gemini_api_key: str = ""
    gemini_model: str = "gemini-2.5-flash"

    @property
    def storage_path(self) -> Path:
        p = Path(self.local_storage_dir)
        p.mkdir(parents=True, exist_ok=True)
        return p

    @property
    def cors_origin_list(self) -> list[str]:
        origins = [
            "http://localhost:3000",
            "http://127.0.0.1:3000",
            self.frontend_base_url.rstrip("/"),
        ]
        if self.cors_origins.strip():
            origins.extend([o.strip().rstrip("/") for o in self.cors_origins.split(",") if o.strip()])
        return list(dict.fromkeys(origins))


settings = Settings()
