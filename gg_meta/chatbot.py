"""Chatbot: describe what you're looking for -> ranked, SPECIFIC answers.

Retrieval over Relate: match `Meta` by text/tags/type, then traverse
`INDICATES` / `APPLIES_IN` -> `Country|Region|City` to produce e.g.
"Karnataka, India - around Bangalore" style answers. Scope + confidence stated.
No invented facts. Optional LLM synthesis is an unwired hook (`.env`); retrieval
works with no external call. NOT limited to your phrasing, but limited to scope.
"""

from __future__ import annotations

import os
import re
from typing import Any

from .data import _norm, all_countries, autocomplete
from .db import query

_STOP = {
    "the", "a", "an", "and", "or", "of", "in", "on", "at", "to", "is", "are", "was", "were",
    "i", "you", "we", "it", "this", "that", "these", "those", "with", "without", "for", "from",
    "what", "where", "which", "who", "how", "when", "why", "what's", "whats", "there", "here",
    "country", "countries", "region", "regions", "place", "places", "area", "areas", "meta", "metas",
    "looking", "look", "like", "around", "near", "north", "south", "east", "west", "central",
    "see", "seen", "spot", "spots", "guess", "guessr", "geoguessr", "most", "likely", "probably",
    "could", "might", "maybe", "any", "some", "all", "possible", "answer", "answers", "please",
}

_FEATURED_NOTE = (
    "Scope = featured, covered countries in this graph. "
    "Answers are specific but honest; nothing outside scope is invented."
)


def _keywords(text: str) -> list[str]:
    words = re.findall(r"[\w']+", _norm(text))
    return [w for w in words if len(w) >= 3 and w not in _STOP]


def _wmatch(haystack: str, needle: str) -> bool:
    """Word-boundary substring match (avoid 'in' matching 'tallinn', 'it' matching 'city'...)."""
    n = _norm(needle)
    if not n:
        return False
    return re.search(r"(?<!\w)" + re.escape(n) + r"(?!\w)", _norm(haystack)) is not None


def _kw_score(meta: dict[str, Any], kws: list[str]) -> float:
    """Pure keyword relevance (0 if nothing matches)."""
    title = _norm(meta.get("title"))
    desc = _norm(meta.get("description"))
    tags = [_norm(t) for t in (meta.get("tags") or [])]
    mtype = _norm(meta.get("type"))
    score = 0.0
    for kw in kws:
        if kw in title:
            score += 3.0
        if kw in desc:
            score += 2.0
        if kw in tags:
            score += 1.5
        if kw == mtype or kw in mtype:
            score += 1.5
    return score


def _score(meta: dict[str, Any], kws: list[str], country_hit: bool, region_hit: bool) -> tuple[float, float]:
    """(total_score, keyword_score)."""
    kw = _kw_score(meta, kws)
    score = kw
    if country_hit:
        score += 1.0
    if region_hit:
        score += 1.0
    score += 0.5 * (meta.get("confidence") or 0.0)
    score += {"high": 0.3, "medium": 0.15, "low": 0.0}.get(meta.get("reliability"), 0.0)
    if meta.get("verified"):
        score += 0.2
    return score, kw


