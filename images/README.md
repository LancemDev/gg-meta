# images/

Image **files** live here, **not inside the Relate graph**.

Relate stores graph metadata + links; image binaries are ordinary files (or external/stable
URLs). Each `Image` node in `data/gg-meta.rl` references a file here via `path`, or a remote
`url`, plus `kind`, `source`, `license`, `attribution`, `lat`/`long`, `locationConfidence`,
`width`/`height`, `capturedAt`, `verified`, and relationships to `Meta` / `Region` / `Country`.

## Convention

```
images/<country-iso>/<region-id>/<image-id>.webp
# e.g. images/BR/BR-SP/br-sp-bollard-001.webp
```

- Prefer **WebP**, compressed; keep individual files well under GitHub's 100 MB limit and total
  repo size sane (consider Git LFS for large photo sets).
- **No fabricated images.** Only include images you have the right to share; record `source`,
  `license`, `attribution`. Original screenshots you capture are safest; don't scrape others.
- The matching `Image` node is created in `data/seed/*.json` (`"images": [...]`) or added later;
  a missing file should degrade gracefully in the UI, not break the graph.
- `data/gg-meta.rl` (graph) + `images/` (files) together = the persistent, inspectable dataset.
