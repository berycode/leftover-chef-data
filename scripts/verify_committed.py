"""Verify the committed catalogue/recipe files against manifest.json.

Unlike verify_pack.py (which tests the HTTP download round-trip), this needs no
network access or release asset and is suitable for CI on every commit.
"""
from __future__ import annotations

import json
import sys

from common import ROOT, log, sha256_file


def main() -> None:
    manifest = json.loads((ROOT / "manifest.json").read_text(encoding="utf-8"))
    failures = 0
    for info in manifest["files"]:
        path = ROOT / info["path"]
        if not path.exists():
            log(f"MISSING {info['path']}")
            failures += 1
            continue
        size = path.stat().st_size
        digest = sha256_file(path)
        rows = None
        if info["path"].endswith(".jsonl") or info["path"].endswith(".txt"):
            with path.open(encoding="utf-8") as handle:
                rows = sum(1 for line in handle if line.strip())
        if size != info["bytes"] or digest != info["sha256"] or (rows is not None and rows != info["rows"]):
            log(f"MISMATCH {info['path']}: size={size}/{info['bytes']} rows={rows}/{info['rows']} sha={digest[:12]}/{info['sha256'][:12]}")
            failures += 1
        else:
            log(f"ok {info['path']} ({size} bytes, rows={rows})")
    if failures:
        log(f"FAILED: {failures} file(s) out of sync with manifest.json")
        sys.exit(1)
    log(f"VERIFIED: {len(manifest['files'])} committed files match manifest.json "
        f"(foods={manifest['counts']['foods']}, recipes={manifest['counts']['recipes']})")


if __name__ == "__main__":
    main()
