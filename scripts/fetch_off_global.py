"""Sample packaged food products from the Open Food Facts parquet export.

The live Open Food Facts CGI/v2 search endpoints heavily rate-limit paginated
crawls (HTTP 503/401 after ~10 pages), so this reads a bounded slice of the
official ODbL-licensed `openfoodfacts/product-database` parquet file on the
Hugging Face Hub through DuckDB's HTTP range reader. Only four columns are
projected and written to sources/off_global/products.jsonl; the remote file
is never downloaded in full.

Run: python fetch_off_global.py [row_limit]
"""
from __future__ import annotations

import json
import sys
import time

import duckdb

from common import SOURCES, ensure_dirs, log

URL = "https://huggingface.co/datasets/openfoodfacts/product-database/resolve/main/food.parquet"
DEFAULT_LIMIT = 120_000

QUERY = """
SELECT code,
       list_extract(
           list_transform(
               list_filter(product_name, lambda x: x.text IS NOT NULL AND length(trim(x.text)) > 0),
               lambda x: trim(x.text)
           ), 1) AS name,
       brands,
       categories_tags
FROM read_parquet('{url}')
WHERE len(product_name) > 0
LIMIT {limit}
"""


def main() -> None:
    ensure_dirs()
    limit = int(sys.argv[1]) if len(sys.argv) > 1 else DEFAULT_LIMIT
    target = SOURCES / "off_global" / "products.jsonl"
    target.parent.mkdir(parents=True, exist_ok=True)
    if target.exists() and target.stat().st_size > 0:
        rows = sum(1 for line in target.open(encoding="utf-8") if line.strip())
        log(f"cached {target} ({rows} rows)")
        return

    con = duckdb.connect()
    con.execute("INSTALL httpfs; LOAD httpfs;")
    tmp = target.with_suffix(".tmp")
    t0 = time.time()
    reader = con.execute(QUERY.format(url=URL, limit=limit))
    written = 0
    with tmp.open("w", encoding="utf-8", newline="\n") as handle:
        while True:
            batch = reader.fetchmany(5000)
            if not batch:
                break
            for code, name, brands, categories in batch:
                if not name:
                    continue
                categories = categories or []
                record = {
                    "code": (code or "").strip(),
                    "name": str(name).strip(),
                    "brand": str(brands or "").split(",")[0].strip(),
                    "categories": [str(c).split(":", 1)[-1].replace("-", " ") for c in categories[:4]],
                }
                if record["code"] and record["name"]:
                    handle.write(json.dumps(record, ensure_ascii=False, separators=(",", ":")) + "\n")
                    written += 1
            log(f"  fetched {written} named products ({time.time() - t0:.1f}s)")
    tmp.replace(target)
    log(f"OFF global sample: {written} rows -> {target}")


if __name__ == "__main__":
    main()
