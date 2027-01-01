"""Fetch English labels and English/Hindi aliases for food-related Wikidata items.

Caches one JSON file per page under sources/wikidata/<root>/ so the crawl is
resumable and re-runs are free. Roots are merged and deduplicated by QID later.
"""
from __future__ import annotations

import json
import sys
import time
from pathlib import Path

from common import ROOT, SOURCES, ensure_dirs, http_get, log

ENDPOINT = "https://query.wikidata.org/sparql"

# (Wikidata class, category used in our catalogue). Order matters: the first
# root an item appears under decides its category.
ROOTS: list[tuple[str, str]] = [
    ("Q2095", "food"),
    ("Q40050", "beverage"),
    ("Q746549", "dish"),
    ("Q10675206", "ingredient"),
    ("Q25403900", "ingredient"),
    ("Q951964", "food_product"),
    ("Q2596997", "condiment"),
    ("Q42527", "spice"),
]

LABEL_PAGE = 5000
ALIAS_PAGE = 10000


def labels_query(qid: str, offset: int) -> str:
    return f"""
SELECT ?item ?label WHERE {{
  ?item wdt:P31/wdt:P279* wd:{qid} .
  ?item rdfs:label ?label .
  FILTER(lang(?label) = "en")
}}
ORDER BY ?item
LIMIT {LABEL_PAGE} OFFSET {offset}
"""


def aliases_query(qid: str, offset: int) -> str:
    return f"""
SELECT ?item ?alt WHERE {{
  ?item wdt:P31/wdt:P279* wd:{qid} .
  ?item skos:altLabel ?alt .
  FILTER(lang(?alt) IN ("en", "hi"))
}}
ORDER BY ?item ?alt
LIMIT {ALIAS_PAGE} OFFSET {offset}
"""


def qid_of(uri: str) -> str:
    return uri.rsplit("/", 1)[-1]


def fetch_label_page(qid: str, category: str, page: int) -> Path:
    folder = SOURCES / "wikidata" / qid
    folder.mkdir(parents=True, exist_ok=True)
    target = folder / f"labels_{page:04d}.json"
    if target.exists():
        return target
    offset = page * LABEL_PAGE
    payload = http_get(
        ENDPOINT,
        params={"query": labels_query(qid, offset), "format": "json"},
        timeout=120,
        tries=5,
    ).json()
    rows = payload["results"]["bindings"]
    tmp = target.with_suffix(".tmp")
    tmp.write_text(json.dumps(rows, ensure_ascii=False), encoding="utf-8")
    tmp.replace(target)
    log(f"  labels {qid} page {page}: offset={offset} rows={len(rows)}")
    time.sleep(0.25)
    return target


def fetch_alias_page(qid: str, category: str, page: int) -> Path:
    folder = SOURCES / "wikidata" / qid
    folder.mkdir(parents=True, exist_ok=True)
    target = folder / f"aliases_{page:04d}.json"
    if target.exists():
        return target
    offset = page * ALIAS_PAGE
    payload = http_get(
        ENDPOINT,
        params={"query": aliases_query(qid, offset), "format": "json"},
        timeout=150,
        tries=5,
    ).json()
    rows = payload["results"]["bindings"]
    tmp = target.with_suffix(".tmp")
    tmp.write_text(json.dumps(rows, ensure_ascii=False), encoding="utf-8")
    tmp.replace(target)
    log(f"  aliases {qid} page {page}: offset={offset} rows={len(rows)}")
    time.sleep(0.25)
    return target


def crawl_kind(qid: str, category: str, kind: str) -> None:
    folder = SOURCES / "wikidata" / qid
    done = folder / f"{kind}.done"
    if done.exists():
        log(f"  {kind} {qid} already complete")
        return
    page_size = LABEL_PAGE if kind == "labels" else ALIAS_PAGE
    fetch = fetch_label_page if kind == "labels" else fetch_alias_page
    page = 0
    while True:
        target = fetch(qid, category, page)
        rows = json.loads(target.read_text(encoding="utf-8"))
        if len(rows) < page_size:
            done.write_text("ok\n", encoding="utf-8")
            log(f"  {kind} {qid} complete after {page + 1} pages")
            return
        page += 1


def main() -> None:
    ensure_dirs()
    only = set(sys.argv[1:])
    for qid, category in ROOTS:
        if only and qid not in only:
            continue
        log(f"Wikidata {qid} ({category})")
        crawl_kind(qid, category, "labels")
        crawl_kind(qid, category, "aliases")


if __name__ == "__main__":
    try:
        main()
    except KeyboardInterrupt:
        log("interrupted; re-run to resume from cached pages")
        sys.exit(130)
