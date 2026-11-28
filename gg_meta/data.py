"""Query layer for the 4 modes. All reads go through Relate (`gg_meta.db`).

No image bytes are read from the graph; `Image` nodes link to files/URLs.
"""

from __future__ import annotations

import math
import re
import unicodedata
from typing import Any, Iterable

from .db import query, store_path

FEATURED_DEFAULT = ["BR", "IN", "KE", "IT", "AU"]

_RELIABILITY_RANK = {"high": 3, "medium": 2, "low": 1, None: 0}


# ----------------------------- normalization -----------------------------

def _norm(text: str | None) -> str:
    if not text:
        return ""
    decomposed = unicodedata.normalize("NFKD", str(text))
    stripped = "".join(ch for ch in decomposed if not unicodedata.combining(ch))
    lowered = stripped.casefold()
    cleaned = re.sub(r"[^\w\s]", " ", lowered)
    return re.sub(r"\s+", " ", cleaned).strip()


def _names_of(node: dict[str, Any]) -> list[str]:
    names = [node.get("name") or node.get("title") or ""]
    names += list(node.get("aliases") or [])
    return [n for n in names if n]


# ----------------------------- countries / map -----------------------------

def featured_countries(*, path: str | None = None) -> list[dict[str, Any]]:
    rows = query("MATCH (c:Country) WHERE c.featured = true RETURN c ORDER BY c.name", read_only=True, path=path)
    return [r["c"] for r in rows]


def all_countries(*, path: str | None = None) -> list[dict[str, Any]]:
    return [r["c"] for r in query("MATCH (c:Country) RETURN c ORDER BY c.name", read_only=True, path=path)]


def country(iso: str, *, path: str | None = None) -> dict[str, Any] | None:
    rows = query("MATCH (c:Country {iso:$iso}) RETURN c", {"iso": iso.upper()}, read_only=True, path=path)
    return rows[0]["c"] if rows else None


def country_regions(iso: str, *, path: str | None = None) -> list[dict[str, Any]]:
    return [
        r["r"]
        for r in query(
            "MATCH (:Country {iso:$iso})-[:HAS_REGION]->(r:Region) RETURN r ORDER BY r.name",
            {"iso": iso.upper()},
            read_only=True,
            path=path,
        )
    ]


def region(region_id: str, *, path: str | None = None) -> dict[str, Any] | None:
    rows = query("MATCH (r:Region {id:$id}) RETURN r", {"id": region_id}, read_only=True, path=path)
    return rows[0]["r"] if rows else None


def country_metas(iso: str, *, include_images: bool = True, path: str | None = None) -> list[dict[str, Any]]:
    img = "OPTIONAL MATCH (m)-[:EVIDENCED_BY]->(i:Image)" if include_images else ""
    ret = "m, collect(DISTINCT i) AS images" if include_images else "m"
    rows = query(
        f"MATCH (:Country {{iso:$iso}})-[:HAS_META]->(m:Meta) {img} "
        f"RETURN {ret} ORDER BY m.title",
        {"iso": iso.upper()},
        read_only=True,
        path=path,
    )
    out = []
    for r in rows:
        item = dict(r["m"])
        if include_images:
            item["images"] = r.get("images", [])
        out.append(item)
    return out


def region_metas(region_id: str, *, include_children: bool = True, path: str | None = None) -> list[dict[str, Any]]:
    hier = "OPTIONAL MATCH (r)-[:PARENT_OF*]->(ch:Region)" if include_children else ""
    coll = "[r] + collect(ch)" if include_children else "[r]"
    rows = query(
        f"""
        MATCH (r:Region {{id:$id}})
        {hier}
        WITH r, {coll} AS area
        UNWIND area AS a
        OPTIONAL MATCH (a)-[:HAS_META]->(m:Meta)
        OPTIONAL MATCH (m)-[:EVIDENCED_BY]->(i:Image)
        RETURN collect(DISTINCT m) AS metas, collect(DISTINCT i) AS images
        """,
        {"id": region_id},
        read_only=True,
        path=path,
    )
    if not rows:
        return []
    metas = rows[0].get("metas", [])
    return metas


