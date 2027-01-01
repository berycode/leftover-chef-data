# Data sources and licences

This repository is the data supply for Leftover Chef. It is a **prototype**
that proves the catalogue, recipe, manifest, and pack-verification pipeline.
It does not train or change the on-device photo recognition model.

## Food catalogue (`catalog/foods.jsonl`)

| Source | What we take | Licence | Notes |
|---|---|---|---|
| [Wikidata](https://query.wikidata.org/) | English labels + English/Hindi aliases for items under *food*, *beverage*, *dish*, *ingredient*, *food product*, *condiment*, *spice* | CC0 1.0 | Fetched via SPARQL in `scripts/fetch_wikidata.py` |
| [FoodOn](https://foodontology.github.io/foodon/) | `FOODON_*` and `FAO_*` classes with English labels, synonyms | CC BY 4.0 | Attribution required in the app/data repo |
| [Open Food Facts](https://world.openfoodfacts.org/) | Packaged products: name, brand, barcode, categories (India sample + global sample) | ODbL 1.0 | Attribution + share-alike; barcodes enable exact lookup |

Open Food Facts search endpoints rate-limit paginated crawls (HTTP 503/401 after
~10 pages; the India CGI crawl stops after 10 pages, 500 products), so
`scripts/fetch_off_global.py` projects four columns from the official ODbL
parquet export on Hugging Face with DuckDB's HTTP range reader instead of
downloading the multi-GB file. Its default slice is 120,000 named products.

Result of the v0.1.0 build: **118,721 unique foods** (Open Food Facts 79,663
packaged products + 458 India rows folded in; FoodOn 22,723; Wikidata 16,335),
80,804 with barcodes (109,481 codes) and 84,772 with at least one alias. Hindi
`rdfs:label` values fetched by `fetch_wikidata_hi.py` add 3,151 Hindi aliases
(English/Hindi `skos:altLabel` adds a few more).

Merging: entries are deduplicated by normalised name. Canonical priority is
Wikidata → FoodOn → Open Food Facts; aliases, brands and barcodes are merged
into the surviving record, so a barcode can resolve to a generic ingredient
name when a packaged product shares that name.

## Recipe catalogue (`recipes/foodcom-*.jsonl`)

| Source | What we take | Licence | Notes |
|---|---|---|---|
| [Food.com recipe dataset mirror](https://huggingface.co/datasets/jojogo9/Food_Recipes) | Name, minutes, tags, ingredients, steps, description, calories | **No explicit licence on the mirror**; original Food.com recipes are user-submitted | Prototype only until licence review or replacement with a licensed dataset |

Selection: 1–20 minute recipes with a valid name, at least two ingredients and
at least one step; duplicates by normalised name removed. Every recipe of 15
minutes or less is kept first (42,617 recipes), then the remaining slots are
filled with 16–20 minute recipes until 50,000 total.

**Action required before shipping:** Food.com content needs a licence review,
or replacement with a licensed/open dataset. The schema and importer do not
change when the source does.

## Reproducing

```powershell
cd data-repo
python scripts/fetch_wikidata.py
python scripts/fetch_wikidata_hi.py
python scripts/fetch_foodon.py
python scripts/fetch_off_global.py
python scripts/fetch_recipes.py
python scripts/build_catalog.py
python scripts/build_recipes.py
python scripts/build_pack.py
python scripts/verify_pack.py
python scripts/verify_committed.py
```

Requires Python 3.11+ with `requests` and `duckdb`. Raw downloads go to the
git-ignored `sources/` directory; packs go to the git-ignored `dist/`.
