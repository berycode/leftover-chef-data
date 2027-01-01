"""Offline search smoke-test over the built catalogue and recipe shards.

Demonstrates the three lookups the app needs without any server:
  * food name / alias prefix or substring search
  * barcode -> food
  * pantry ingredients -> quickest matching recipes (ingredient overlap)

Usage:
  python scripts/search_demo.py search "paneer"
  python scripts/search_demo.py barcode 8902579002442
  python scripts/search_demo.py rescue tomato onion green-chili
"""
from __future__ import annotations

import json
import re
import sys
import unicodedata
from pathlib import Path

from common import CATALOG, RECIPES

_punct = re.compile(r"[^\w]+", re.UNICODE)
_ws = re.compile(r"\s+")


def norm_key(value: str) -> str:
    """Unicode-aware search key: keeps Devanagari and other scripts intact."""
    text = unicodedata.normalize("NFKC", value or "").lower().replace("_", " ")
    return _ws.sub(" ", _punct.sub(" ", text)).strip()


def load_foods() -> list[dict]:
    path = CATALOG / "foods.jsonl"
    return [json.loads(line) for line in path.open(encoding="utf-8") if line.strip()]


def load_recipes(quick_only: bool = False) -> list[dict]:
    recipes = []
    for shard in sorted(RECIPES.glob("foodcom-*.jsonl")):
        with shard.open(encoding="utf-8") as handle:
            for line in handle:
                if not line.strip():
                    continue
                recipe = json.loads(line)
                if quick_only and not recipe["quick"]:
                    continue
                recipes.append(recipe)
    return recipes


def search_foods(query: str, limit: int = 8) -> list[dict]:
    q = norm_key(query)
    if not q:
        return []
    scored = []
    for food in load_foods():
        name = norm_key(food["name"])
        aliases = [norm_key(a) for a in food["aliases"]]
        if name == q:
            score = 0
        elif name.startswith(q):
            score = 1
        elif any(a == q for a in aliases):
            score = 2
        elif any(a.startswith(q) for a in aliases):
            score = 3
        elif q in name:
            score = 4
        elif any(q in a for a in aliases):
            score = 5
        else:
            continue
        scored.append((score, len(name), food))
    scored.sort(key=lambda item: (item[0], item[1], item[2]["name"]))
    return [food for _, _, food in scored[:limit]]


def lookup_barcode(code: str) -> list[dict]:
    code = code.strip()
    return [food for food in load_foods() if code in food["barcodes"]]


def rescue(pantry: list[str], limit: int = 5) -> list[tuple[int, dict]]:
    terms = [norm_key(p) for p in pantry if norm_key(p)]
    ranked: list[tuple[int, int, str, dict]] = []
    for recipe in load_recipes(quick_only=True):
        haystack = [norm_key(i) for i in recipe["ingredients"]]
        matched = set()
        for term in terms:
            for ing in haystack:
                if term == ing or term in ing.split() or ing in term.split():
                    matched.add(term)
                    break
        if matched:
            # more pantry matches first, then fewer total ingredients, then title
            ranked.append((-len(matched), len(recipe["ingredients"]), recipe["name"], recipe))
    ranked.sort()
    return [(-neg, recipe) for neg, _, _, recipe in ranked[:limit]]


def main() -> None:
    if len(sys.argv) < 3:
        print(__doc__)
        sys.exit(1)
    command = sys.argv[1]
    if command == "search":
        foods = search_foods(" ".join(sys.argv[2:]))
        print(f"{len(foods)} results")
        for food in foods:
            print(f"  {food['name']} [{food['category']}] id={food['id']} aliases={food['aliases'][:3]} barcodes={food['barcodes'][:2]}")
    elif command == "barcode":
        foods = lookup_barcode(sys.argv[2])
        print(f"{len(foods)} results")
        for food in foods:
            print(f"  {food['name']} [{food['category']}] brands={food['brands']} id={food['id']}")
    elif command == "rescue":
        pantry = sys.argv[2:]
        results = rescue(pantry)
        print(f"{len(results)} quick rescues for {pantry}")
        for matches, recipe in results:
            print(f"  {recipe['name']} ({recipe['minutes']} min, {matches}/{len(pantry)} pantry matches) — {', '.join(recipe['ingredients'][:6])}")
    else:
        print(f"unknown command: {command}")
        sys.exit(2)


if __name__ == "__main__":
    main()