def region_unique_metas(region_id: str, country_iso: str, *, path: str | None = None) -> list[dict[str, Any]]:
    """Metas on this region (or descendants) that are NOT attached at country level."""
    rows = query(
        """
        MATCH (c:Country {iso:$iso})-[:HAS_REGION]->(r:Region {id:$id})
        OPTIONAL MATCH (r)-[:PARENT_OF*]->(ch:Region)
        WITH c, r, [r] + collect(ch) AS area
        UNWIND area AS a
        MATCH (a)-[:HAS_META]->(m:Meta)
        WHERE NOT (c)-[:HAS_META]->(m)
        RETURN DISTINCT m ORDER BY m.title
        """,
        {"id": region_id, "iso": country_iso.upper()},
        read_only=True,
        path=path,
    )
    return [r["m"] for r in rows]


# ----------------------------- languages -----------------------------

def language_view(*, iso: str | None = None, language: str | None = None, path: str | None = None) -> list[dict[str, Any]]:
    """Language(s) for a country (or a named language) + what makes it unique vs similar."""
    if iso:
        match = "MATCH (c:Country {iso:$iso})-[:SPEAKS]->(l:Language)"
        params = {"iso": iso.upper()}
    elif language:
        match = "MATCH (l:Language) WHERE toLower(l.name) = toLower($language) OR $language IN l.aliases"
        params = {"language": language}
    else:
        match = "MATCH (l:Language) WHERE coalesce(l.source,'') <> 'stub' AND coalesce(l.source,'') <> 'stub-from-similarTo' AND coalesce(l.source,'') <> 'stub-from-contrastsWith'"
        params = {}
    rows = query(
        f"""
        {match}
        OPTIONAL MATCH (l)-[:SIMILAR_TO]->(s:Language)
        OPTIONAL MATCH (l)-[:CONTRASTS_WITH]->(w:Language)
        RETURN l,
               collect(DISTINCT s.name) AS similarTo,
               collect(DISTINCT w.name) AS contrastsWith
        ORDER BY l.name
        """,
        params,
        read_only=True,
        path=path,
    )
    out = []
    for r in rows:
        lang = dict(r["l"])
        lang["similarTo"] = sorted(set((lang.get("similarTo") or []) + [x for x in r.get("similarTo", []) if x]))
        lang["contrastsWith"] = sorted(set((lang.get("contrastsWith") or []) + [x for x in r.get("contrastsWith", []) if x]))
        out.append(lang)
    return out


# ----------------------------- filter mode -----------------------------

