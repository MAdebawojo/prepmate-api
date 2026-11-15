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
    llm_api_key: str | None = None
    llm_api_keys: str | None = None
    llm_model: str
    frontend_url: str
    environment: str = "development"  # development, staging, production
    log_level: str = "INFO"

    @property
    def llm_api_key_list(self) -> tuple[str, ...]:
        configured_keys = tuple(
            dict.fromkeys(
                key.strip()
                for key in (self.llm_api_keys or "").split(",")
                if key.strip()
            )
        )
        if configured_keys:
            return configured_keys
        legacy_key = (self.llm_api_key or "").strip()
        return (legacy_key,) if legacy_key else ()


settings = Settings()
# print(Settings().model_dump())