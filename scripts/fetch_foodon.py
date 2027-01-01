"""Download the FoodOn ontology (CC BY 4.0) into sources/foodon/foodon.owl."""
from __future__ import annotations

from common import SOURCES, download_file, ensure_dirs, log

FOODON_URL = "https://raw.githubusercontent.com/FoodOntology/foodon/master/foodon.owl"


def main() -> None:
    ensure_dirs()
    target = SOURCES / "foodon" / "foodon.owl"
    download_file(FOODON_URL, target, timeout=300)
    log(f"FoodOn ready: {target}")


if __name__ == "__main__":
    main()
