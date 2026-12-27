"""FastAPI factory for the Railway data API, without ML inference routes."""

import os

from fastapi import FastAPI

from worker.config import get_config
from worker.rest_api import install_rest_api


def create_app() -> FastAPI:
    """Create the authenticated Supabase data API used by the UI."""
    config = get_config()
    missing = []
    if not config.supabase_url:
        missing.append("SUPABASE_URL")
    if not config.supabase_service_role_key:
        missing.append("SUPABASE_SERVICE_ROLE_KEY")
    if not (os.environ.get("SUPABASE_ANON_KEY") or os.environ.get("SUPABASE_KEY")):
        missing.append("SUPABASE_ANON_KEY")
    if not os.environ.get("API_INTERNAL_TOKEN"):
        missing.append("API_INTERNAL_TOKEN")
    if missing:
        raise RuntimeError("Missing API environment variables: " + ", ".join(missing))

    app = FastAPI(title="SmartClass attendance API")
    install_rest_api(app, config)

    @app.get("/healthz", include_in_schema=False)
    async def healthz() -> dict[str, str]:
        return {"status": "ok"}

    return app

