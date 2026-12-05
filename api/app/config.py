from functools import lru_cache

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    """Configuration lue dans les variables d'environnement (préfixe MM_)."""

    model_config = SettingsConfigDict(env_prefix="MM_", env_file=".env", extra="ignore")

    env: str = "dev"
    database_url: str = "postgresql+asyncpg://mindmapper:mindmapper@localhost:5432/mindmapper"
    session_ttl_hours: int = 10
    session_cookie: str = "mm_session"
    cookie_secure: bool = True
    allowed_origins: list[str] = ["http://localhost:5173"]
    login_max_failures: int = 5
    login_lock_minutes: int = 15
    # True (choix retenu) : un administrateur voit et gère toutes les interventions.
    # False : il gère les comptes mais ne voit une intervention que s'il en est membre.
    admin_sees_all_projects: bool = True


@lru_cache
def get_settings() -> Settings:
    return Settings()
