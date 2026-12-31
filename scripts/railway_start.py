"""Create runtime Streamlit secrets from Railway variables, then start UI."""

from __future__ import annotations

import json
import os
import sys
from pathlib import Path


def _required(name: str) -> str:
    value = os.environ.get(name, "").strip()
    if not value:
        raise RuntimeError(f"Required deployment variable {name} is not set")
    return value


def _write_secrets() -> None:
    secrets_path = Path(".streamlit") / "secrets.toml"
    if secrets_path.exists():
        return

    app_url = os.environ.get("APP_URL", "").strip().rstrip("/")
    if not app_url:
        public_domain = os.environ.get("RAILWAY_PUBLIC_DOMAIN", "").strip()
        if public_domain:
            app_url = f"https://{public_domain}".rstrip("/")
    if not app_url:
        raise RuntimeError("Set APP_URL or attach a Railway public domain")

    data_api_url = _required("DATA_API_URL").rstrip("/")
    redirect_uri = os.environ.get("AUTH_REDIRECT_URI", "").strip()
    if not redirect_uri:
        redirect_uri = f"{app_url}/oauth2callback"

    lines = [
        f"SUPABASE_URL = {json.dumps(_required('SUPABASE_URL'))}",
        f"SUPABASE_KEY = {json.dumps(_required('SUPABASE_KEY'))}",
        f"DATA_API_URL = {json.dumps(data_api_url)}",
        f"API_INTERNAL_TOKEN = {json.dumps(_required('API_INTERNAL_TOKEN'))}",
        f"APP_URL = {json.dumps(app_url)}",
        "",
        "[auth]",
        f"redirect_uri = {json.dumps(redirect_uri)}",
        f"cookie_secret = {json.dumps(_required('AUTH_COOKIE_SECRET'))}",
        'expose_tokens = ["id", "access"]',
        "",
        "[auth.google]",
        f"client_id = {json.dumps(_required('AUTH_CLIENT_ID'))}",
        f"client_secret = {json.dumps(_required('AUTH_CLIENT_SECRET'))}",
        "server_metadata_url = "
        + json.dumps(
            os.environ.get(
                "AUTH_SERVER_METADATA_URL",
                "https://accounts.google.com/.well-known/openid-configuration",
            )
        ),
    ]
    secrets_path.write_text("\n".join(lines) + "\n", encoding="utf-8")
    try:
        secrets_path.chmod(0o600)
    except OSError:
        pass


def main() -> None:
    _write_secrets()
    port = os.environ.get("PORT", "8501").strip()
    if not port.isdecimal():
        raise RuntimeError("PORT must be a numeric TCP port")
    os.execv(  # noqa: S606 - fixed command, no shell
        sys.executable,
        [
            sys.executable,
            "-m",
            "streamlit",
            "run",
            "app.py",
            f"--server.port={port}",
            "--server.address=0.0.0.0",
        ],
    )


if __name__ == "__main__":
    main()

