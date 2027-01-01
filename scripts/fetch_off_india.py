"""Fetch Open Food Facts India products (Open Database Licence) page by page.

Uses the legacy CGI search on in.openfoodfacts.org with page_size=50 (the v2
search endpoint returned 503 for country filters during development). Each page
is cached as JSONL under sources/off_india/ so re-runs resume where they stopped.
"""
from __future__ import annotations

import json
import sys
import time
from pathlib import Path

import requests

from common import SOURCES, ensure_dirs, http_get, log

BASE = "https://in.openfoodfacts.org/cgi/search.pl"
PAGE_SIZE = 50
FIELDS = "code,product_name,brands,categories_tags"


def fetch_page(page: int, expected_pages: int | None = None) -> tuple[Path, int, int]:
    folder = SOURCES / "off_india"
    folder.mkdir(parents=True, exist_ok=True)
    target = folder / f"page_{page:05d}.jsonl"
    if target.exists():
        rows = sum(1 for line in target.open(encoding="utf-8") if line.strip())
        return target, rows, expected_pages or 0
    params = {
        "search_terms": "",
        "tagtype_0": "countries",
        "tag_contains_0": "contains",
        "tag_0": "india",
        "json": 1,
        "page_size": PAGE_SIZE,
        "page": page,
        "fields": FIELDS,
    }
    payload = http_get(BASE, params=params, timeout=90, tries=6).json()
    products = payload.get("products") or []
    count = int(payload.get("count") or 0)
    tmp = target.with_suffix(".tmp")
    with tmp.open("w", encoding="utf-8", newline="\n") as handle:
        for product in products:
            record = {
                "code": str(product.get("code") or "").strip(),
                "name": (product.get("product_name") or "").strip(),
                "brand": (product.get("brands") or "").strip(),
                "categories": product.get("categories_tags") or [],
            }
            handle.write(json.dumps(record, ensure_ascii=False, separators=(",", ":")) + "\n")
    tmp.replace(target)
    log(f"  OFF India page {page}: {len(products)} products (total count {count})")
    return target, len(products), count


def main() -> None:
    ensure_dirs()
    max_pages = 600
    args = sys.argv[1:]
    if "--max-pages" in args:
        max_pages = int(args[args.index("--max-pages") + 1])
    pages_done = 0
    total_rows = 0
    expected_pages = None
    page = 1
    while page <= max_pages:
        try:
            target, rows, count = fetch_page(page, expected_pages)
        except requests.HTTPError as exc:
            # The legacy CGI search caps unauthenticated pagination (~10 pages)
            # and rate-limits aggressively; keep the cached pages we already have.
            log(f"OFF India: stopping at page {page}: {exc}; using cached pages")
            break
        pages_done += 1
        total_rows += rows
        if count:
            expected_pages = (count + PAGE_SIZE - 1) // PAGE_SIZE
        if expected_pages and page >= expected_pages:
            break
        if rows == 0:
            break
        page += 1
        if not target.exists():  # pragma: no cover - defensive
            break
        time.sleep(0.2)
    log(f"OFF India: {pages_done} pages, {total_rows} product rows (expected pages: {expected_pages})")


if __name__ == "__main__":
    try:
        main()
    except KeyboardInterrupt:
        log("interrupted; re-run to resume from cached pages")
        sys.exit(130)
