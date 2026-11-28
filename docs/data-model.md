# Data model — what connects to what

`gg-meta` stores everything in **Relate**, an embedded openCypher graph database. The persistent
store is a single file, `data/gg-meta.rl`, rebuilt from `data/seed/*.json` by
`python -m gg_meta.seed`. **Image binaries are not stored in the graph** — `Image` nodes hold a
`path`/`url` link plus metadata (see `images/README.md`).

## Nodes

| Label | Key props | Notes |
|---|---|---|
| `Country` | `id`, `name`, `iso`, `featured`, `coverageStatus`, `coverageVerified`, `coverageSource`, `verifiedAt`, `aliases[]`, `adminRegionTerm`, `summary` | `featured=true` for the 5 v1 countries. Uncovered countries excluded. Coverage tracked, not asserted complete. |
| `Region` | `id`, `name`, `type`, `countryIso`, `lat`, `long`, `bbox[]`, `aliases[]`, `adminLevel`, `verified`, `notes` | county / province / state / region; nestable. `lat`/`long` for centroid; `bbox` for filtering. |
| `City` | `id`, `name`, `countryIso`, `regionId`, `lat`, `long`, `aliases[]`, `verified` | city / town. |
| `Meta` | `id`, `type`, `title`, `description`, `reliability`, `confidence`, `verified`, `source`, `tags[]`, `notIn[]`, `regionScope` | the *clue*. `type` e.g. `bollard`, `road_sign`, `pole`, `marking`, `camera`, `language`, `snow`, `license_plate`, `road_number`, `cover`. |
| `Image` | `id`, `kind`, `path`, `url`, `source`, `license`, `attribution`, `lat`, `long`, `locationConfidence`, `width`, `height`, `capturedAt`, `verified`, `alt` | link to a file in `images/` or remote `url`. **No image bytes in the graph.** |
| `Language` | `id`, `name`, `family`, `script`, `distinctiveFeatures[]`, `similarTo[]`, `contrastsWith[]`, `scope`, `notes`, `verified`, `source` | first-class. Script ≠ language; regional variants. Curated, not linguistic ground truth. |
| `Coverage` | `id`, `source`, `status`, `level`, `verifiedAt`, `notes` | optional node form of coverage info. |

## Relationships

| Edge | Meaning | Used by |
|---|---|---|
| `(Country)-[:HAS_REGION]->(Region)` | admin hierarchy root | map zoom |
| `(Region)-[:PARENT_OF]->(Region)` | nested regions | map zoom in/out |
| `(Region)-[:IN_COUNTRY]->(Country)` | up-link | traversal |
| `(City)-[:IN_REGION]->(Region)` | city → region | map |
| `(City)-[:IN_COUNTRY]->(Country)` | city → country | map |
| `(Country\|Region\|City)-[:HAS_META]->(Meta)` | meta attaches at a level | map + filter |
| `(Meta)-[:APPLIES_IN]->(Country\|Region\|City)` | where meta holds | filter + chatbot |
| `(Meta)-[:NOT_IN]->(Country\|Region)` | negative cue / exclusion | quiz + chatbot precision |
| `(Meta)-[:EVIDENCED_BY]->(Image)` | meta backed by image(s) | all modes |
| `(Image)-[:SHOWS_META]->(Meta)` | image shows which meta | quiz |
| `(Image)-[:LOCATED_AT]->(Country\|Region\|City)` | where the photo was taken | quiz + chatbot + filter |
| `(Meta)-[:INDICATES]->(Country\|Region\|City)` | meta points to a place | **quiz truth + chatbot specific answers** |
| `(Country\|Region)-[:SPEAKS]->(Language)` | language used | language view |
| `(Language)-[:SIMILAR_TO]->(Language)` | look-alike language | **"unique vs similar"** |
| `(Language)-[:CONTRASTS_WITH]->(Language)` | distinguishing contrast | language view |
| `(Meta)-[:SIMILAR_TO]->(Meta)` | confusable metas | quiz + chatbot ranking |
| `(Country\|Region)-[:HAS_COVERAGE]->(Coverage)` | coverage link | scope filtering |

## Mapping the 4 modes

