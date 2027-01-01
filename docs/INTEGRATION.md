# Integrating the data pack into the Android app (next step)

This document sketches the app-side work needed to use this data repo. None of
it is implemented in the app yet; the current prototype only proves the data
pipeline, manifest, and verified download contract.

## What changes in the app

| Area | Now | With data packs |
|---|---|---|
| Network permission | none (`INTERNET` not declared) | `INTERNET` required for optional updates; app must stay fully usable offline with bundled starter data |
| Food dictionary | 149 ingredients in `ingredients.json` | 100k+ catalogue in SQLite/SQLDelight imported from pack |
| Recipes | 36 in `recipes.json` | 50,000 recipes imported from pack, paged/FTS queries |
| Photo detection | 21 chips from on-device MobileNetV1 | unchanged — text catalogue does **not** make the camera recognise more foods |

## Suggested local schema (SQLDelight)

```sql
CREATE TABLE food (
  id TEXT PRIMARY KEY,
  name TEXT NOT NULL,
  name_key TEXT NOT NULL,
  category TEXT NOT NULL,
  aliases TEXT NOT NULL,      -- JSON array or comma-joined
  brands TEXT NOT NULL,
  barcodes TEXT NOT NULL
);
CREATE INDEX food_name_key ON food(name_key);

CREATE TABLE food_alias (
  food_id TEXT NOT NULL,
  alias_key TEXT NOT NULL,
  PRIMARY KEY (food_id, alias_key)
);
CREATE INDEX food_alias_key ON food_alias(alias_key);

CREATE TABLE food_barcode (
  barcode TEXT NOT NULL,
  food_id TEXT NOT NULL,
  PRIMARY KEY (barcode, food_id)
);

CREATE TABLE recipe (
  id TEXT PRIMARY KEY,
  name TEXT NOT NULL,
  minutes INTEGER NOT NULL,
  quick INTEGER NOT NULL,
  ingredients TEXT NOT NULL,  -- JSON array
  steps TEXT NOT NULL,        -- JSON array
  tags TEXT NOT NULL,
  description TEXT NOT NULL,
  calories REAL
);
CREATE INDEX recipe_quick ON recipe(quick, minutes);

CREATE TABLE recipe_ingredient (
  recipe_id TEXT NOT NULL,
  term TEXT NOT NULL,
  PRIMARY KEY (recipe_id, term)
);
CREATE INDEX recipe_ingredient_term ON recipe_ingredient(term);
```

An FTS5 virtual table over `food.name`, aliases and `recipe.name` gives
sub-second prefix search; the ingredient inverted index (`recipe_ingredient`)
avoids scanning 50k recipes when the pantry changes.

## Import flow

1. First launch uses a **bundled starter pack** (e.g. current 149 ingredients +
   36 recipes, or a trimmed quick-recipe sample) so the app works with no
   network and no permission prompt.
2. Settings → **Update food data** (opt-in): fetch `manifest.json` from the
   public data repo, compare `dataVersion`, download the pack to app cache.
3. Verify `bytes` + `sha256` against the manifest before unzipping; verify each
   file; import inside one SQLDelight transaction; swap a `data_version` row;
   delete the zip on success.
4. On mismatch, keep the old data and show a retry message. Never delete user
   data (pantry, cooks, XP) during an update.
5. Ship a debug-only local server setting to test against `python -m http.server`
   in `data-repo` without touching production URLs.

## Privacy / Play compliance

- Photos never need to leave the device for this data feature; only the data
  pack is downloaded. Update the privacy note and Data Safety form to say
  “optional content downloads, no personal data sent”.
- Publishing the data repo publicly is required for unauthenticated downloads;
  do not embed GitHub tokens in the APK.
- Attribute FoodOn (CC BY 4.0) and Open Food Facts (ODbL 1.0) in an About /
  Licences screen and in the data repo NOTICE.

## Product caveats to keep visible

- 15-minute rescues are drawn from the ≤15 minute subset (42,617 recipes);
  16–20 minute recipes complete the 50,000 catalogue.
- Food.com source licence is unverified for commercial distribution; replace or
  license before shipping on Play.
- Recipe ingredient names have no quantities in this mirror; the UI should say
  so, or enrich later from a licensed source with structured amounts.
