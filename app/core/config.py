from pydantic_settings import BaseSettings, SettingsConfigDict

class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    database_url: str                      # postgresql+asyncpg://user:pass@host:port/db
    database_ca_cert_path: str | None = None    # path to the Aiven CA certificate
    supabase_url: str
    supabase_secret_key: str               # server only, never sent to a browser
    # resume_bucket: str = "resumes"
    # audio_bucket: str = "interview-audio"
    jwt_secret: str
    access_token_minutes: int = 60
    verification_token_minutes: int = 60 * 24
    llm_provider: str
    llm_api_key: str
    llm_model: str
    llm_fallback_provider: str | None = None
    llm_fallback_api_key: str | None = None
    llm_fallback_model: str | None = None
    frontend_url: str
    environment: str = "development"  # development, staging, production
    log_level: str = "INFO"

settings = Settings()
# print(Settings().model_dump())