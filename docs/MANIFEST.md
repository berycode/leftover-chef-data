# Manifest and pack contract

`manifest.json` is the only file a client must know how to fetch. Keep it small
and commit it to the repository root so it can be served from a raw GitHub URL
or from a release asset.

```json
{
  "schemaVersion": 1,
  "dataVersion": "0.1.0",
  "generatedAt": "2026-12-31T00:00:00Z",
  "counts": {
    "foods": 0,
    "foodsWithBarcodes": 0,
    "foodsWithAliases": 0,
    "totalBarcodes": 0,
    "recipes": 50000,
    "quickRecipesUnder15Minutes": 42617,
    "recipeShards": 10
  },
  "pack": {
    "name": "leftover-chef-data-v0.1.0.zip",
    "path": "dist/leftover-chef-data-v0.1.0.zip",
    "bytes": 0,
    "sha256": "<hex>"
  },
  "files": [
    {"path": "catalog/foods.jsonl", "bytes": 0, "sha256": "<hex>", "rows": 0}
  ],
  "licenses": {"wikidata": {"license": "CC0 1.0", "url": "..."}},
  "recipeSource": {"name": "Food.com recipe dataset", "mirror": "...", "license": "..."}
}
```

Rules:

- `pack.sha256` and `files[].sha256` are lowercase hex SHA-256 digests.
- `pack.bytes` and `files[].bytes` are exact byte lengths.
- `files[].rows` is the number of non-empty lines for `.jsonl` and `.txt` files
  and `null` for JSON summary files.
- A release asset must be named `pack.name`; when publishing, the asset URL is
  `https://github.com/<owner>/<repo>/releases/download/data-v<version>/<pack.name>`.
- Clients must reject a pack on any size/hash/row mismatch and keep using the
  previously imported version.

## Record schemas

### Food record (`catalog/foods.jsonl`)

| Field | Type | Notes |
|---|---|---|
| `id` | string | Stable id: `wd:Q…`, `foodon:FOODON_…`, or `off:<barcode>` |
| `name` | string | Canonical display name |
| `aliases` | string[] | Alternative names (English/Hindi aliases, brands, categories); max 12 |
| `category` | string | `food`, `ingredient`, `dish`, `beverage`, `food_product`, `condiment`, `spice`, `packaged` |
| `barcodes` | string[] | EAN/UPC codes from Open Food Facts; max 12 |
| `brands` | string[] | Brand names (packaged products only) |

### Recipe record (`recipes/foodcom-*.jsonl`)

| Field | Type | Notes |
|---|---|---|
| `id` | string | `foodcom:<RecipeId>` |
| `name` | string | Title-cased recipe name, unique after normalisation |
| `minutes` | int | 1–20 minutes total |
| `quick` | bool | `true` when `minutes <= 15` |
| `servings` | null | Not present in the source mirror |
| `ingredients` | string[] | Lowercase ingredient names (2–40), no quantities |
| `steps` | string[] | Instruction sentences (1–40) |
| `tags` | string[] | Descriptive tags (cuisine, diet, course), max 10 |
| `description` | string | Short description, max 280 characters |
| `calories` | number \| null | Per-serving calories when the source provides them |
| `source` | string | Always `food.com` in this version |

## Local smoke test

```powershell
python scripts/build_pack.py
python scripts/verify_pack.py
python scripts/search_demo.py search "paneer"
python scripts/search_demo.py barcode <code>
python scripts/search_demo.py rescue tomato onion "green chili"
```
