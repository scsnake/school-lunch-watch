"""HTTP/1.1 fetcher with on-disk cache, retries with backoff, and a worker pool."""
from __future__ import annotations

import hashlib
import json
import logging
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from typing import Callable, Iterable, TypeVar
from urllib.parse import urlencode

import httpx

log = logging.getLogger("pipeline.http")
T = TypeVar("T")
R = TypeVar("R")

UA = "school-lunch-watch/0.1 (public-interest data project; polite crawler)"


class FetchError(Exception):
    pass


def build_url(base: str, params: dict | None = None) -> str:
    if not params:
        return base
    return f"{base}?{urlencode(params, safe=',')}"


class Fetcher:
    def __init__(self, cache_dir: Path | str = "cache", workers: int = 4, ttl_hours: float = 24,
                 timeout: float = 30, retries: int = 3, delay: float = 0.05, use_cache: bool = True):
        self.cache_dir = Path(cache_dir)
        self.cache_dir.mkdir(parents=True, exist_ok=True)
        self.workers = workers
        self.ttl = ttl_hours * 3600
        self.retries = retries
        self.delay = delay
        self.use_cache = use_cache
        self._sem = threading.Semaphore(workers)
        self.client = httpx.Client(http2=False, timeout=timeout, follow_redirects=True,
                                   headers={"User-Agent": UA})
        self.stats = {"requests": 0, "cache_hits": 0, "errors": 0}
        self._lock = threading.Lock()

    def _bump(self, key: str) -> None:
        with self._lock:
            self.stats[key] += 1

    def _path(self, url: str, headers: dict | None) -> Path:
        h = hashlib.sha1(url.encode()).hexdigest()
        return self.cache_dir / h[:2] / f"{h}.txt"

    def get_text(self, url: str, headers: dict | None = None, ttl: float | None = None,
                 retries: int | None = None, timeout: float | None = None) -> str:
        path = self._path(url, headers)
        ttl_s = self.ttl if ttl is None else ttl
        if self.use_cache and path.exists() and time.time() - path.stat().st_mtime < ttl_s:
            self._bump("cache_hits")
            return path.read_text(encoding="utf-8")
        attempts = (self.retries if retries is None else retries) + 1
        last: Exception | None = None
        for i in range(attempts):
            try:
                with self._sem:
                    time.sleep(self.delay)
                    self._bump("requests")
                    r = self.client.get(url, headers=headers, timeout=timeout)
                if r.status_code == 200:
                    text = r.text
                    path.parent.mkdir(parents=True, exist_ok=True)
                    tmp = path.with_suffix(f".{threading.get_ident()}.tmp")
                    tmp.write_text(text, encoding="utf-8")
                    tmp.replace(path)
                    return text
                last = FetchError(f"HTTP {r.status_code} for {url}")
                if r.status_code in (400, 401, 403, 404):
                    break  # not retryable
            except httpx.HTTPError as e:
                last = FetchError(f"{type(e).__name__}: {e} for {url}")
            if i < attempts - 1:
                time.sleep(min(2 ** i, 8))
        self._bump("errors")
        raise FetchError(str(last))

    def get_json(self, url: str, headers: dict | None = None, **kw):
        text = self.get_text(url, headers=headers, **kw)
        try:
            return json.loads(text)
        except json.JSONDecodeError as e:
            # A bad body must not stay cached.
            try:
                self._path(url, headers).unlink()
            except FileNotFoundError:
                pass
            raise FetchError(f"invalid JSON from {url}: {e}") from e

    def pmap(self, fn: Callable[[T], R], items: Iterable[T]) -> list[tuple[T, R | None, Exception | None]]:
        """Run fn over items in the pool. Never raises; returns (item, result, error)."""
        items = list(items)

        def run(item):
            try:
                return item, fn(item), None
            except Exception as e:  # noqa: BLE001 - per-item isolation
                return item, None, e

        with ThreadPoolExecutor(max_workers=self.workers) as ex:
            return list(ex.map(run, items))

    def close(self) -> None:
        self.client.close()
