"""Extract: pull movies, genres, cast and crew from the TMDb API.

Raw responses are saved untouched to data/raw/ so the transform step can be
re-run without calling the API again (a common data-engineering practice).
"""
import json
import logging
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import datetime, timezone
from pathlib import Path

import requests
from requests.adapters import HTTPAdapter
from urllib3.util.retry import Retry

from src.config import RAW_DIR, TMDB_BASE_URL, TMDB_READ_TOKEN

log = logging.getLogger(__name__)


def make_session() -> requests.Session:
    """HTTP session with auth plus automatic retries for rate limits (429) and server errors."""
    if not TMDB_READ_TOKEN:
        raise RuntimeError("TMDB_READ_TOKEN is not set. Copy .env.example to .env and add your token.")
    session = requests.Session()
    session.headers.update({"Authorization": f"Bearer {TMDB_READ_TOKEN}", "Accept": "application/json"})
    retry = Retry(
        total=5,
        backoff_factor=1.0,
        status_forcelist=(429, 500, 502, 503, 504),
        allowed_methods=("GET",),
        respect_retry_after_header=True,
    )
    session.mount("https://", HTTPAdapter(max_retries=retry, pool_maxsize=16))
    return session


def _get(session: requests.Session, path: str, **params) -> dict:
    resp = session.get(f"{TMDB_BASE_URL}{path}", params=params, timeout=20)
    resp.raise_for_status()
    return resp.json()


def fetch_genres(session) -> list[dict]:
    return _get(session, "/genre/movie/list", language="en-US")["genres"]


def fetch_movie_ids(session, pages: int, sort_by: str) -> list[int]:
    """Use /discover to get candidate movie IDs (20 per page)."""
    ids: list[int] = []
    for page in range(1, pages + 1):
        data = _get(session, "/discover/movie", sort_by=sort_by, page=page,
                    include_adult="false", language="en-US")
        ids.extend(m["id"] for m in data["results"])
        if page >= data.get("total_pages", page):
            break
    return list(dict.fromkeys(ids))  # dedupe, keep order


def fetch_movie_details(session, movie_id: int) -> dict:
    """Full movie record plus cast and crew in a single request."""
    return _get(session, f"/movie/{movie_id}", append_to_response="credits", language="en-US")


def extract(pages: int = 5, sort_by: str = "vote_count.desc", max_workers: int = 8) -> tuple[dict, Path]:
    session = make_session()
    genres = fetch_genres(session)
    ids = fetch_movie_ids(session, pages, sort_by)
    log.info("Found %d movie IDs, fetching details...", len(ids))

    movies, failed = [], []
    with ThreadPoolExecutor(max_workers=max_workers) as pool:
        futures = {pool.submit(fetch_movie_details, session, mid): mid for mid in ids}
        for fut in as_completed(futures):
            mid = futures[fut]
            try:
                movies.append(fut.result())
            except requests.RequestException as exc:
                failed.append(mid)
                log.warning("Failed to fetch movie %s: %s", mid, exc)

    extracted_at = datetime.now(timezone.utc)
    payload = {
        "extracted_at": extracted_at.isoformat(),
        "source": "tmdb",
        "params": {"pages": pages, "sort_by": sort_by},
        "genres": genres,
        "movies": movies,
        "failed_ids": failed,
    }
    RAW_DIR.mkdir(parents=True, exist_ok=True)
    path = RAW_DIR / f"tmdb_{extracted_at:%Y%m%d_%H%M%S}.json"
    path.write_text(json.dumps(payload))
    log.info("Extracted %d movies (%d failed) -> %s", len(movies), len(failed), path)
    return payload, path


def load_raw(path: str | Path) -> dict:
    return json.loads(Path(path).read_text())
