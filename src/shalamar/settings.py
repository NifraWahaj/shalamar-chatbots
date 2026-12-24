"""
Every setting the chatbot reads, in one place: its type, its default, and what it is for.

Settings come from the environment, which `shalamar.envfile` fills from .env first (imported
here, so settings are never read without it); .env.example lists every one (a test keeps the two in step). They are
checked when first read: a port that is not a number, a timeout below zero or an unknown log
level stops the program with the name of the setting and why, rather than failing later in
some other way. Secrets (WhatsApp's token and app secret) never appear when settings are shown.

    uv run python -m shalamar.settings     the settings in use, secrets hidden

An empty value (WEB_PORT=) means the default, as in .env.example.
"""

from __future__ import annotations

from functools import cache
from pathlib import Path
from typing import Literal
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from pydantic import Field, SecretStr, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

from shalamar import envfile  # noqa: F401 - .env into the environment first (never during tests)

# isort: split
from shalamar.paths import ROOT


class Settings(BaseSettings):
    # Each field is read from the environment variable of the same name in capitals.
    model_config = SettingsConfigDict(env_ignore_empty=True, extra="ignore", frozen=True)

    # ---- where it runs ----------------------------------------------------------------------
    triage_db: Path = Field(ROOT / "data" / "triage.db", description="The database file.")
    web_port: int = Field(8000, ge=1, le=65535, description="The staff pages' port.")
    bot_port: int = Field(8001, ge=1, le=65535, description="The WhatsApp webhook's port.")
    cookie_secure: bool = Field(False, description="True when the pages are served over HTTPS.")
    frontend_dist: Path = Field(ROOT / "frontend" / "dist", description="The built staff pages.")
    access_config: Path = Field(ROOT / "config" / "access.yaml", description="Who can do what.")
    bind_host: str = Field(
        "127.0.0.1",
        description="The address the services listen on: 127.0.0.1 (this machine only), or 0.0.0.0 in a container.",
    )
    bot_url: str = Field(
        "http://127.0.0.1:8001", description="Where the staff pages check the WhatsApp bot is running."
    )
    whatsapp_number: str = Field(
        "",
        description="The chatbot's WhatsApp number, digits with the country code (15556644543), for the QR "
        "code with each child's code (wa.me). Blank: no QR code.",
    )

    # ---- WhatsApp (Meta app -> WhatsApp -> API Setup) ---------------------------------------
    whatsapp_token: SecretStr = Field(SecretStr(""), description="Access token. Blank: test mode.")
    whatsapp_phone_number_id: str = Field("", description="Meta's 'Phone number ID' (not the number).")
    whatsapp_verify_token: SecretStr = Field(
        SecretStr("shalamar-triage-dev"), description="Any string; the same one goes in Meta's webhook settings."
    )
    whatsapp_app_secret: SecretStr = Field(SecretStr(""), description="With it, forged webhook calls are refused.")
    whatsapp_waba_id: str = Field("", description="WhatsApp Business Account ID (tools/whatsapp_doctor.py).")
    whatsapp_checkin_template: str = Field("", description="Approved template for check-ins after 24 hours.")
    whatsapp_checkin_template_lang: str = Field("en", description="That template's language.")

    # ---- the chatbots on the shared number -----------------------------------------------------
    chatbots: str = Field(
        "",
        description="The chatbots on the shared number, in their menu order: their modules, comma-separated, "
        "each with a DESCRIPTION and a make(data_dir) (src/shalamar/plug.py). The app's image and "
        ".env.example list the chatbots it runs. Blank: none.",
    )

    # ---- behaviour --------------------------------------------------------------------------
    whatsapp_verbose: bool = Field(False, description="Log what parents write. Patient content: keep off.")
    require_enrolment: bool = Field(True, description="False lets any number use the chatbot (development).")
    voice_join: bool = Field(
        True,
        description="A message of several recorded lines (a result) is read aloud as one voice note, its "
        "recordings joined. False if WhatsApp refuses joined notes: then only its first line (the result's "
        "headline) is read aloud, never several notes.",
    )
    time_zone: str = Field(
        "Asia/Karachi", description="Where dates and clock times are read and shown (an IANA time zone)."
    )

    @field_validator("time_zone")
    @classmethod
    def _real_zone(cls, value: str) -> str:
        try:
            ZoneInfo(value)
        except (ZoneInfoNotFoundError, ValueError) as exc:
            raise ValueError(f"no such time zone: {value}") from exc
        return value

    # ---- the public address (status check) --------------------------------------------------
    public_url: str = Field(
        "", description="The webhook's public address (https://SITE_DOMAIN/webhook), for the status check."
    )
    offsite_backups: bool = Field(
        False, description="True when the backups are also copied to another server (deploy/offsite-backup.sh)."
    )

    # ---- logs -------------------------------------------------------------------------------
    log_format: Literal["text", "json"] = Field("text", description="json: one JSON object per line.")
    log_level: Literal["DEBUG", "INFO", "WARNING", "ERROR"] = Field("INFO", description="The least to log.")

    @field_validator("bot_url")
    @classmethod
    def _web_address(cls, value: str) -> str:
        if not value.startswith(("http://", "https://")):
            raise ValueError("must start with http:// or https://")
        return value


@cache
def get() -> Settings:
    """The settings in use, read once."""
    return Settings()


def shown() -> dict[str, str]:
    """The settings in use, as text, with every secret hidden."""
    return {
        name.upper(): ("set (hidden)" if value.get_secret_value() else "not set")
        if isinstance(value, SecretStr)
        else str(value)
        for name, value in get()
    }


if __name__ == "__main__":
    for name, value in shown().items():
        print(f"{name:34} {value}")
