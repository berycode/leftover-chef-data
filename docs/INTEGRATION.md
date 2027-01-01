# Integrating the data pack into the Android app

The Leftover Chef app (Step 7) now implements this flow. The contract below is the one the app
speaks: `manifest.json` on `main` plus a `data-v<version>` release asset named `pack.name`.

## What changed in the app

| Area | Before | With data packs |
|---|---|---|
| Network permission | none | `INTERNET` for the optional update only; the app stays fully usable offline with bundled starter data |
| Food dictionary | 149 ingredients in `ingredients.json` | 118,721 foods searchable offline in SQLite (names, aliases incl. Hindi, brands, barcodes) |
| Recipes | 36 bundled rescues | 50,000 searchable recipes (browse, filter ≤15 min, detail, "I cooked this" into the local cookbook) |
| Photo detection | 21 chips from on-device MobileNetV1 | unchanged - the text catalogue does **not** make the camera recognise more foods |
| Rescue engine | 149 ingredients + 36 recipes | unchanged - pantry rescue matching still uses the bundled book |

## Local schema (SQLDelight, schema v3)

`Catalog.sq` (migration `2.sqm` from v2) stores the pack in its own tables so an update never
touches the cookbook:

```sql
catalog_food(id, name, nameKey, category, aliases, brands, barcodes)
food_key(food_id, key)                 -- indexed normalised keys (name + aliases + brands)
food_barcode(barcode, food_id)         -- indexed exact lookup
catalog_recipe(id, name, nameKey, minutes, quick, servings, description,
               calories, source, ingredients, steps, tags)
recipe_ingredient(recipe_id, term)     -- indexed ingredient-term inverted index
data_meta(key, value)                  -- version, sha256, pack name, counts, imported timestamp
```

## Import flow (implemented)

1. First launch needs no network: bundled recipes/ingredients work as before.
2. Foods tab → **Download data pack** (or **Check for updates**):
   - fetch `https://raw.githubusercontent.com/berycode/leftover-chef-data/main/manifest.json`;
   - validate schema v1, pack name, SHA-256, counts and paths;
   - if the installed version already equals `dataVersion`, stop and say it is up to date;
   - stream `https://github.com/berycode/leftover-chef-data/releases/download/data-v<version>/<pack.name>`
     into memory (16.6 MB for v0.1.0) with progress;
   - reject wrong byte count and verify the pack SHA-256;
   - extract the zip, rejecting unexpected entries, path traversal, per-file size or SHA-256
     mismatches and missing files;
   - import foods + recipe shards into SQLite inside **one transaction**, verifying food count,
     recipe count and quick-recipe count against the manifest;
   - on any failure the transaction rolls back and the previous version stays intact;
   - delete the temp extract dir in `finally`.
3. Search runs on a background dispatcher: foods by key prefix (with substring fallback) and
   exact barcode first; recipes by title prefix, ingredient-term prefix and title substring,
   with an optional `quick = true` filter (`minutes <= 15`).
4. No tokens are embedded: the data repo must stay public.

## Privacy / Play compliance

- Only the public data pack is downloaded. No photos, pantry, cooks, XP or identifiers leave the
  device, and there is no telemetry or account.
- Update the privacy note / Play Data Safety form to "optional content downloads, no personal
  data collected or shared".
- Attribute Wikidata (CC0 1.0), FoodOn (CC BY 4.0) and Open Food Facts (ODbL 1.0) in the Foods
  tab (the app's Foods tab shows the attribution line; the data repo carries the licences).

## Caveats kept visible in the app

- 15-minute rescues in the pack are the 42,617 recipes with `quick = true`; 16-20 minute recipes
  complete the 50,000 catalogue.
- Food.com source licence is unverified for commercial distribution; replace or license before
  Play release. The Foods tab and pack docs say the recipe sample is for prototyping.
- Recipe ingredient names have no quantities in this mirror; the recipe detail screen says so.
- Photo identification remains the bundled 21-chip model; the catalogue is searchable text data.
- Open Food Facts global coverage is a bounded ~120k-product sample, not the full database.

## Local test server (debug)

`python -m http.server 8000` in `data-repo` serves `manifest.json`; the app's default URLs point
at the public GitHub repo. `verify_pack.py` performs the same manifest → HTTP download → SHA-256
→ extract → schema/row checks on the command line.
