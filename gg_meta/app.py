"""FastAPI app: JSON API for the 4 modes + serves the standalone web UI + images.

Relate is embedded (no server); the app opens the persistent `.rl` store read-only per query.
"""

from __future__ import annotations

from pathlib import Path
from typing import Any

import relate
from fastapi import FastAPI, Query
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel

from . import __version__, chatbot, data
from .db import ROOT, store_path

WEB_DIR = ROOT / "web"
IMAGES_DIR = ROOT / "images"

app = FastAPI(title="gg-meta", version=__version__, description="GeoGuessr meta learning on Relate")


# ----------------------------- health -----------------------------

@app.get("/api/health")
def health() -> dict[str, Any]:
    return {
        "ok": True,
        "app": "gg-meta",
        "version": __version__,
        "relateVersion": getattr(relate, "__version__", "unknown"),
        "store": store_path(),
        "imageBase": "/images",
    }


# ----------------------------- scope -----------------------------

@app.get("/api/countries")
def countries(featured: bool = True) -> list[dict[str, Any]]:
    return data.featured_countries() if featured else data.all_countries()


@app.get("/api/scope")
def scope() -> dict[str, Any]:
    cs = data.all_countries()
    return {
        "featuredCountries": [c for c in cs if c.get("featured")],
        "count": len(cs),
        "note": "Only covered countries in scope; coverage tracked per country (coverageVerified), not assumed complete.",
    }


# ----------------------------- Mode 1: map -----------------------------

@app.get("/api/map/country/{iso}")
def map_country(iso: str) -> dict[str, Any]:
    c = data.country(iso)
    if not c:
        return JSONResponse(status_code=404, content={"error": "country not in scope", "iso": iso})
    return {
        "country": c,
        "regions": data.country_regions(iso),
        "metas": data.country_metas(iso),
        "languages": data.language_view(iso=iso),
    }


@app.get("/api/map/region/{region_id}")
def map_region(region_id: str) -> dict[str, Any]:
    r = data.region(region_id)
    if not r:
        return JSONResponse(status_code=404, content={"error": "region not found", "id": region_id})
    country_iso = r.get("countryIso") or ""
    return {
        "region": r,
        "metas": data.region_metas(region_id),
        "uniqueMetas": data.region_unique_metas(region_id, country_iso) if country_iso else [],
        "countryIso": country_iso,
    }


@app.get("/api/language")
def language(iso: str | None = None, language: str | None = None) -> list[dict[str, Any]]:
    return data.language_view(iso=iso, language=language)


# ----------------------------- Mode 2: filter -----------------------------

@app.get("/api/filter")
def filter_metas(
    country: str | None = None,
    region: str | None = None,
    meta_type: str | None = None,
    type: str | None = None,  # alias for meta_type
    min_confidence: float | None = None,
    reliability: str | None = None,
    verified: bool | None = None,
    lat: float | None = None,
    long: float | None = None,
    radius_m: float | None = None,
    bbox: str | None = None,  # "minLat,minLong,maxLat,maxLong"
    query_text: str | None = Query(default=None, alias="q"),
    limit: int = 200,
) -> list[dict[str, Any]]:
    bbox_t: tuple[float, float, float, float] | None = None
    if bbox:
        parts = [float(x) for x in bbox.split(",")]
        if len(parts) == 4:
            bbox_t = (parts[0], parts[1], parts[2], parts[3])
    return data.filter_metas(
        country=country, region=region, meta_type=meta_type or type, min_confidence=min_confidence,
        reliability=reliability, verified=verified, lat=lat, long=long, radius_m=radius_m,
        bbox=bbox_t, query_text=query_text, limit=limit,
    )


# ----------------------------- Mode 3: quiz -----------------------------

@app.get("/api/autocomplete")
def autocomplete(q: str = "", limit: int = 10, kinds: str = "country,region,city") -> list[dict[str, Any]]:
    return data.autocomplete(q, limit=limit, kinds=[k.strip() for k in kinds.split(",") if k.strip()])


@app.get("/api/quiz")
def quiz(country_iso: str | None = None, limit: int = 10) -> dict[str, Any]:
    questions = data.quiz_questions(country_iso=country_iso, limit=limit)
    return {
        "questions": questions,
        "note": "A still image + meta clues -> guess country; autocomplete avoids misspelling. "
                "Requires Image nodes; none seeded yet (add your own screenshots; no fabricated images).",
        "autocompleteEndpoint": "/api/autocomplete",
    }


class QuizCheck(BaseModel):
    answer: str
    expected: str | None = None
    country_iso: str | None = None


@app.post("/api/quiz/check")
def quiz_check(body: QuizCheck) -> dict[str, Any]:
    return data.quiz_check(body.answer, expected=body.expected, country_iso=body.country_iso)


# ----------------------------- Mode 4: chatbot -----------------------------

class ChatRequest(BaseModel):
    query: str
    limit: int = 10


@app.post("/api/chat")
def chat(body: ChatRequest) -> dict[str, Any]:
    return chatbot.chat(body.query, limit=body.limit)


# ----------------------------- static UI + images -----------------------------

if IMAGES_DIR.exists():
    app.mount("/images", StaticFiles(directory=str(IMAGES_DIR)), name="images")

if WEB_DIR.exists():
    app.mount("/static", StaticFiles(directory=str(WEB_DIR)), name="static")

    @app.get("/")
    def index() -> FileResponse:
        return FileResponse(str(WEB_DIR / "index.html"))
