"""End-to-end verifier for the data pack download path.

Serves this data repo over a throwaway local HTTP server, fetches manifest.json
over HTTP, downloads the pack, checks size + SHA-256, extracts it, re-verifies
every file inside against the manifest (bytes, SHA-256, row counts), validates
record schemas and uniqueness, and runs sample lookups (barcode + ingredient).
Exits non-zero on any mismatch.
"""
from __future__ import annotations

import hashlib
import io
import json
import sys
import tempfile
import threading
import urllib.request
import zipfile
from functools import partial
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

from common import ROOT, log


class QuietHandler(SimpleHTTPRequestHandler):
    def log_message(self, fmt: str, *args) -> None:  # noqa: A003
        pass


def fetch(url: str) -> bytes:
    with urllib.request.urlopen(url, timeout=120) as response:
        return response.read()


def sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def fail(message: str) -> None:
    log(f"FAIL: {message}")
    sys.exit(1)


def main() -> None:
    handler = partial(QuietHandler, directory=str(ROOT))
    server = ThreadingHTTPServer(("127.0.0.1", 0), handler)
    port = server.server_address[1]
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    base = f"http://127.0.0.1:{port}"
    try:
        manifest_bytes = fetch(f"{base}/manifest.json")
        manifest = json.loads(manifest_bytes.decode("utf-8"))
        log(f"manifest fetched: dataVersion={manifest['dataVersion']} counts={manifest['counts']}")

        pack_info = manifest["pack"]
        pack_bytes = fetch(f"{base}/{pack_info['path']}")
        if len(pack_bytes) != pack_info["bytes"]:
            fail(f"pack size {len(pack_bytes)} != manifest {pack_info['bytes']}")
        if sha256_bytes(pack_bytes) != pack_info["sha256"]:
            fail("pack sha256 mismatch")
        log(f"pack downloaded over HTTP: {len(pack_bytes) / 1e6:.2f} MB, sha256 OK")

        expected = {f["path"]: f for f in manifest["files"]}
        with tempfile.TemporaryDirectory(prefix="lc-pack-") as tmp:
            with zipfile.ZipFile(io.BytesIO(pack_bytes)) as zf:
                names = set(zf.namelist())
                if names != set(expected):
                    fail(f"pack entries differ from manifest: extra={names - set(expected)} missing={set(expected) - names}")
                for name in sorted(names):
                    data = zf.read(name)
                    info = expected[name]
                    if len(data) != info["bytes"]:
                        fail(f"{name}: bytes {len(data)} != {info['bytes']}")
                    if sha256_bytes(data) != info["sha256"]:
                        fail(f"{name}: sha256 mismatch")
                    rows = None
                    if name.endswith(".jsonl"):
                        text = data.decode("utf-8")
                        lines = [line for line in text.splitlines() if line.strip()]
                        rows = len(lines)
                    elif name.endswith("ingredient-terms.txt"):
                        rows = len([l for l in data.decode("utf-8").splitlines() if l.strip()])
                    if rows is not None and rows != info["rows"]:
                        fail(f"{name}: rows {rows} != {info['rows']}")
                    (Path(tmp) / name.replace("/", "_")).write_bytes(data)
            log(f"verified {len(expected)} pack files (size + sha256 + row counts)")

            foods = [json.loads(line) for line in
                     (Path(tmp) / "catalog_foods.jsonl").read_text(encoding="utf-8").splitlines() if line]
            recipes = []
            for shard in sorted(expected):
                if shard.startswith("recipes/foodcom-") and shard.endswith(".jsonl"):
                    recipes.extend(json.loads(line) for line in
                                   (Path(tmp) / shard.replace("/", "_")).read_text(encoding="utf-8").splitlines() if line)

        if len(foods) != manifest["counts"]["foods"]:
            fail(f"foods count {len(foods)} != manifest {manifest['counts']['foods']}")
        if len(recipes) != manifest["counts"]["recipes"]:
            fail(f"recipes count {len(recipes)} != manifest {manifest['counts']['recipes']}")
        if len({f["id"] for f in foods}) != len(foods):
            fail("duplicate food ids")
        if len({r["id"] for r in recipes}) != len(recipes):
            fail("duplicate recipe ids")

        for food in foods[:500] + foods[-500:]:
            for key in ("id", "name", "aliases", "category", "barcodes", "brands"):
                if key not in food:
                    fail(f"food record missing {key}: {food.get('id')}")
            if not food["name"] or not food["id"]:
                fail(f"empty food name/id: {food}")
        for recipe in recipes:
            for key in ("id", "name", "minutes", "quick", "ingredients", "steps", "tags", "source"):
                if key not in recipe:
                    fail(f"recipe missing {key}: {recipe.get('id')}")
            if not (1 <= recipe["minutes"] <= 20) or recipe["quick"] != (recipe["minutes"] <= 15):
                fail(f"bad minutes/quick: {recipe['id']}")
            if len(recipe["ingredients"]) < 2 or len(recipe["steps"]) < 1:
                fail(f"empty ingredients/steps: {recipe['id']}")

        quick = sum(1 for r in recipes if r["quick"])
        if quick != manifest["counts"]["quickRecipesUnder15Minutes"]:
            fail(f"quick count {quick} != manifest")
        log(f"schema checks OK: {len(foods)} foods, {len(recipes)} recipes ({quick} <= 15 min)")

        # sample lookups the app would perform
        barcode_food = next((f for f in foods if f["barcodes"]), None)
        if barcode_food:
            log(f"sample barcode lookup: {barcode_food['barcodes'][0]} -> {barcode_food['name']}")
        tomato_total = 0
        tomato_quick = None
        for recipe in recipes:
            if any("tomato" in ing.lower() for ing in recipe["ingredients"]):
                tomato_total += 1
                if tomato_quick is None and recipe["quick"]:
                    tomato_quick = recipe
        if tomato_quick:
            log(f"sample ingredient match: 'tomato' -> {tomato_total} recipes, e.g. {tomato_quick['name']} ({tomato_quick['minutes']} min)")
        log("VERIFIED: manifest -> pack -> local files round-trip passed")
    finally:
        server.shutdown()
        server.server_close()


if __name__ == "__main__":
    main()
