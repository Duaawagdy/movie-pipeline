"""Transform: clean raw TMDb JSON into relational tables and compute a popularity score.

Popularity score (0-100) blends three signals, each min-max normalised:
  60%  weighted rating  - IMDb-style Bayesian average, so a 9.0 from 12 votes
                          doesn't beat an 8.5 from 30,000 votes
  25%  log(vote count)  - how many people actually rated it
  15%  log(TMDb popularity) - current buzz (views, searches, watchlists)
"""
import logging

import numpy as np
import pandas as pd

log = logging.getLogger(__name__)

TOP_N_CAST = 10
MOVIE_COLS = [
    "movie_id", "title", "original_language", "release_date", "runtime_min", "budget",
    "revenue", "director", "vote_average", "vote_count", "tmdb_popularity", "overview",
]


def _minmax(s: pd.Series) -> pd.Series:
    s = s.astype(float)
    lo, hi = s.min(), s.max()
    if pd.isna(lo) or hi == lo:
        return pd.Series(0.5, index=s.index)
    return (s - lo) / (hi - lo)


def _blank_to_null(s: pd.Series) -> pd.Series:
    s = s.astype("string").str.strip()
    return s.where(s.notna() & (s != ""))


def clean_movies(raw_movies: list[dict]) -> pd.DataFrame:
    rows = []
    for m in raw_movies:
        crew = (m.get("credits") or {}).get("crew") or []
        directors = [c["name"] for c in crew if c.get("job") == "Director" and c.get("name")]
        rows.append({
            "movie_id": m.get("id"),
            "title": m.get("title"),
            "original_language": m.get("original_language"),
            "release_date": m.get("release_date"),
            "runtime_min": m.get("runtime"),
            "budget": m.get("budget"),
            "revenue": m.get("revenue"),
            "director": ", ".join(directors),
            "vote_average": m.get("vote_average"),
            "vote_count": m.get("vote_count"),
            "tmdb_popularity": m.get("popularity"),
            "overview": m.get("overview"),
        })
    df = pd.DataFrame(rows, columns=MOVIE_COLS)
    before = len(df)

    # Identity and required fields
    df = df[df["movie_id"].notna()].drop_duplicates("movie_id")
    df["movie_id"] = df["movie_id"].astype(int)
    for col in ("title", "original_language", "director", "overview"):
        df[col] = _blank_to_null(df[col])
    df = df[df["title"].notna()]

    # Dates: TMDb sends "" for unknown dates
    dates = pd.to_datetime(df["release_date"], errors="coerce")
    df["release_year"] = dates.dt.year.astype("Int64")
    df["release_date"] = dates.dt.date

    # TMDb uses 0 to mean "unknown" for these fields
    for col in ("runtime_min", "budget", "revenue"):
        num = pd.to_numeric(df[col], errors="coerce")
        df[col] = num.where(num > 0).round().astype("Int64")

    df["vote_count"] = pd.to_numeric(df["vote_count"], errors="coerce").fillna(0).astype(int)
    df["vote_average"] = pd.to_numeric(df["vote_average"], errors="coerce")
    df.loc[df["vote_count"] == 0, "vote_average"] = np.nan  # a rating with no votes is meaningless
    df["tmdb_popularity"] = pd.to_numeric(df["tmdb_popularity"], errors="coerce").fillna(0.0)

    log.info("Movies: %d raw -> %d clean (%d dropped)", before, len(df), before - len(df))
    return df.reset_index(drop=True)


def add_popularity_score(df: pd.DataFrame, min_votes_quantile: float = 0.60,
                         weights: tuple[float, float, float] = (0.60, 0.25, 0.15)) -> pd.DataFrame:
    df = df.copy()
    if df.empty:
        df["weighted_rating"] = pd.Series(dtype=float)
        df["popularity_score"] = pd.Series(dtype=float)
        return df

    v = df["vote_count"].astype(float)
    rated = df["vote_count"] > 0
    C = df.loc[rated, "vote_average"].mean() if rated.any() else 0.0  # mean rating across catalogue
    m = max(v.quantile(min_votes_quantile), 1.0)                       # votes needed to be "trusted"
    R = df["vote_average"].fillna(C)
    df["weighted_rating"] = ((v / (v + m)) * R + (m / (v + m)) * C).round(3)

    w_rating, w_votes, w_buzz = weights
    score = (w_rating * _minmax(df["weighted_rating"])
             + w_votes * _minmax(np.log1p(v))
             + w_buzz * _minmax(np.log1p(df["tmdb_popularity"])))
    df["popularity_score"] = (100 * score).round(2)
    return df


