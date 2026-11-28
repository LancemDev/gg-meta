"""Rebuild the persistent Relate store (`data/gg-meta.rl`) from `data/seed/*.json`.

Idempotent: clears the graph, then loads. Image binaries are NOT stored in the graph;
`Image` nodes reference `path`/`url`. Honest: seeded `Meta`/`Language` are `verified=false`.
"""

from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Any

import relate

from .db import DEFAULT_STORE, ROOT, scalar

SEED_DIR = ROOT / "data" / "seed"

_STOP = {"the", "a", "an"}


def slug(text: str) -> str:
    text = re.sub(r"[^a-z0-9]+", "-", text.strip().lower()).strip("-")
    return text or "x"


def _load_seeds(seed_dir: Path = SEED_DIR) -> list[dict[str, Any]]:
    return [json.loads(p.read_text(encoding="utf-8")) for p in sorted(seed_dir.glob("*.json"))]


def build(store_path: str | Path = DEFAULT_STORE, seed_dir: Path = SEED_DIR) -> dict[str, int]:
    """Rebuild the store. Returns node/relationship counts."""
    store_path = str(store_path)
    Path(store_path).parent.mkdir(parents=True, exist_ok=True)

    seeds = _load_seeds(seed_dir)

    countries: list[dict[str, Any]] = []
    regions: list[dict[str, Any]] = []
    metas: list[dict[str, Any]] = []
    images: list[dict[str, Any]] = []
    languages: list[dict[str, Any]] = []
    edges: list[tuple[str, str, dict[str, Any]]] = []  # (cypher, key, params)

    seen_lang: set[str] = set()

    def add_language(name: str, **props: Any) -> str:
        lid = props.get("id") or f"lang-{slug(name)}"
        if lid not in seen_lang:
            seen_lang.add(lid)
            languages.append({"id": lid, "name": name, "verified": False, "source": "stub", **props})
        return lid

    for seed in seeds:
        country = dict(seed["country"])
        iso = country["iso"]
        country.setdefault("id", iso)
        countries.append(country)

        for reg in seed.get("regions", []):
            regions.append({**reg, "countryIso": iso})
            edges.append(("(a)-[:HAS_REGION]->(b)", "hr", {"a": country["id"], "b": reg["id"]}))
            edges.append(("(a)-[:IN_COUNTRY]->(b)", "ic", {"a": reg["id"], "b": country["id"]}))

        # languages
        for lang in seed.get("languages", []):
            lid = lang.get("id") or f"lang-{slug(lang['name'])}"
            add_language(lang["name"], **{k: v for k, v in lang.items() if k != "name"})
            edges.append(("(a)-[:SPEAKS]->(b)", "sp", {"a": country["id"], "b": lid}))
            for s in lang.get("similarTo", []):
                tgt = add_language(s, source="stub-from-similarTo")
                edges.append(("(a)-[:SIMILAR_TO]->(b)", "sim", {"a": lid, "b": tgt}))
            for s in lang.get("contrastsWith", []):
                tgt = add_language(s, source="stub-from-contrastsWith")
                edges.append(("(a)-[:CONTRASTS_WITH]->(b)", "cw", {"a": lid, "b": tgt}))

        for meta in seed.get("metas", []):
            mid = meta["id"]
            metas.append(meta)
            scope_targets = meta.get("appliesIn") or [iso]
            edges.append(("(a)-[:HAS_META]->(b)", "hm", {"a": scope_targets[0], "b": mid}))
            for t in scope_targets:
                edges.append(("(a)-[:APPLIES_IN]->(b)", "ai", {"a": mid, "b": t}))
            for t in meta.get("indicates", []):
                edges.append(("(a)-[:INDICATES]->(b)", "ind", {"a": mid, "b": t}))
            for t in meta.get("notIn", []):
                edges.append(("(a)-[:NOT_IN]->(b)", "nin", {"a": mid, "b": t}))
            # attach images referenced by id
            for img in meta.get("images", []):
                images.append(img if isinstance(img, dict) else {"id": str(img)})
                iid = img["id"] if isinstance(img, dict) else str(img)
                edges.append(("(a)-[:EVIDENCED_BY]->(b)", "ev", {"a": mid, "b": iid}))
                edges.append(("(a)-[:SHOWS_META]->(b)", "sm", {"a": iid, "b": mid}))

        for img in seed.get("images", []):
            images.append(img)
            iid = img["id"]
            if img.get("countryIso") or iso:
                edges.append(("(a)-[:LOCATED_AT]->(b)", "la", {"a": iid, "b": img.get("countryIso", iso)}))
            for mid in img.get("showsMeta", []):
                edges.append(("(a)-[:SHOWS_META]->(b)", "sm", {"a": iid, "b": mid}))
                edges.append(("(a)-[:EVIDENCED_BY]->(b)", "ev", {"a": mid, "b": iid}))
            for t in img.get("locatedAt", []):
                edges.append(("(a)-[:LOCATED_AT]->(b)", "la", {"a": iid, "b": t}))

    conn = relate.connect(database=store_path, read_only=False)
    try:
        conn.autocommit = False
        conn.execute("MATCH (n) DETACH DELETE n")

        conn.executemany(
            "MERGE (c:Country {id:$id}) SET c += $props", [{"id": c["id"], "props": c} for c in countries]
        )
        conn.executemany(
            "MERGE (r:Region {id:$id}) SET r += $props", [{"id": r["id"], "props": r} for r in regions]
        )
        conn.executemany("MERGE (m:Meta {id:$id}) SET m += $props", [{"id": m["id"], "props": m} for m in metas])
        conn.executemany("MERGE (i:Image {id:$id}) SET i += $props", [{"id": i["id"], "props": i} for i in images])
        conn.executemany(
            "MERGE (l:Language {id:$id}) SET l += $props", [{"id": l["id"], "props": l} for l in languages]
        )

        # edges grouped by cypher pattern
        by_pattern: dict[str, list[dict[str, Any]]] = {}
        for _pattern, key, params in edges:
            by_pattern.setdefault(key, []).append(params)

        edge_cypher = {
            "hr": "MATCH (a {id:$a}),(b {id:$b}) MERGE (a)-[:HAS_REGION]->(b)",
            "ic": "MATCH (a {id:$a}),(b {id:$b}) MERGE (a)-[:IN_COUNTRY]->(b)",
            "hm": "MATCH (a {id:$a}),(b {id:$b}) MERGE (a)-[:HAS_META]->(b)",
            "ai": "MATCH (a {id:$a}),(b {id:$b}) MERGE (a)-[:APPLIES_IN]->(b)",
            "ind": "MATCH (a {id:$a}),(b {id:$b}) MERGE (a)-[:INDICATES]->(b)",
            "nin": "MATCH (a {id:$a}),(b {id:$b}) MERGE (a)-[:NOT_IN]->(b)",
            "ev": "MATCH (a {id:$a}),(b {id:$b}) MERGE (a)-[:EVIDENCED_BY]->(b)",
            "sm": "MATCH (a {id:$a}),(b {id:$b}) MERGE (a)-[:SHOWS_META]->(b)",
            "la": "MATCH (a {id:$a}),(b {id:$b}) MERGE (a)-[:LOCATED_AT]->(b)",
            "sp": "MATCH (a {id:$a}),(b {id:$b}) MERGE (a)-[:SPEAKS]->(b)",
            "sim": "MATCH (a {id:$a}),(b {id:$b}) MERGE (a)-[:SIMILAR_TO]->(b)",
            "cw": "MATCH (a {id:$a}),(b {id:$b}) MERGE (a)-[:CONTRASTS_WITH]->(b)",
        }

        for key, params_list in by_pattern.items():
            conn.executemany(edge_cypher[key], params_list)

        conn.commit()
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()

    return {
        "countries": len(countries),
        "regions": len(regions),
        "metas": len(metas),
        "images": len(images),
        "languages": len(languages),
        "relationships": len(edges),
    }


def main() -> None:
    from .db import store_path

    path = store_path()
    counts = build(path)
    print(f"built {path}")
    for k, v in counts.items():
        print(f"  {k}: {v}")
    # verify persistence by reopening read-only
    n = scalar("MATCH (n) RETURN count(n) AS n", read_only=True, path=path, default=0)
    print(f"reopened read-only; total nodes: {n}")


if __name__ == "__main__":
    main()
