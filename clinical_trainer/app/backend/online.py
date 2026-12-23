"""Online demo: the website and the API from ONE address, so the login cookie works.

    /api/...   -> the backend API (same as app.backend.main:app)
    /...       -> the built React website (frontend/dist); unknown paths return index.html

Run:  uvicorn app.backend.online:app --host 0.0.0.0 --port 8000
Needs the website built first with VITE_API_URL=/api (the Dockerfile does both).
Local development does not use this file: keep using Run Backend.bat + npm run dev.
"""
from __future__ import annotations

import os
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI, Request
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles

from .main import create_backend_app

backend = create_backend_app()

SITE = Path(os.getenv("FRONTEND_DIST", Path(__file__).resolve().parents[3] / "frontend" / "dist"))


@asynccontextmanager
async def lifespan(app: FastAPI):
    # a mounted app's own startup does not run by itself, so run it here
    async with backend.router.lifespan_context(backend):
        yield


app = FastAPI(title="AI Clinical Exam Trainer (online demo)", lifespan=lifespan, docs_url=None, redoc_url=None)
app.mount("/api", backend)

if (SITE / "assets").is_dir():
    app.mount("/assets", StaticFiles(directory=SITE / "assets"), name="assets")


@app.get("/{path:path}", include_in_schema=False)
def website(path: str, request: Request):
    """Files from frontend/dist if they exist, otherwise index.html (React handles the page)."""
    index = SITE / "index.html"
    if not index.is_file():
        return JSONResponse({"detail": "Website not built. Run: npm run build (with VITE_API_URL=/api)"}, status_code=503)
    target = (SITE / path).resolve()
    if path and target.is_file() and SITE.resolve() in target.parents:
        return FileResponse(target)
    return FileResponse(index, headers={"Cache-Control": "no-cache"})
