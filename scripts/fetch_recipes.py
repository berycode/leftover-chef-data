"""Download the structured Food.com recipe parquet into sources/recipes/.

Source mirror: https://huggingface.co/datasets/jojogo9/Food_Recipes
(food_recipes.parquet, 132 MB, 231,637 recipes with name, minutes, tags,
ingredients, steps, description and nutrition).

The Food.com data is user-submitted content; the Hugging Face mirror carries no
explicit licence tag. See docs/SOURCES.md for the licence caveats.
"""
from __future__ import annotations

import duckdb

from common import SOURCES, download_file, ensure_dirs, log

URL = "https://huggingface.co/datasets/jojogo9/Food_Recipes/resolve/main/food_recipes.parquet"
TARGET = SOURCES / "recipes" / "food_recipes.parquet"


def main() -> None:
    ensure_dirs()
    path = download_file(URL, TARGET, timeout=900)
    con = duckdb.connect()
    row = con.execute(
        f"""
        SELECT count(*),
               count(*) FILTER (WHERE minutes BETWEEN 1 AND 15),
               count(*) FILTER (WHERE minutes BETWEEN 1 AND 30)
        FROM read_parquet('{path.as_posix()}')
        """
    ).fetchone()
    log(f"recipes parquet: total={row[0]} quick<=15={row[1]} quick<=30={row[2]}")


if __name__ == "__main__":
    main()
