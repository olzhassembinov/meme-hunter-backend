from pydantic_settings import BaseSettings


class Settings(BaseSettings):
    database_url: str
    doskaz_base_url: str = "https://doskaz.kz"
    doskaz_access_token: str
    admin_api_key: str
    doskaz_handoff_enabled: bool = False
    session_secret: str  # signs the staff login cookie; generate with: python -c "import secrets; print(secrets.token_hex(32))"
    session_https_only: bool = False  # set to true on the server (HTTPS), keep false for local http
    docs_enabled: bool = True  # /docs and /openapi.json; set DOCS_ENABLED=false on the server
    # Registration needs the accepted privacy notice version. Set to false only while an old game build
    # (which does not send consent_version yet) is still in use.
    require_consent_on_register: bool = True
    # Photo retention (app/retention.py): days a hunt photo is kept after the staff decision
    photo_retention_enabled: bool = True
    photo_retention_rejected_days: int = 14
    photo_retention_sent_days: int = 30
    photo_retention_accepted_days: int = 90
    # Photo warning flags (app/photo_flags.py)
    photo_flags_enabled: bool = True
    restricted_flag_radius_m: int = 300  # flag photos taken this close to a restricted zone
    face_flag_min_score: float = 0.6     # YuNet confidence needed for a "face" flag
    plate_flag_min_score: float = 0.4    # plate detector confidence needed for a "number plate" flag

    class Config:
        env_file = ".env"


settings = Settings()

'''Reads the .env file into a typed object. doskaz_access_token is the one shared account's token from the setup section above; admin_api_key guards the admin-only routes built in phase 7. Every doskaz-facing or admin-facing call in this guide reads its credential from here.'''