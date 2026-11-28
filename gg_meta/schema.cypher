// gg-meta schema — Relate openCypher property graph.
// No server schema is required: nodes/relationships are created dynamically.
// Seeding (`python -m gg_meta.seed`) does not depend on the optional DDL below.

// ---------------- Node labels ----------------
// Country, Region, City, Meta, Image, Language, Coverage  (see docs/data-model.md)

// ---------------- Relationships ----------------
// (Country)-[:HAS_REGION]->(Region)
// (Region)-[:PARENT_OF]->(Region)
// (Region)-[:IN_COUNTRY]->(Country)
// (City)-[:IN_REGION]->(Region)
// (City)-[:IN_COUNTRY]->(Country)
// (Country|Region|City)-[:HAS_META]->(Meta)
// (Meta)-[:APPLIES_IN]->(Country|Region|City)
// (Meta)-[:NOT_IN]->(Country|Region)
// (Meta)-[:EVIDENCED_BY]->(Image)
// (Image)-[:SHOWS_META]->(Meta)
// (Image)-[:LOCATED_AT]->(Country|Region|City)
// (Meta)-[:INDICATES]->(Country|Region|City)
// (Country|Region)-[:SPEAKS]->(Language)
// (Language)-[:SIMILAR_TO]->(Language)
// (Language)-[:CONTRASTS_WITH]->(Language)
// (Meta)-[:SIMILAR_TO]->(Meta)
// (Country|Region)-[:HAS_COVERAGE]->(Coverage)

// ---------------- Image storage ----------------
// Image binaries are NOT stored in Relate. `Image` nodes carry `path`/`url` + metadata.
// (Relate has a BINARY *result* type; raw bytes passed as parameters round-trip as
//  LIST<INTEGER>; it is not a documented image-blob property store.)

// ---------------- Optional indexes (best-effort; verify syntax for your Relate version) ----------------
// Relate advertises full-text + vector search. Exact DDL is version-specific; see
// https://relatedb.ai/docs/reference/api/python (Capabilities) and your installed `relate` docs.
// These are NOT required for correctness; retrieval also works via CONTAINS + graph traversal.
//
// CREATE FULLTEXT INDEX meta_text ...        // e.g. over Meta.title/description/tags
// CREATE VECTOR INDEX meta_embedding ...     // if you add Meta.embedding (VECTOR) + SEARCH
