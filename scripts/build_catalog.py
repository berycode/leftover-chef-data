"""Build the unified searchable food catalogue from cached sources.

Sources (in canonical-priority order):
  1. Wikidata food/beverage/dish/ingredient/product/condiment/spice items
     with English labels and English/Hindi aliases (CC0).
  2. FoodOn ontology FOODON_* classes with English labels (CC BY 4.0).
  3. Open Food Facts packaged products, India + global sample (ODbL).

Entries are merged by normalised name: the highest-priority source keeps the
canonical name, and aliases/brands/barcodes/categories are merged in. Output:
catalog/foods.jsonl and catalog/stats.json (target: >= 100,000 unique foods).
"""
from __future__ import annotations

import json
import re
from collections import Counter, defaultdict
from pathlib import Path

from common import CATALOG, SOURCES, clean_text, ensure_dirs, log, norm_key, write_json

# Same root order as fetch_wikidata.py; first root wins as category.
ROOT_CATEGORIES: list[tuple[str, str]] = [
    ("Q2095", "food"),
    ("Q40050", "beverage"),
    ("Q746549", "dish"),
    ("Q10675206", "ingredient"),
    ("Q25403900", "ingredient"),
    ("Q951964", "food_product"),
    ("Q2596997", "condiment"),
    ("Q42527", "spice"),
]
CATEGORY_PRIORITY = [
    ("spice", 0), ("condiment", 1), ("ingredient", 2), ("beverage", 3), ("dish", 4),
    ("food", 5), ("food_product", 6),
]

MAX_ALIASES = 12
MAX_BARCODES = 12
MAX_BRANDS = 6

FOODON_JUNK = re.compile(
    r"\b(processes?|specification|quality|assay|screening|methods?|techniques?|attributes?|"
    r"roles?|materials?|containers?|devices?|equipment|packaging|facilit(y|ies)|organizations?|"
    r"sites?|regions?|factors?|properties|property|conditions?|treatments?|procedures?|"
    r"tests?|harvesting|cutting|cooking|processing|handling|storage|transport|markets?|"
    r"industr(y|ies)|systems?|protocols?|programs?|plans?|polic(y|ies)|services?|activities|"
    r"actions?|management|production|farming|agriculture)\b",
    re.I,
)


class Entry:
    __slots__ = ("id", "name", "aliases", "category", "barcodes", "brands", "source")

    def __init__(self, id_: str, name: str, category: str, source: str) -> None:
        self.id = id_
        self.name = name
        self.aliases: list[str] = []
        self.category = category
        self.barcodes: list[str] = []
        self.brands: list[str] = []
        self.source = source

    def add_alias(self, alias: str, canonical_key: str) -> None:
        alias = clean_text(alias, 80)
        if not alias or norm_key(alias) == canonical_key:
            return
        if alias in self.aliases or len(self.aliases) >= MAX_ALIASES:
            return
        self.aliases.append(alias)

    def add_barcode(self, code: str) -> None:
        code = (code or "").strip()
        if code and code not in self.barcodes and len(self.barcodes) < MAX_BARCODES:
            self.barcodes.append(code)

    def add_brand(self, brand: str) -> None:
        brand = clean_text(brand, 60)
        if brand and brand not in self.brands and len(self.brands) < MAX_BRANDS:
            self.brands.append(brand)


def merge_category(old: str, new: str) -> str:
    rank = dict(CATEGORY_PRIORITY)
    if rank.get(new, 99) < rank.get(old, 99):
        return new
    return old


