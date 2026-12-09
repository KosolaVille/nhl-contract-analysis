from contextlib import asynccontextmanager

from fastapi import FastAPI
from nhl_core.config import get_settings

from nhl_api import schemas
from nhl_api.db import create_pool
from nhl_api.routes import router


@asynccontextmanager
async def lifespan(app: FastAPI):
    app.state.pool = create_pool(get_settings().reader_url)
    try:
        yield
    finally:
        app.state.pool.close()


app = FastAPI(
    title="NHL Contract Analysis API",
    version="0.1.0",
    description=(
        "Read-only API over the project's own NHL database. "
        "Data originates from the NHL web API (api-web.nhle.com); see the README."
    ),
    lifespan=lifespan,
)
app.include_router(router)


@app.get("/health", response_model=schemas.Health, tags=["ops"])
def health():
    try:
        with app.state.pool.connection() as conn:
            row = conn.execute(
                "SELECT max(finished_at) AS latest FROM ops.ingest_run WHERE status IN ('success','partial')"
            ).fetchone()
        return {"status": "ok", "database": True, "latest_ingest": row["latest"]}
    except Exception:
        return {"status": "degraded", "database": False}