def _haversine_m(lat1: float, lon1: float, lat2: float, lon2: float) -> float:
    r = 6_371_000.0
    p1, p2 = math.radians(lat1), math.radians(lat2)
    dphi = math.radians(lat2 - lat1)
    dl = math.radians(lon2 - lon1)
    a = math.sin(dphi / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(dl / 2) ** 2
    return 2 * r * math.asin(min(1.0, math.sqrt(a)))


def _meta_locations(meta: dict[str, Any], images: list[dict[str, Any]], applies_in: list[dict[str, Any]]) -> list[tuple[float, float]]:
    pts: list[tuple[float, float]] = []
    for i in images:
        if i.get("lat") is not None and i.get("long") is not None:
            pts.append((float(i["lat"]), float(i["long"])))
    for a in applies_in:
        if a.get("lat") is not None and a.get("long") is not None:
            pts.append((float(a["lat"]), float(a["long"])))
    return pts


def filter_metas(
    *,
    country: str | None = None,
    region: str | None = None,
    meta_type: str | None = None,
    min_confidence: float | None = None,
    reliability: str | None = None,
    verified: bool | None = None,
    lat: float | None = None,
    long: float | None = None,
    radius_m: float | None = None,
    bbox: tuple[float, float, float, float] | None = None,  # minLat,minLong,maxLat,maxLong
    query_text: str | None = None,
    limit: int = 200,
    path: str | None = None,
) -> list[dict[str, Any]]:
    """Filter metas. Combines Relate graph filtering + portable Python lat/long + text."""
    params: dict[str, Any] = {}
    match_parts: list[str] = ["MATCH (m:Meta)"]
    scope_where: list[str] = []
    m_where: list[str] = []
    scoped = bool(country or region)

    if country:
        match_parts.append("MATCH (c:Country {iso:$country})")
        match_parts.append("MATCH (m)-[:APPLIES_IN]->(a)")
        scope_where.append("(a = c OR (a)-[:IN_COUNTRY]->(c) OR (a)-[:IN_REGION]->()-[:IN_COUNTRY]->(c))")
        params["country"] = country.upper()
    elif region:
        match_parts.append("MATCH (r:Region {id:$region})-[:IN_COUNTRY]->(c:Country)")
        match_parts.append("MATCH (m)-[:APPLIES_IN]->(a)")
        scope_where.append("(a = r OR a = c)")
        params["region"] = region

    if meta_type:
        m_where.append("m.type = $meta_type")
        params["meta_type"] = meta_type
    if min_confidence is not None:
        m_where.append("coalesce(m.confidence, 0) >= $min_confidence")
        params["min_confidence"] = min_confidence
    if reliability:
        m_where.append("m.reliability = $reliability")
        params["reliability"] = reliability
    if verified is not None:
        m_where.append("coalesce(m.verified, false) = $verified")
        params["verified"] = verified
    if query_text:
        m_where.append(
            "(toLower(coalesce(m.title,'')) CONTAINS $q "
            "OR toLower(coalesce(m.description,'')) CONTAINS $q "
            "OR $q IN coalesce(m.tags, []))"
        )
        params["q"] = _norm(query_text)

    cypher = " ".join(match_parts)
    all_where = scope_where + m_where
    if all_where:
        cypher += " WHERE " + " AND ".join(all_where)
    if not scoped:
        cypher += " OPTIONAL MATCH (m)-[:APPLIES_IN]->(a)"
    cypher += " OPTIONAL MATCH (m)-[:EVIDENCED_BY]->(i:Image)"
    cypher += (
        " WITH m, collect(DISTINCT a) AS appliesIn, collect(DISTINCT i) AS images "
        "RETURN m, appliesIn, images"
    )

    rows = query(cypher, params, read_only=True, path=path)
    out: list[dict[str, Any]] = []
    for r in rows:
        meta = dict(r["m"])
        applies_in = r.get("appliesIn", []) or []
        images = r.get("images", []) or []

        # lat/long filtering (portable; uses Image + place coordinates)
        if (lat is not None and long is not None and radius_m is not None) or bbox:
            pts = _meta_locations(meta, images, applies_in)
            if not pts:
                continue
            if lat is not None and long is not None and radius_m is not None:
                if not any(_haversine_m(lat, long, p[0], p[1]) <= radius_m for p in pts):
                    continue
            if bbox:
                min_lat, min_long, max_lat, max_long = bbox
                if not any(min_lat <= p[0] <= max_lat and min_long <= p[1] <= max_long for p in pts):
                    continue

        meta["appliesIn"] = applies_in
        meta["images"] = images
        out.append(meta)

    out.sort(key=lambda m: (-_RELIABILITY_RANK.get(m.get("reliability"), 0), -(m.get("confidence") or 0), m.get("title") or ""))
    return out[:limit]


# ----------------------------- quiz -----------------------------

def autocomplete(prefix: str, *, limit: int = 10, kinds: Iterable[str] = ("country", "region", "city"), path: str | None = None) -> list[dict[str, Any]]:
    """Suggestions for typed answers. Prevents misspelling; aliases are matched."""
    p = _norm(prefix)
    kinds = set(kinds)
    out: list[dict[str, Any]] = []

    def add(kind: str, node: dict[str, Any], subtitle: str | None = None) -> None:
        label = node.get("name") or ""
        hay = [_norm(n) for n in _names_of(node)]
        if p and not any(p in h or h in p for h in hay):
            return
        score = 0 if not p else (2 if any(h.startswith(p) for h in hay) else 1)
        out.append({
            "kind": kind,
            "label": label,
            "id": node.get("id") or node.get("iso"),
            "aliases": node.get("aliases") or [],
            "subtitle": subtitle,
            "featured": bool(node.get("featured")) if kind == "country" else None,
            "_score": score,
        })

    if "country" in kinds:
        for r in query("MATCH (c:Country) RETURN c", read_only=True, path=path):
            add("country", r["c"])
    if "region" in kinds:
        for r in query("MATCH (r:Region) RETURN r", read_only=True, path=path):
            add("region", r["r"], subtitle=r["r"].get("countryIso"))
    if "city" in kinds:
        for r in query("MATCH (n:City) RETURN n", read_only=True, path=path):
            add("city", r["n"], subtitle=r["n"].get("countryIso"))

    out.sort(key=lambda x: (-x["_score"], x["label"]))
    for item in out:
        item.pop("_score", None)
    return out[:limit]


def quiz_questions(*, country_iso: str | None = None, limit: int = 10, path: str | None = None) -> list[dict[str, Any]]:
    """A still image + meta clues -> guess country. Requires Image nodes; returns [] if none yet."""
    rows = query(
        f"""
        MATCH (i:Image)-[:SHOWS_META]->(m:Meta)
        OPTIONAL MATCH (i)-[:LOCATED_AT]->(place)
        WITH i, collect(DISTINCT m) AS metas, collect(DISTINCT place) AS places
        RETURN i, metas, places
        LIMIT {int(limit)}
        """,
        {},
        read_only=True,
        path=path,
    )
    out = []
    want = country_iso.upper() if country_iso else None
    for r in rows:
        img = r["i"]
        truth = _truth_country(img, r.get("places", []), path=path)
        if want and truth and truth != want:
            continue
        out.append({
            "image": img,
            "metas": r.get("metas", []),
            "places": r.get("places", []),
            "truthCountryIso": truth,
        })
    return out


def _truth_country(image: dict[str, Any], places: list[dict[str, Any]], *, path: str | None = None) -> str | None:
    iso = image.get("countryIso")
    if iso:
        return iso.upper()
    for place in places:
        labels = place.get("_labels") or []
        if "Country" in labels:
            return (place.get("iso") or "").upper() or None
        ciso = place.get("countryIso")
        if ciso:
            return ciso.upper()
        pid = place.get("id")
        if pid:
            rows = query(
                "MATCH (p {id:$id})-[:IN_COUNTRY|IN_REGION*0..2]->(c:Country) RETURN c.iso AS iso LIMIT 1",
                {"id": pid},
                read_only=True,
                path=path,
            )
            if rows and rows[0].get("iso"):
                return rows[0]["iso"].upper()
    return None


def quiz_check(answer: str, *, expected: str | None = None, country_iso: str | None = None, path: str | None = None) -> dict[str, Any]:
    """Check a typed answer. Alias + case + accent tolerant. Featured/covered scope only."""
    ans = _norm(answer)
    base = {"answer": answer, "normalized": ans}
    if not ans:
        return {**base, "correct": False, "reason": "empty", "suggestions": autocomplete(answer, path=path)}

    truth_names: list[str] = []
    truth_iso = (country_iso or expected or "").upper()
    if country_iso:
        c = country(country_iso, path=path)
        if c:
            truth_names += _names_of(c)
            truth_iso = (c.get("iso") or truth_iso).upper()
    if expected:
        truth_names.append(expected)

    correct = bool(ans) and ans in {_norm(t) for t in truth_names}

    # also accept answer matching a featured country's name/alias when expected is a country
    if not correct:
        for c in all_countries(path=path):
            if ans in {_norm(n) for n in _names_of(c)}:
                picked_iso = (c.get("iso") or "").upper()
                if truth_iso and picked_iso != truth_iso:
                    return {**base, "correct": False, "reason": "wrong_country", "pickedIso": picked_iso, "truthIso": truth_iso}
                correct = picked_iso == truth_iso or not truth_iso
                break

    suggestions = autocomplete(answer, limit=5, kinds=("country",), path=path)
    return {
        **base,
        "correct": bool(correct),
        "reason": "ok" if correct else "not_matching",
        "truthIso": truth_iso or None,
        "suggestions": suggestions,
    }