def build_genres(raw_genres: list[dict], raw_movies: list[dict]) -> pd.DataFrame:
    """Official genre list, plus any genre that appears on a movie but not in the list."""
    genres = {g["id"]: g["name"] for g in raw_genres}
    for m in raw_movies:
        for g in m.get("genres") or []:
            genres.setdefault(g["id"], g["name"])
    return pd.DataFrame(sorted(genres.items()), columns=["genre_id", "name"])


def build_movie_genres(raw_movies: list[dict], valid_ids: set[int]) -> pd.DataFrame:
    rows = [{"movie_id": m["id"], "genre_id": g["id"]}
            for m in raw_movies if m.get("id") in valid_ids
            for g in m.get("genres") or []]
    return pd.DataFrame(rows, columns=["movie_id", "genre_id"]).drop_duplicates()


def build_cast(raw_movies: list[dict], valid_ids: set[int]) -> tuple[pd.DataFrame, pd.DataFrame]:
    people, cast = {}, []
    for m in raw_movies:
        if m.get("id") not in valid_ids:
            continue
        credits = sorted((m.get("credits") or {}).get("cast") or [], key=lambda c: c.get("order", 999))
        for c in credits[:TOP_N_CAST]:
            pid, name = c.get("id"), (c.get("name") or "").strip()
            if pid is None or not name:
                continue
            people[pid] = {"person_id": pid, "name": name,
                           "known_for_department": c.get("known_for_department")}
            cast.append({
                "credit_id": c.get("credit_id") or f"{m['id']}-{pid}-{c.get('order')}",
                "movie_id": m["id"],
                "person_id": pid,
                "character_name": (c.get("character") or "").strip() or None,
                "cast_order": c.get("order"),
            })
    people_df = pd.DataFrame(people.values(), columns=["person_id", "name", "known_for_department"])
    cast_df = pd.DataFrame(cast, columns=["credit_id", "movie_id", "person_id", "character_name", "cast_order"])
    return people_df, cast_df.drop_duplicates("credit_id")


def summarise_by_genre(movies: pd.DataFrame, movie_genres: pd.DataFrame, genres: pd.DataFrame) -> pd.DataFrame:
    """Batch-level genre report (the database keeps its own all-time version as a materialized view)."""
    cols = ["genre", "movie_count", "avg_rating", "avg_popularity_score", "total_revenue", "top_movie"]
    merged = movie_genres.merge(movies, on="movie_id").merge(genres, on="genre_id")
    if merged.empty:
        return pd.DataFrame(columns=cols)
    top = (merged.sort_values("popularity_score", ascending=False)
                 .groupby("name").head(1)[["name", "title"]]
                 .rename(columns={"title": "top_movie"}))
    stats = (merged.groupby("name")
                   .agg(movie_count=("movie_id", "nunique"),
                        avg_rating=("vote_average", "mean"),
                        avg_popularity_score=("popularity_score", "mean"),
                        total_revenue=("revenue", "sum"))
                   .reset_index()
                   .merge(top, on="name")
                   .rename(columns={"name": "genre"}))
    stats[["avg_rating", "avg_popularity_score"]] = stats[["avg_rating", "avg_popularity_score"]].round(2)
    return stats[cols].sort_values("avg_popularity_score", ascending=False).reset_index(drop=True)


def transform(raw: dict) -> dict[str, pd.DataFrame]:
    raw_movies = raw.get("movies") or []
    movies = add_popularity_score(clean_movies(raw_movies))
    valid_ids = set(movies["movie_id"])
    genres = build_genres(raw.get("genres") or [], raw_movies)
    movie_genres = build_movie_genres(raw_movies, valid_ids)
    people, movie_cast = build_cast(raw_movies, valid_ids)
    return {
        "genres": genres,
        "movies": movies,
        "movie_genres": movie_genres,
        "people": people,
        "movie_cast": movie_cast,
        "genre_summary": summarise_by_genre(movies, movie_genres, genres),
    }
