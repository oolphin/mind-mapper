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
    # Anti force brute. Un identifiant (même inexistant) est bloqué après login_max_failures
    # échecs, d'abord login_lock_minutes, puis le double à chaque nouvelle série d'échecs,
    # sans dépasser login_lock_max_minutes. Une adresse IP est bloquée login_ip_lock_minutes
    # après login_ip_max_failures échecs en login_ip_window_minutes, tous comptes confondus.
    login_max_failures: int = 5
    login_lock_minutes: int = 15
    login_lock_max_minutes: int = 24 * 60
    login_ip_max_failures: int = 20
    login_ip_window_minutes: int = 15
    login_ip_lock_minutes: int = 30
    # Limite de débit générale de l'API, par adresse IP et par processus.
    api_rate_per_minute: int = 600
    # Taille maximale d'une requête (les imports de documents ont leur propre limite de 20 Mo).
    max_body_bytes: int = 2 * 1024 * 1024
    # Session fermée après ce temps sans activité, en plus de la durée maximale session_ttl_hours.
    session_idle_minutes: int = 60
    max_sessions_per_user: int = 5
    # True (choix retenu) : un administrateur voit et gère toutes les interventions.
    # False : il gère les comptes mais ne voit une intervention que s'il en est membre.
    admin_sees_all_projects: bool = True
    # Nom DNS public du serveur, choisi à l'installation : le certificat HTTPS doit le couvrir.
    domain: str = ""
    # Port HTTPS public (modifiable depuis l'onglet Serveur) et port local de l'API.
    public_port: int = 443
    api_port: int = 8000
    # Dossier d'échange avec le service root qui installe les certificats (mind-mapper-tls).
    tls_state_dir: str = "/var/lib/mind-mapper/tls"
    # Dossier d'échange avec le service root qui lit les journaux système (mind-mapper-journaux).
    journal_dir: str = "/var/lib/mind-mapper/journaux"
    # Clé qui chiffre les secrets gardés en base (secret partagé RADIUS). Générée par l'installation.
    secret_key: str = ""
    # Envoi des rapports planifiés par l'API elle-même (une vérification par minute).
    scheduler: bool = True


@lru_cache
def get_settings() -> Settings:
    return Settings()
