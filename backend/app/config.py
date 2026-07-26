from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    database_url: str = "sqlite:///./homeoclinic.db"
    jwt_secret: str = "change-me-in-production"
    access_token_minutes: int = 15
    refresh_token_days: int = 30
    otp_dev_mode: bool = True
    cors_origins: str = "http://localhost:5173"

    # Off under pytest (conftest sets it) so tests never race a background cron.
    scheduler_enabled: bool = True

    groq_api_key: str = ""
    groq_transcribe_model: str = "whisper-large-v3"
    groq_analysis_model: str = "llama-3.3-70b-versatile"
    media_dir: str = "media"

    @property
    def cors_list(self) -> list[str]:
        return [o.strip() for o in self.cors_origins.split(",") if o.strip()]


settings = Settings()
