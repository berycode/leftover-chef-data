"""Build the recipe catalogue (target: 50,000 recipes) from Food.com parquet.

Selection rules
---------------
* valid name, >=2 ingredients, >=1 step, 1 <= minutes <= 20
* every recipe with minutes <= 15 is kept first (the 15-minute rescue set)
* remaining slots up to TARGET are filled from 16-20 minute recipes, preferring
  recipes with more steps/ingredients, then lower id for determinism
* duplicate normalised names are dropped (first/best kept)

Outputs shards of 5,000 records to recipes/foodcom-XXXX.jsonl plus a
recipes/stats.json summary.
"""
from __future__ import annotations

import ast
import json
import os
import re
from pathlib import Path

import duckdb

from common import RECIPES, SOURCES, clean_text, ensure_dirs, log, norm_key, write_json

TARGET = 50_000
SHARD_SIZE = 5_000
PARQUET = SOURCES / "recipes" / "food_recipes.parquet"

GENRE_TAGS = {
    "time-to-make", "course", "main-ingredient", "preparation", "occasion", "cuisine",
    "easy", "beginner-cook", "intermediate-cook", "advanced-cook", "for-1-or-2",
    "number-of-servings", "equipment", "oven", "stove-top", "refrigerator",
    "no-cook", "freezer", "small-appliance", "microwave", "food-processor",
    "blender", "grill", "camping", "cooking-method", "technique",
}
MINUTES_TAGS = {"15-minutes-or-less", "30-minutes-or-less", "60-minutes-or-less",
                "4-hours-or-less", "3-hours-or-less", "1-day-or-more", "weeknight"}
SMALL_WORDS = {"a", "an", "and", "at", "but", "by", "for", "from", "in", "of", "on", "or",
               "per", "the", "to", "with", "without", "vs", "via"}

_ws = re.compile(r"\s+")
_word = re.compile(r"[A-Za-z0-9][A-Za-z0-9'’&./-]*")


def parse_list(value: object) -> list[str]:
    if value is None:
        return []
    text = str(value).strip()
    if not text or text == "NA":
        return []
    try:
        parsed = ast.literal_eval(text)
    except (ValueError, SyntaxError):
        return []
    if not isinstance(parsed, (list, tuple)):
        return []
    out: list[str] = []
    for item in parsed:
        if item is None:
            continue
        cleaned = _ws.sub(" ", str(item)).strip()
        if cleaned:
            out.append(cleaned)
    return out


def title_token(token: str, first: bool) -> str:
    if token.isupper() and len(token) > 1:  # acronyms like BLT, BBQ
        return token
    if not first and token.lower() in SMALL_WORDS:
        return token.lower()
    # capitalise each hyphen/apostrophe component when it starts with a letter
    parts = re.split(r"([-/])", token)
    return "".join(part if part in "-/" else part[:1].upper() + part[1:] for part in parts)


def title_case(name: str) -> str:
    tokens = name.lower().split(" ")
    out = [title_token(tok, i == 0) for i, tok in enumerate(tokens) if tok]
    return " ".join(out)


def sentence(text: str) -> str:
    text = text.strip()
    if not text:
        return ""
    return text[0].upper() + text[1:]


def clean_tags(raw: list[str]) -> list[str]:
    tags: list[str] = []
    for tag in raw:
        key = tag.strip().lower().replace(" ", "-")
        if not key or key in GENRE_TAGS or key in MINUTES_TAGS:
            continue
        if key not in tags:
            tags.append(key)
        if len(tags) >= 10:
            break
    return tags


def parse_nutrition(value: object) -> float | None:
    nums = parse_list(value)
    if not nums:
        return None
    try:
        calories = float(nums[0])
    except (ValueError, TypeError):
        return None
    if calories < 0 or calories > 5000:
        return None
    return round(calories, 1)


