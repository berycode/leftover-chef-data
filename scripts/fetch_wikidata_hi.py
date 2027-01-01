"""Fetch Hindi rdfs:label values for the Wikidata food roots as extra aliases.

The main SPARQL crawl stores English labels and skos:altLabel (en/hi); very
few items have Hindi altLabels, but ~6,300 items across the same roots have a
Hindi rdfs:label. They are cached next to the other Wikidata pages and merged
into `aliases` by build_catalog.py.
"""
from __future__ import annotations

import json
import time
from pathlib import Path

from common import SOURCES, ensure_dirs, http_get, log

ENDPOINT = "https://query.wikidata.org/sparql"
ROOTS = ["Q2095", "Q40050", "Q746549", "Q10675206", "Q25403900", "Q951964",
         "Q2596997", "Q42527"]
PAGE_SIZE = 5000


def query(qid: str, offset: int) -> str:
    return f"""
SELECT ?item ?label WHERE {{
  ?item wdt:P31/wdt:P279* wd:{qid} .
  ?item rdfs:label ?label .
  FILTER(lang(?label) = "hi")
}}
ORDER BY ?item
LIMIT {PAGE_SIZE} OFFSET {offset}
"""


def main() -> None:
    ensure_dirs()
    for qid in ROOTS:
        folder = SOURCES / "wikidata" / qid
        folder.mkdir(parents=True, exist_ok=True)
        page = 0
        while True:
            target = folder / f"labels_hi_{page:04d}.json"
            if target.exists():
                rows = json.loads(target.read_text(encoding="utf-8"))
            else:
                payload = http_get(ENDPOINT, params={"query": query(qid, page * PAGE_SIZE),
                                                     "format": "json"}, timeout=120, tries=5).json()
                rows = payload["results"]["bindings"]
                tmp = target.with_suffix(".tmp")
                tmp.write_text(json.dumps(rows, ensure_ascii=False), encoding="utf-8")
                tmp.replace(target)
                log(f"  hi labels {qid} page {page}: {len(rows)} rows")
                time.sleep(0.3)
            if len(rows) < PAGE_SIZE:
                break
            page += 1


if __name__ == "__main__":
    main()
