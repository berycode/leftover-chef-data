"""Package catalog + recipes into a release zip and write manifest.json.

The manifest is the small, always-fetchable index the app (or any client) reads
first. It pins the data version, counts, pack size/SHA-256, and the size,
SHA-256 and row count of every file inside the pack.

Outputs:
  dist/leftover-chef-data-v<version>.zip   (release asset, git-ignored)
  manifest.json                            (committed)
"""
from __future__ import annotations

import hashlib
import json
import os
import zipfile
from datetime import datetime, timezone
from pathlib import Path

from common import CATALOG, DIST, RECIPES, ROOT, ensure_dirs, log, sha256_file, write_json

VERSION = "0.1.0"
PACK_NAME = f"leftover-chef-data-v{VERSION}.zip"


def pack_files() -> list[RelativeFile]:
    files: list[Path] = [CATALOG / "foods.jsonl", CATALOG / "stats.json",
                         RECIPES / "stats.json"]
    files.extend(sorted(RECIPES.glob("foodcom-*.jsonl")))
    files.append(RECIPES / "ingredient-terms.txt")
    return [RelativeFile(p.relative_to(ROOT), p) for p in files if p.exists()]


class RelativeFile:
    def __init__(self, rel: Path, path: Path) -> None:
        self.rel = rel
        self.path = path


def count_rows(rel: Path, path: Path) -> int | None:
    if path.suffix == ".jsonl":
        with path.open(encoding="utf-8") as handle:
            return sum(1 for line in handle if line.strip())
    if path.name == "ingredient-terms.txt":
        with path.open(encoding="utf-8") as handle:
            return sum(1 for line in handle if line.strip())
    return None


def main() -> None:
    ensure_dirs()
    files = pack_files()
    if not files:
        raise SystemExit("nothing to pack; run build_catalog.py and build_recipes.py first")

    pack_path = DIST / PACK_NAME
    tmp = pack_path.with_suffix(".tmp")
    with zipfile.ZipFile(tmp, "w", compression=zipfile.ZIP_DEFLATED, compresslevel=9) as zf:
        for item in files:
            info = zipfile.ZipInfo(str(item.rel).replace("\\", "/"), date_time=(2026, 1, 1, 0, 0, 0))
            info.compress_type = zipfile.ZIP_DEFLATED
            info.external_attr = 0o644 << 16
            zf.writestr(info, item.path.read_bytes())
    os.replace(tmp, pack_path)
    log(f"pack {pack_path} ({pack_path.stat().st_size / 1e6:.2f} MB)")

    entries = []
    for item in files:
        entries.append({
            "path": str(item.rel).replace("\\", "/"),
            "bytes": item.path.stat().st_size,
            "sha256": sha256_file(item.path),
            "rows": count_rows(item.rel, item.path),
        })

    cat_stats = json.loads((CATALOG / "stats.json").read_text(encoding="utf-8"))
    rec_stats = json.loads((RECIPES / "stats.json").read_text(encoding="utf-8"))
    manifest = {
        "schemaVersion": 1,
        "dataVersion": VERSION,
        "generatedAt": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "counts": {
            "foods": cat_stats["foods"],
            "foodsWithBarcodes": cat_stats["withBarcodes"],
            "foodsWithAliases": cat_stats["withAliases"],
            "totalBarcodes": cat_stats["totalBarcodes"],
            "recipes": rec_stats["recipes"],
            "quickRecipesUnder15Minutes": rec_stats["quickUnder15Minutes"],
            "recipeShards": rec_stats["shards"],
        },
        "pack": {
            "name": PACK_NAME,
            "path": f"dist/{PACK_NAME}",
            "bytes": pack_path.stat().st_size,
            "sha256": sha256_file(pack_path),
        },
        "files": entries,
        "licenses": cat_stats["sources"],
        "recipeSource": rec_stats["source"],
    }
    write_json(ROOT / "manifest.json", manifest)
    log(f"manifest.json written: foods={manifest['counts']['foods']} recipes={manifest['counts']['recipes']}")
    log(f"pack sha256={manifest['pack']['sha256']}")


if __name__ == "__main__":
    main()