def chat(
    user_query: str,
    *,
    limit: int = 10,
    path: str | None = None,
) -> dict[str, Any]:
    """Return ranked specific answers for a free-text description."""
    q = (user_query or "").strip()
    kws = _keywords(q)
    nq = _norm(q)

    countries = all_countries(path=path)
    regions = [r["r"] for r in query("MATCH (r:Region) RETURN r", read_only=True, path=path)]

    country_by_iso = {(c.get("iso") or c.get("id") or "").upper(): c for c in countries}
    region_by_id = {r.get("id"): r for r in regions}

    # which country/region names appear in the query?
    mentioned_countries = [
        c for c in countries
        if any(_wmatch(nq, n) for n in [c.get("name") or ""] + (c.get("aliases") or []) + [c.get("iso") or ""])
    ]
    mentioned_regions = [r for r in regions if _wmatch(nq, r.get("name"))]
    mentioned_isos = {(c.get("iso") or "").upper() for c in mentioned_countries}

    rows = query(
        """
        MATCH (m:Meta)
        OPTIONAL MATCH (m)-[:APPLIES_IN]->(a)
        OPTIONAL MATCH (m)-[:INDICATES]->(p)
        OPTIONAL MATCH (m)-[:EVIDENCED_BY]->(i:Image)
        WITH m, collect(DISTINCT a) AS appliesIn, collect(DISTINCT p) AS indicates, collect(DISTINCT i) AS images
        RETURN m, appliesIn, indicates, images
        """,
        read_only=True,
        path=path,
    )

    groups: dict[tuple, dict[str, Any]] = {}

    for row in rows:
        m = row["m"]
        applies_in = row.get("appliesIn") or []
        indicates = row.get("indicates") or []
        images = row.get("images") or []

        title_desc_norm = _norm((m.get("title") or "") + " " + (m.get("description") or ""))
        country_hit = bool(mentioned_isos) and any(
            _wmatch(title_desc_norm, mentioned.get("name")) for mentioned in mentioned_countries
        )
        region_hit = bool(mentioned_regions) and any(
            _wmatch(title_desc_norm, r.get("name")) for r in mentioned_regions
        )
        score, kw_score = _score(m, kws, country_hit, region_hit)
        # require a real keyword hit (or explicit country/region mention) when keywords exist
        if kws and kw_score == 0.0 and not country_hit and not region_hit:
            continue
        if score <= 0.0:
            continue

        # resolve targets: prefer INDICATES (what it points to), then APPLIES_IN
        targets = (indicates + applies_in) or []
        if not targets:
            targets = [None]

        for target in targets:
            country_iso = None
            region_id = None
            city = None
            label = "unknown"

            if target is None:
                label = "unspecified scope"
            else:
                labels = target.get("_labels") or []
                if "Country" in labels:
                    country_iso = (target.get("iso") or target.get("id") or "").upper()
                elif "Region" in labels:
                    region_id = target.get("id")
                    country_iso = (target.get("countryIso") or "").upper()
                elif "City" in labels:
                    city = target.get("name")
                    country_iso = (target.get("countryIso") or "").upper()
                    region_id = target.get("regionId")
                # also accept countryIso on meta targets
                country_iso = country_iso or (target.get("countryIso") or "").upper() or None

            # if target is a region, resolve country via IN_COUNTRY
            if region_id and not country_iso:
                rows_c = query(
                    "MATCH (r:Region {id:$id})-[:IN_COUNTRY]->(c:Country) RETURN c.iso AS iso LIMIT 1",
                    {"id": region_id},
                    read_only=True,
                    path=path,
                )
                if rows_c and rows_c[0].get("iso"):
                    country_iso = rows_c[0]["iso"].upper()

            # country-level target vs region-level target
            country = country_by_iso.get(country_iso or "")
            region = region_by_id.get(region_id)
            country_name = (country or {}).get("name") or country_iso or None
            region_name = (region or {}).get("name")

            parts = [x for x in [country_name, region_name, (f"around {city}" if city else None)] if x]
            label = " - ".join(parts) if parts else (target or {}).get("name") or "unspecified scope"

            key = (country_iso or "?", region_id or "?", city or "?")
            g = groups.setdefault(key, {
                "country": country_name,
                "countryIso": country_iso,
                "region": region_name,
                "regionId": region_id,
                "city": city,
                "label": label,
                "score": 0.0,
                "metas": [],
                "images": [],
                "why": [],
            })
            g["score"] += score
            meta_brief = {
                "id": m.get("id"), "type": m.get("type"), "title": m.get("title"),
                "description": m.get("description"), "reliability": m.get("reliability"),
                "confidence": m.get("confidence"), "verified": m.get("verified", False),
                "source": m.get("source"),
            }
            if meta_brief not in g["metas"]:
                g["metas"].append(meta_brief)
            for img in images:
                if img not in g["images"]:
                    g["images"].append(img)
            if m.get("title"):
                g["why"].append(m["title"])

    answers = sorted(groups.values(), key=lambda g: -g["score"])
    for g in answers:
        g["confidence"] = round(min(0.99, 0.3 + 0.1 * len(g["metas"]) + 0.05 * len(g["why"])), 3)
        g["score"] = round(g["score"], 3)
        g["why"] = sorted(set(g["why"]))[:8]

    # honest not-covered
    not_covered: list[str] = []
    if not answers:
        not_covered.append("no matching metas in scope")

    suggestions = autocomplete(q, limit=5, path=path) if q else []

    return {
        "query": user_query,
        "usedRelate": True,
        "scope": {
            "featuredCountries": sorted([c.get("name") for c in countries if c.get("featured")] or [c.get("name") for c in countries]),
            "note": _FEATURED_NOTE,
            "coverageCaveat": "coverage verified per country is tracked but not assumed complete",
        },
        "keywords": kws,
        "answers": answers[:limit],
        "total": len(answers),
        "notCovered": not_covered,
        "suggestions": suggestions,
        "llmSynthesis": None,
        "llmNote": (
            "Retrieval-only. Optional LLM synthesis can be layered on (GG_META_LLM_* in .env) "
            "without changing the graph; no external call is made and nothing is invented."
        ),
        "llmConfigured": bool(os.environ.get("GG_META_LLM_API_KEY")),
    }