def main() -> None:
    ensure_dirs()
    if not PARQUET.exists():
        raise SystemExit(f"missing {PARQUET}; run fetch_recipes.py first")

    con = duckdb.connect()
    rows = con.execute(
        f"""
        SELECT id, name, minutes, description, tags, ingredients, steps, n_steps,
               n_ingredients, nutrition
        FROM read_parquet('{PARQUET.as_posix()}')
        WHERE minutes BETWEEN 1 AND 20
          AND length(trim(name)) >= 3
          AND n_ingredients >= 2
          AND n_steps >= 1
        ORDER BY CASE WHEN minutes <= 15 THEN 0 ELSE 1 END,
                 (n_ingredients + n_steps) DESC,
                 id ASC
        """
    ).fetchall()
    log(f"candidates (1-20 min, valid): {len(rows)}")

    seen_names: set[str] = set()
    seen_ids: set[int] = set()
    records: list[dict] = []
    for rid, name, minutes, description, tags_raw, ingredients_raw, steps_raw, n_steps, n_ingredients, nutrition in rows:
        if len(records) >= TARGET:
            break
        rid = int(rid)
        if rid in seen_ids:
            continue
        clean_name = title_case(clean_text(name, 120))
        key = norm_key(clean_name)
        if len(key) < 3 or key in seen_names:
            continue
        ingredients: list[str] = []
        for item in parse_list(ingredients_raw):
            item = item.lower()
            if item and item not in ingredients:
                ingredients.append(item)
            if len(ingredients) >= 40:
                break
        steps: list[str] = []
        for item in parse_list(steps_raw):
            cleaned = clean_text(sentence(item), 500)
            if cleaned:
                steps.append(cleaned)
            if len(steps) >= 40:
                break
        if len(ingredients) < 2 or not steps:
            continue
        recipe = {
            "id": f"foodcom:{rid}",
            "name": clean_name,
            "minutes": int(minutes),
            "quick": bool(minutes <= 15),
            "servings": None,
            "ingredients": ingredients,
            "steps": steps,
            "tags": clean_tags(parse_list(tags_raw)),
            "description": sentence(clean_text(description, 280)),
            "calories": parse_nutrition(nutrition),
            "source": "food.com",
        }
        seen_names.add(key)
        seen_ids.add(rid)
        records.append(recipe)

    log(f"selected unique recipes: {len(records)}")
    for old in RECIPES.glob("foodcom-*.jsonl"):
        old.unlink()
    shards = 0
    for start in range(0, len(records), SHARD_SIZE):
        chunk = records[start:start + SHARD_SIZE]
        shards += 1
        target = RECIPES / f"foodcom-{shards:04d}.jsonl"
        tmp = target.with_suffix(".tmp")
        with tmp.open("w", encoding="utf-8", newline="\n") as handle:
            for recipe in chunk:
                handle.write(json.dumps(recipe, ensure_ascii=False, separators=(",", ":")) + "\n")
        os.replace(tmp, target)
        log(f"  wrote {target.name}: {len(chunk)} recipes")

    quick = sum(1 for r in records if r["quick"])
    unique_ingredients = sorted({i for r in records for i in r["ingredients"]})
    stats = {
        "target": TARGET,
        "recipes": len(records),
        "quickUnder15Minutes": quick,
        "minutesMin": min((r["minutes"] for r in records), default=None),
        "minutesMax": max((r["minutes"] for r in records), default=None),
        "shards": shards,
        "shardSize": SHARD_SIZE,
        "uniqueIngredientNames": len(unique_ingredients),
        "source": {
            "name": "Food.com recipe dataset",
            "mirror": "https://huggingface.co/datasets/jojogo9/Food_Recipes",
            "license": "No explicit licence on mirror; Food.com user-submitted content. Prototype only until licence review.",
        },
    }
    write_json(RECIPES / "stats.json", stats)
    with (RECIPES / "ingredient-terms.txt").open("w", encoding="utf-8", newline="\n") as handle:
        handle.write("\n".join(unique_ingredients) + "\n")
    log(json.dumps(stats, indent=2))


if __name__ == "__main__":
    main()
