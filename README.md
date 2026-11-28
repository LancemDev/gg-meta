# gg-meta

**GeoGuessr meta learning, powered by a connected graph.**

`gg-meta` is a standalone web app for learning *metas* — the small, repeatable clues in a
Google Street View frame (bollards, road signs, poles, markings, language, coverage quirks) —
that tell you *where on Earth* you are. It focuses on a curated set of **featured countries**
and models everything as a graph so you can move from a country down to a region or town, filter
by area/coordinates/meta type, get quizzed on real stills, or describe a clue in words and get
back *specific* likely locations.

Built on **[Relate](https://relatedb.ai)** — an open-source **embedded Cypher graph database**
(Rust; Python `relate-db`, Node `@relate/relate`, browser WASM). No server to deploy; the whole
graph lives in one file you can read and query.

> Status: **early scaffold.** The project structure, data model, Relate seed, persistent store,
> and tested query layer are in place. Real, verified metas + images for the featured countries
> are being added; nothing is claimed as exhaustive or guaranteed-correct yet.

---

## Featured countries (v1)

- **Brazil**
- **India**
- **Kenya**
- **Italy**
- **Australia**

Only countries with Google Street View / GeoGuessr coverage are in scope; uncovered countries
are excluded. Coverage is tracked per country in the graph (`coverageStatus`, `coverageVerified`,
`coverageSource`, `verifiedAt`) and is **not** assumed complete. See [`docs/data-model.md`](docs/data-model.md).

---

## What it does (4 modes)

1. **Map explorer.** Pick a country → see its metas (bollards, road signs, language, ...) with
   supporting images. Zoom in to a **region** (county / province / state) or **city/town** to see
   metas *unique* to that area. Zoom back out. **Languages** are first-class: from a country view,
   see what makes its language unique vs. similar/look-alike languages.
2. **Filter mode.** Filter by region, latitude/longitude (point + radius or bounding box), area,
   meta type, reliability, and country; see matching metas with images.
3. **Quiz.** A still image + meta clues → type the country. **Autocomplete** suggests country /
   region names (with aliases) so misspelling isn't marked wrong. Answers are checked against
   the graph; uncovered/non-featured answers are treated as out of scope.
4. **Chatbot.** Describe what you're looking for in words; get **all** candidate answers, ranked,
   with **specific** locations like *"northern region, around Tallinn"* style specificity
   (e.g. *region X, around city Y*). Retrieval is graph + text over Relate; optional LLM
   synthesis can be layered on without changing the graph. Scope + confidence are stated; it
   says when something isn't covered rather than inventing it.

---

## How it uses Relate

- **Mode:** **single file** (`data/gg-meta.rl`). A portable, inspectable, committed persistent
  store; no external database, no server. (Relate also supports in-memory and directory modes.)
- **Why this mode:** simplest to ship + reproduce; judges/users can open one file with the CLI or
  Python and run Cypher; the app reads it in-process. Atomic single artifact.
- **What the graph models:** `Country`, `Region`, `City`, `Meta`, `Image`, `Language`, `Coverage`
  nodes + `HAS_REGION`, `PARENT_OF`, `IN_COUNTRY`, `HAS_META`, `APPLIES_IN`, `NOT_IN`,
  `EVIDENCED_BY`, `SHOWS_META`, `LOCATED_AT`, `INDICATES`, `SPEAKS`, `SIMILAR_TO`, `CONTRASTS_WITH`
  edges. Full schema + examples: [`docs/data-model.md`](docs/data-model.md).

---

## Setup and run

**Prerequisites:** Python 3.11+, [`uv`](https://docs.astral.sh/uv/) (or pip). No server.

```bash
git clone https://github.com/LancemDev/gg-meta.git
cd gg-meta
uv sync                       # creates .venv, installs relate-db + app deps

# (re)build the persistent Relate store from curated seed data
uv run python -m gg_meta.seed          # -> data/gg-meta.rl

# run tests (Relate smoke + graph queries + quiz + filters + chatbot retrieval)
uv run pytest -q

# start the app
uv run uvicorn gg_meta.app:app --reload    # http://127.0.0.1:8000
```

### Query the persistent store directly (it's just Relate)

```bash
# CLI (install: https://relatedb.ai/docs/get-started/install)
relate --database data/gg-meta.rl --read-only "MATCH (c:Country) RETURN c.name LIMIT 10"

# or Python
python - <<'PY'
import relate
with relate.connect("data/gg-meta.rl", read_only=True) as db:
    for row in db.execute("MATCH (c:Country)-[:HAS_META]->(m:Meta) RETURN c.name, m.title LIMIT 10"):
        print(dict(row))
PY
```

### First result

`uv run python -m gg_meta.seed && uv run pytest -q` builds the store and verifies the graph.
Then `uv run uvicorn gg_meta.app:app` serves the 4-mode UI + JSON API.

---

## Where the data lives

- **Graph store:** `data/gg-meta.rl` — persistent Relate single-file store (committed).
- **Curated seed:** `data/seed/*.json` — one file per featured country (+ language/coverage),
  human-editable; `python -m gg_meta.seed` rebuilds the `.rl`.
- **Images:** `images/<country>/<region>/<id>.webp` (see [`images/README.md`](images/README.md)).
  **Image binaries are NOT stored inside Relate**; `Image` nodes hold `path`/`url` + metadata +
  relationships. Sources/licenses/attribution are recorded per image. No image is fabricated.

---

## Project structure

```
gg-meta/
  pyproject.toml          # standalone uv project; relate-db + fastapi + uvicorn
  README.md
  docs/data-model.md      # schema, what connects to what, Cypher examples
  gg_meta/
    __init__.py
    db.py                 # Relate connection + query helpers (single source of truth)
    schema.cypher         # graph schema notes / index DDL (best-effort, idempotent)
    seed.py               # rebuild data/gg-meta.rl from data/seed/*.json
    data.py               # map / filter / quiz / language query functions (4 modes)
    chatbot.py            # natural-language -> ranked specific answers over the graph
    app.py                # FastAPI app: JSON API + serves web/ static UI
  data/
    seed/*.json           # curated starter data (honest; verified=false; no fake images)
    gg-meta.rl            # committed persistent Relate store
  images/                 # image files + conventions (separate from the graph)
  web/                    # standalone static frontend (4 tabs)
  tests/                  # smoke + behavior tests
```

---

## Honesty & scope

- Starter data is **curated and labeled** (`verified`, `reliability`, `confidence`, `source`);
  it is **not** guaranteed-complete or guaranteed-correct. Verify against primary sources.
- **Coverage** for each featured country is tracked but not asserted as complete; verify current
  Street View / GeoGuessr coverage. Region-level gaps exist (notably in India).
- **Languages:** careful; India has many languages + scripts; script ≠ language; regional
  variants; curated `Language` subgraph is a starting point, not linguistics ground truth.
- **Images:** original/screenshot sourcing; attribution; no claiming rights you don't have.
- The chatbot **states scope + confidence** and says "not covered" rather than inventing.
- "Relate" here = the embedded DB by **Neo4j**; this project is not affiliated with GeoGuessr
  or Google.

---

## License

MIT — see [LICENSE](LICENSE).
