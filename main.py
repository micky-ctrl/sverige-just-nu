import asyncio
import logging
import os
from contextlib import asynccontextmanager

import httpx
from fastapi import FastAPI, HTTPException, Query
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, JSONResponse, RedirectResponse, Response
from fastapi.staticfiles import StaticFiles

from grid_service import (
    ENTSOE_API_KEY,
    FINGRID_API_KEY,
    grid_background_poller,
    grid_state,
)
from traffic_service import (
    TRAFIKVERKET_API_KEY,
    traffic_background_poller,
    traffic_state,
)

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(message)s",
)


@asynccontextmanager
async def lifespan(app: FastAPI):
    grid_task = asyncio.create_task(grid_background_poller())
    traffic_task = asyncio.create_task(traffic_background_poller())
    yield
    grid_task.cancel()
    traffic_task.cancel()


app = FastAPI(
    title="Sverige Just Nu — Kraftsystemet & Vägnätet API",
    version="2.0.0",
    lifespan=lifespan,
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_methods=["GET"],
    allow_headers=["*"],
)


@app.get("/api/grid")
async def get_grid_status():
    """Returnerar senaste realtidsdata för Sveriges kraftsystem."""
    return grid_state


@app.get("/api/traffic")
async def get_traffic_status():
    """Returnerar senaste realtidsdata för Sveriges vägnät och trafik."""
    return traffic_state


@app.get("/api/camera-proxy")
async def proxy_camera_image(url: str = Query(..., description="Trafikverket PhotoUrl")):
    """Proxyar Trafikverkets kamerabilder så webbläsaren slipper CORS-blockering."""
    if not (url.startswith("https://") and "trafikverket.se/" in url):
        raise HTTPException(status_code=400, detail="Endast Trafikverkets kamerabilder tillåts.")
    headers = {
        "User-Agent": "Mozilla/5.0 (compatible; SverigeJustNu/2.0)",
        "Accept": "image/avif,image/webp,image/apng,image/*,*/*;q=0.8",
        "Referer": "https://trafiken.nu/",
    }
    async with httpx.AsyncClient(timeout=10.0, follow_redirects=True, headers=headers) as client:
        resp = await client.get(url)
        if resp.status_code != 200 or len(resp.content) < 500:
            raise HTTPException(status_code=502, detail="Kunde inte hämta giltig kamerabild.")
        content_type = resp.headers.get("content-type", "image/jpeg")
        return Response(content=resp.content, media_type=content_type)


@app.get("/api/health")
async def health_check():
    """Hälsokontroll och källstatus för samtliga API-kopplingar."""
    cams = traffic_state.get("cameras") or []
    return {
        "ok": True,
        "status": grid_state["status"],
        "svk_source_status": grid_state["sources"].get("svk_status"),
        "entsoe_source_status": grid_state["sources"].get("entsoe_status"),
        "entsoe_crossborder_status": grid_state["sources"].get("entsoe_crossborder_status"),
        "interconnectors_mw": grid_state["interconnectors_mw"],
        "production_total_mw": grid_state["production_mw"].get("total"),
        "fingrid_key_configured": bool(FINGRID_API_KEY),
        "entsoe_key_configured": bool(ENTSOE_API_KEY),
        "trafikverket_key_configured": bool(TRAFIKVERKET_API_KEY),
        "trafikverket_source_status": traffic_state["sources"].get("trafikverket"),
        "cameras_status": traffic_state["sources"].get("cameras"),
        "cameras_count": len(cams),
        "sample_camera_url": cams[0]["photo_url"] if cams else None,
        "updated_at_utc": grid_state["updated_at_utc"],
    }


if os.path.isdir("static"):
    app.mount("/static", StaticFiles(directory="static"), name="static")

    @app.get("/")
    async def serve_frontend():
        if os.path.isfile("static/sverige_just_nu.html"):
            return FileResponse("static/sverige_just_nu.html")
        return FileResponse("static/index.html")

    @app.get("/trafik")
    async def serve_traffic_frontend():
        if os.path.isfile("static/trafik_just_nu.html"):
            return FileResponse("static/trafik_just_nu.html")
        return JSONResponse({"detail": "trafik_just_nu.html hittades inte i static/."}, status_code=404)

    @app.get("/Bubbeljakten")
    @app.get("/bubbeljakten")
    async def serve_bubbeljakten():
        """Dold sidoväg för barnens arkadspel (dirigerar till mappen så CSS/bilder laddas)."""
        for candidate in ("static/Bubbeljakten/index.html", "static/bubbeljakten/index.html"):
            if os.path.isfile(candidate):
                return RedirectResponse(url=f"/{candidate}")
        return JSONResponse({"detail": "Spelets mapp hittades inte."}, status_code=404)