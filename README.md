# Leftover Chef data repo (prototype)

Versioned, verifiable food catalogue and recipe data for the Leftover Chef
Android app. The app fetches a tiny `manifest.json`, downloads one zip pack
from a GitHub Release, verifies SHA-256, imports it into the local database,
and then works offline.

> **Status: prototype.** Text data only — nothing here changes the on-device
> photo recognizer. See [docs/SOURCES.md](docs/SOURCES.md) for licences and
> the Food.com licence caveat.

## What is in the pack

| File | Contents |
|---|---|
| `catalog/foods.jsonl` | **118,721 foods**: 80,804 with barcodes (109,481 codes), 84,772 with aliases (English + 3,151 Hindi aliases), plus category and brands |
| `catalog/stats.json` | Catalogue counts and source licences |
| `recipes/foodcom-0001..0010.jsonl` | 50,000 recipes in 10 shards (5,000 each), 1–20 minutes, 42,617 at ≤15 min |
| `recipes/stats.json` | Recipe counts, quick counts and source note |
| `recipes/ingredient-terms.txt` | 9,320 unique ingredient names used by recipes |
| `manifest.json` (repo root) | Data version, counts, pack size/SHA-256, per-file size/SHA-256/rows |

v0.1.0 pack: **16.58 MB** zipped, SHA-256
`3344d1f199c7a4ee8f829e5e2470d30babff3bdb14039a1b6d5eac00f66d8f19`
(see `manifest.json` for per-file hashes).

Records use compact JSON Lines:

```json
{"id":"wd:Q81","name":"carrot","aliases":["domesticated carrot"],"category":"food","barcodes":[],"brands":[]}
{"id":"foodcom:25274","name":"Aww Marinated Olives","minutes":15,"quick":true,"servings":null,"ingredients":["fennel seeds","green olives"],"steps":["Toast the fennel seeds and lightly crush them."],"tags":["appetizers","north-american"],"description":"...","calories":380.7,"source":"food.com"}
```

## Download contract (for the app)

1. Fetch `manifest.json` (small, static).
2. Compare `dataVersion` with the locally imported version.
3. Download `pack.path` from the release asset named `pack.name`.
4. Verify byte length and SHA-256 of the zip against `manifest.pack`.
5. Unzip to app storage and verify each file against `manifest.files`.
6. Import records into SQLite / SQLDelight; keep the bundled starter data for
   first launch and rollback.
7. Serve lookups offline: barcode → food, name/alias prefix search → foods,
   ingredient → recipe inverted index (built at import time).

The prototype verifier (`scripts/verify_pack.py`) performs this whole
round-trip over a real local HTTP server.

## Publishing an update

1. Bump `VERSION` in `scripts/build_pack.py`.
2. Run the build pipeline and `verify_pack.py`.
3. Commit `manifest.json`, `catalog/`, and `recipes/`.
4. Tag `data-vX.Y.Z` and attach `dist/leftover-chef-data-vX.Y.Z.zip` to a
   GitHub Release in this **public** repository (the app cannot authenticate to
   a private repo without shipping a secret).
5. Keep each individual commit under GitHub's 100 MB file limit and the whole
   repo ideally under 1 GB; prefer release assets for new packs.

## Pipeline scripts

| Script | Purpose |
|---|---|
| `scripts/fetch_wikidata.py` | Cached SPARQL crawl of food classes + aliases |
| `scripts/fetch_wikidata_hi.py` | Hindi `rdfs:label`s for the same classes (extra aliases) |
| `scripts/fetch_foodon.py` | Download FoodOn OWL |
| `scripts/fetch_off_global.py` | DuckDB remote projection of Open Food Facts parquet |
| `scripts/fetch_off_india.py` | Cached Open Food Facts India CGI crawl (best-effort) |
| `scripts/fetch_recipes.py` | Download Food.com recipe parquet |
| `scripts/build_catalog.py` | Merge/dedupe catalogue → `catalog/foods.jsonl` |
| `scripts/build_recipes.py` | Select/normalise 50,000 recipes → shards |
| `scripts/build_pack.py` | Zip pack + `manifest.json` |
| `scripts/verify_pack.py` | Serve over HTTP, download, verify hashes/rows/schema |
| `scripts/verify_committed.py` | Offline check that committed files match `manifest.json` (CI) |
| `scripts/search_demo.py` | Offline search / barcode / pantry-to-recipe smoke tests |

See [docs/SOURCES.md](docs/SOURCES.md) for exact commands and licences.
