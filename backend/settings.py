"""Server configuration for the portable and prepared Mac installations."""

import os
from pathlib import Path

from dotenv import load_dotenv


def load_settings(root):
    # PostgreSQL passwords and API keys must be read literally, including ${...}.
    load_dotenv(os.getenv("WIZARD_ENV", root / ".env"), interpolate=False)
    database_file = os.getenv("WIZARD_DATABASE_ENV")
    if database_file:
        path = Path(database_file)
        if not path.is_file():
            raise RuntimeError("The configured WIZARD_DATABASE_ENV file is missing.")
        load_dotenv(path, interpolate=False)
    return database_login(os.environ)


def database_login(env):
    login = {
        name: env.get("SUPABASE_DB_" + name.upper())
        for name in ("host", "user", "password")
    }
    # A partially configured cloud workspace must never silently create local profiles.
    hints = (
        "WIZARD_DATABASE_ENV",
        "SUPABASE_URL",
        "SUPABASE_SECRET_KEY",
        "SUPABASE_SERVICE_ROLE_KEY",
        "SUPABASE_PUBLISHABLE_KEY",
        "SUPABASE_JWKS_URL",
        "SUPABASE_MODE",
    )
    if not all(login.values()) and (
        any(login.values()) or any(env.get(k) for k in hints)
    ):
        raise RuntimeError(
            "Set SUPABASE_DB_HOST, SUPABASE_DB_USER and SUPABASE_DB_PASSWORD together. "
            "For local SQLite, clear the Supabase settings and WIZARD_DATABASE_ENV."
        )
    return login
