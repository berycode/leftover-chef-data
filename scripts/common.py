"""Shared helpers for the Leftover Chef data pipeline."""
from __future__ import annotations

import hashlib
import json
import os
import re
import sys
import time
import unicodedata
from pathlib import Path

import requests

ROOT = Path(__file__).resolve().parents[1]
SOURCES = ROOT / "sources"
CATALOG = ROOT / "catalog"
RECIPES = ROOT / "recipes"
DIST = ROOT / "dist"

UA = "LeftoverChefDataProto/0.1 (prototype; https://github.com/berycode/leftover-chef)"
SESSION = requests.Session()
SESSION.headers.update({"User-Agent": UA})

_non_alnum = re.compile(r"[^a-z0-9]+")
_whitespace = re.compile(r"\s+")


def log(*parts: object) -> None:
    print(*parts, flush=True)


def ensure_dirs() -> None:
    for path in (SOURCES, CATALOG, RECIPES, DIST):
        path.mkdir(parents=True, exist_ok=True)


def norm_key(value: str) -> str:
    """Lowercase ASCII-folded key with punctuation collapsed to single spaces."""
    folded = unicodedata.normalize("NFKD", value or "").encode("ascii", "ignore").decode("ascii")
    return _non_alnum.sub(" ", folded.lower()).strip()


def clean_text(value: object, limit: int = 200) -> str:
    text = _whitespace.sub(" ", str(value or "")).strip()
    return text[:limit]


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def write_json(path: Path, payload: object) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(path.suffix + ".tmp")
    with tmp.open("w", encoding="utf-8", newline="\n") as handle:
        handle.write(json.dumps(payload, ensure_ascii=False, indent=2) + "\n")
    os.replace(tmp, path)


def write_jsonl(path: Path, rows) -> int:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(path.suffix + ".tmp")
    count = 0
    with tmp.open("w", encoding="utf-8", newline="\n") as handle:
        for row in rows:
            handle.write(json.dumps(row, ensure_ascii=False, separators=(",", ":")) + "\n")
            count += 1
    os.replace(tmp, path)
    return count


def read_jsonl(path: Path):
    if not path.exists():
        return
    with path.open("r", encoding="utf-8") as handle:
        for line in handle:
            line = line.strip()
            if line:
                yield json.loads(line)


def http_get(url: str, *, params: dict | None = None, timeout: int = 60, tries: int = 4,
             stream: bool = False) -> requests.Response:
    last_exc: Exception | None = None
    for attempt in range(1, tries + 1):
        try:
            response = SESSION.get(url, params=params, timeout=timeout, stream=stream)
            if response.status_code in (429, 500, 502, 503, 504):
                raise requests.HTTPError(f"HTTP {response.status_code}", response=response)
            response.raise_for_status()
            return response
        except Exception as exc:  # noqa: BLE001 - retried below, re-raised after the last try
            last_exc = exc
            if attempt < tries:
                wait = 2 ** attempt
                log(f"  retry {attempt}/{tries - 1} in {wait}s: {exc}")
                time.sleep(wait)
    assert last_exc is not None
    raise last_exc


def download_file(url: str, target: Path, *, timeout: int = 180) -> Path:
    if target.exists() and target.stat().st_size > 0:
        log(f"  cached {target} ({target.stat().st_size / 1e6:.1f} MB)")
        return target
    target.parent.mkdir(parents=True, exist_ok=True)
    tmp = target.with_suffix(target.suffix + ".part")
    log(f"  downloading {url}")
    response = http_get(url, timeout=timeout, stream=True)
    with tmp.open("wb") as handle:
        for chunk in response.iter_content(chunk_size=1024 * 1024):
            if chunk:
                handle.write(chunk)
    os.replace(tmp, target)
    log(f"  saved {target} ({target.stat().st_size / 1e6:.1f} MB)")
    return target


def require(condition: bool, message: str) -> None:
    if not condition:
        log(f"ERROR: {message}")
        sys.exit(1)