### 1. Map explorer (zoom in/out + language)
```cypher
// country view
MATCH (c:Country {iso:$iso})-[:HAS_META]->(m:Meta)
OPTIONAL MATCH (m)-[:EVIDENCED_BY]->(i:Image)
RETURN m, collect(i) AS images

// zoom to a region; region-unique metas = on region, not on country/siblings
MATCH (c:Country {iso:$iso})-[:HAS_REGION]->(r:Region {id:$regionId})
OPTIONAL MATCH (r)-[:PARENT_OF*]->(child:Region)
WITH c, r, collect(child)+[r] AS area
UNWIND area AS a
MATCH (a)-[:HAS_META]->(m:Meta)
WHERE NOT (c)-[:HAS_META]->(m)
RETURN DISTINCT m

// language: what's unique vs similar
MATCH (c:Country {iso:$iso})-[:SPEAKS]->(l:Language)
OPTIONAL MATCH (l)-[:SIMILAR_TO]->(s:Language)
RETURN l, collect(s.name) AS similar, l.distinctiveFeatures AS unique
```

### 2. Filter mode
```cypher
MATCH (m:Meta)-[:APPLIES_IN]->(a)-[:IN_COUNTRY|IN_REGION*0..2]->(c:Country {iso:$iso})
WHERE ($type IS NULL OR m.type = $type)
  AND ($minReliability IS NULL OR m.reliability >= $minReliability)
RETURN m, a

// latitude/longitude: radius or bbox over Image/Region/City lat/long
MATCH (i:Image)-[:SHOWS_META]->(m:Meta)
WHERE i.lat IS NOT NULL AND i.long IS NOT NULL
  AND point.distance(point({latitude:i.lat, longitude:i.long}),
                     point({latitude:$lat, longitude:$long})) <= $meters
RETURN m, i
// bbox: i.lat >= $minLat AND i.lat <= $maxLat AND i.long >= $minLong AND i.long <= $maxLong
```
*(Filtering is implemented in `gg_meta.data`; exact `point.distance` support is verified at build
time; a portable bounding-box + haversine fallback is used if needed.)*

### 3. Quiz
```cypher
// a question: a still image + its metas; truth = where it is + what it indicates
MATCH (i:Image)-[:SHOWS_META]->(m:Meta)
OPTIONAL MATCH (i)-[:LOCATED_AT]->(place)
RETURN i, collect(m) AS metas, collect(place) AS places

// autocomplete source
MATCH (c:Country) RETURN c.name AS label, c.aliases AS aliases, 'country' AS kind
UNION MATCH (r:Region) RETURN r.name AS label, r.aliases AS aliases, 'region' AS kind

// answer check (+ tolerate look-alikes)
MATCH (c:Country) WHERE toLower(c.name)=toLower($answer) OR $answer IN c.aliases RETURN c
```
Only featured, covered countries are fair game; unknown answers are "out of scope," not wrong-
by-typo (autocomplete prevents misspelling; aliases are matched).

### 4. Chatbot
```cypher
// retrieval seed: match meta text/tags/type, then traverse to specific place
MATCH (m:Meta) WHERE toLower(m.description) CONTAINS toLower($kw)
   OR toLower(m.title) CONTAINS toLower($kw) OR $kw IN m.tags
OPTIONAL MATCH (m)-[:INDICATES]->(place)
OPTIONAL MATCH (place)-[:IN_REGION|IN_COUNTRY*0..2]->(up)
RETURN m, place, up
// rank by reliability/confidence; produce "Country · Region · around City"; state scope+confidence
```
Relate supports **full-text** and **vector** search (`CREATE FULLTEXT INDEX`, `CREATE VECTOR
INDEX`, `SEARCH`) and **MCP** (`relate serve --mcp stdio --database data/gg-meta.rl --read-only`)
for an LLM chatbot. v1 ships a tested keyword + graph-traversal retrieval; LLM synthesis is an
optional layer (`.env`, no external call required). **Specific answers like "region X, around
city Y"** come from `INDICATES`/`APPLIES_IN` → `Region`/`City`, not invented text.

## Coverage & honesty

- Only **covered** countries in scope; uncovered (e.g. no Street View) excluded. The 5 featured
  countries are asserted to have coverage **pending verification** (`coverageVerified=false`,
  `coverageSource`, `verifiedAt`); region-level gaps exist. Verify against current sources.
- Every `Meta`/`Image`/`Language` carries `verified`, `source`, `confidence`/`reliability`.
  Starter data is **not** guaranteed-complete/correct.
- Images: **files + links**, attribution, license; no fabricated images; no claiming rights.