def load_wikidata(items: dict[str, Entry], source_counts: Counter) -> None:
    base = SOURCES / "wikidata"
    if not base.exists():
        log("  wikidata: no cached pages")
        return
    aliases: dict[str, list[str]] = defaultdict(list)
    qid_to_entry: dict[str, Entry] = {}
    for qid, category in ROOT_CATEGORIES:
        folder = base / qid
        if not folder.exists():
            continue
        for path in sorted(folder.glob("aliases_*.json")):
            rows = json.loads(path.read_text(encoding="utf-8"))
            for row in rows:
                uri = row.get("item", {}).get("value", "")
                alt = row.get("alt", {}).get("value", "")
                q = uri.rsplit("/", 1)[-1]
                if q and alt:
                    aliases[q].append(alt)
        for path in sorted(folder.glob("labels_*.json")):
            if path.name.startswith("labels_hi"):
                continue
            rows = json.loads(path.read_text(encoding="utf-8"))
            for row in rows:
                uri = row.get("item", {}).get("value", "")
                label = row.get("label", {}).get("value", "")
                q = uri.rsplit("/", 1)[-1]
                if not q or not label:
                    continue
                name = clean_text(label, 90)
                key = norm_key(name)
                if len(key) < 2:
                    continue
                source_counts["wikidata_rows"] += 1
                if key in items:
                    entry = items[key]
                    entry.category = merge_category(entry.category, category)
                else:
                    entry = Entry(f"wd:{q}", name, category, "wikidata")
                    items[key] = entry
                qid_to_entry.setdefault(q, entry)
                for alt in aliases.get(q, []):
                    entry.add_alias(alt, key)

    # Hindi rdfs:label values (cached by fetch_wikidata_hi.py) become aliases.
    hi_count = 0
    for qid, _ in ROOT_CATEGORIES:
        folder = base / qid
        if not folder.exists():
            continue
        for path in sorted(folder.glob("labels_hi_*.json")):
            rows = json.loads(path.read_text(encoding="utf-8"))
            for row in rows:
                uri = row.get("item", {}).get("value", "")
                label = row.get("label", {}).get("value", "")
                q = uri.rsplit("/", 1)[-1]
                entry = qid_to_entry.get(q)
                if entry is not None and label:
                    before = len(entry.aliases)
                    entry.add_alias(label, norm_key(entry.name))
                    if len(entry.aliases) > before:
                        hi_count += 1
    source_counts["wikidata_hi_aliases"] = hi_count


def load_foodon(items: dict[str, Entry], source_counts: Counter) -> None:
    path = SOURCES / "foodon" / "foodon.owl"
    if not path.exists():
        log("  foodon: missing foodon.owl")
        return
    text = path.read_text(encoding="utf-8", errors="replace")
    blocks = re.findall(r"<owl:Class\b.*?</owl:Class>", text, flags=re.S)
    for block in blocks:
        about = re.search(r'rdf:about="([^"]+)"', block)
        label = re.search(r'<rdfs:label xml:lang="en">([^<]+)</rdfs:label>', block)
        if not about or not label:
            continue
        iri = about.group(1)
        if "/FOODON_" not in iri and "/FAO_" not in iri:
            continue
        if re.search(r'owl:deprecated[^>]*>\s*true', block):
            continue
        name = clean_text(_unescape_xml(label.group(1)), 90)
        if len(name) < 2 or FOODON_JUNK.search(name):
            continue
        key = norm_key(name)
        if len(key) < 2:
            continue
        source_counts["foodon_rows"] += 1
        ident = iri.rsplit("/", 1)[-1]
        if key in items:
            entry = items[key]
        else:
            entry = Entry(f"foodon:{ident}", name, "ingredient", "foodon")
            items[key] = entry
        for syn in re.findall(r'<obo:IAO_0000118 xml:lang="en">([^<]+)</obo:IAO_0000118>', block):
            entry.add_alias(_unescape_xml(syn), key)


def _unescape_xml(text: str) -> str:
    return (text.replace("&amp;", "&").replace("&lt;", "<").replace("&gt;", ">")
            .replace("&quot;", '"').replace("&apos;", "'"))


def add_off_record(items: dict[str, Entry], source_counts: Counter, tag: str,
                   code: str, name: str, brand: str, categories: list[str]) -> None:
    name = clean_text(name, 90)
    key = norm_key(name)
    if len(key) < 2 or not re.search(r"[a-z]", key):
        return
    source_counts[f"{tag}_rows"] += 1
    if key in items:
        entry = items[key]
        entry.category = merge_category(entry.category, "packaged")
    else:
        entry = Entry(f"off:{code or key}", name, "packaged", "openfoodfacts")
        items[key] = entry
    entry.add_barcode(code)
    if brand:
        entry.add_brand(brand)
        for part in brand.split(",")[:2]:
            entry.add_alias(part, key)
    for cat in categories[:3]:
        cleaned = clean_text(cat.replace("-", " "), 60)
        if cleaned and cleaned not in ("food", "foods"):
            entry.add_alias(cleaned, key)


def load_off_india(items: dict[str, Entry], source_counts: Counter) -> None:
    folder = SOURCES / "off_india"
    if not folder.exists():
        return
    paths = sorted(folder.glob("page_*.jsonl"))
    rows = 0
    for path in paths:
        with path.open(encoding="utf-8") as handle:
            for line in handle:
                line = line.strip()
                if not line:
                    continue
                try:
                    rec = json.loads(line)
                except json.JSONDecodeError:
                    continue
                rows += 1
                cats = [str(c).split(":", 1)[-1] for c in (rec.get("categories") or [])]
                add_off_record(items, source_counts, "off_india", str(rec.get("code") or ""),
                               str(rec.get("name") or ""), str(rec.get("brand") or ""), cats)
    log(f"  off_india: {len(paths)} pages, {rows} raw rows")


def load_off_global(items: dict[str, Entry], source_counts: Counter) -> None:
    path = SOURCES / "off_global" / "products.jsonl"
    if not path.exists():
        log("  off_global: missing products.jsonl")
        return
    rows = 0
    with path.open(encoding="utf-8") as handle:
        for line in handle:
            line = line.strip()
            if not line:
                continue
            try:
                rec = json.loads(line)
            except json.JSONDecodeError:
                continue
            rows += 1
            add_off_record(items, source_counts, "off_global", str(rec.get("code") or ""),
                           str(rec.get("name") or ""), str(rec.get("brand") or ""),
                           [str(c) for c in (rec.get("categories") or [])])
    log(f"  off_global: {rows} raw rows")


def main() -> None:
    ensure_dirs()
    items: dict[str, Entry] = {}
    source_counts: Counter = Counter()
    load_wikidata(items, source_counts)
    log(f"after wikidata: {len(items)} unique names ({dict(source_counts)})")
    load_foodon(items, source_counts)
    log(f"after foodon: {len(items)} unique names ({dict(source_counts)})")
    load_off_india(items, source_counts)
    log(f"after off_india: {len(items)} unique names ({dict(source_counts)})")
    load_off_global(items, source_counts)
    log(f"after off_global: {len(items)} unique names ({dict(source_counts)})")

    records = sorted(items.values(), key=lambda e: (e.category, norm_key(e.name)))
    target = CATALOG / "foods.jsonl"
    tmp = target.with_suffix(".tmp")
    with tmp.open("w", encoding="utf-8", newline="\n") as handle:
        for entry in records:
            row = {
                "id": entry.id,
                "name": entry.name,
                "aliases": entry.aliases,
                "category": entry.category,
                "barcodes": entry.barcodes,
                "brands": entry.brands,
            }
            handle.write(json.dumps(row, ensure_ascii=False, separators=(",", ":")) + "\n")
    tmp.replace(target)

    by_category = Counter(e.category for e in records)
    by_source = Counter(e.source for e in records)
    with_alias = sum(1 for e in records if e.aliases)
    with_barcode = sum(1 for e in records if e.barcodes)
    stats = {
        "target": 100_000,
        "foods": len(records),
        "byCategory": dict(by_category.most_common()),
        "bySource": dict(by_source.most_common()),
        "withAliases": with_alias,
        "withBarcodes": with_barcode,
        "totalBarcodes": sum(len(e.barcodes) for e in records),
        "rawRows": dict(source_counts),
        "bytes": target.stat().st_size,
        "sources": {
            "wikidata": {"license": "CC0 1.0", "url": "https://query.wikidata.org/"},
            "foodon": {"license": "CC BY 4.0", "url": "https://foodontology.github.io/foodon/"},
            "openfoodfacts": {"license": "ODbL 1.0", "url": "https://world.openfoodfacts.org/"},
        },
    }
    write_json(CATALOG / "stats.json", stats)
    log(json.dumps(stats, indent=2))
    if len(records) < 100_000:
        log(f"WARNING: catalogue has {len(records)} foods, below the 100,000 target")


if __name__ == "__main__":
    main()
