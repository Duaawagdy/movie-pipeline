# 🎬 Movie Data Pipeline (TMDb → Postgres → Dashboard)

An end-to-end ETL pipeline that extracts movie data from the TMDb API, cleans and scores it with pandas, loads it into a normalised PostgreSQL schema, and serves a **Top Movies by Genre** dashboard with Streamlit.

```mermaid
flowchart LR
    A[TMDb API] -->|Extract: requests, retries, threads| B[(Raw JSON<br/>data/raw)]
    B -->|Transform: pandas| C[Clean tables +<br/>popularity score]
    C -->|Load: idempotent upserts| D[(PostgreSQL)]
    D --> E[Views and<br/>materialized view]
    E --> F[Streamlit dashboard]
```

## Highlights

- **Resilient extraction**: automatic retries with backoff on rate limits (HTTP 429) and server errors, concurrent requests, and raw responses saved so transforms can be replayed without hitting the API.
- **Data cleaning**: deduplication, blank and invalid values turned into proper NULLs (TMDb uses `0` and `""` for "unknown"), date parsing, type enforcement.
- **Custom popularity score (0–100)**: blends a Bayesian weighted rating, vote volume and current buzz (see below).
- **Normalised schema**: movies, genres, people and cast with many-to-many link tables, foreign keys and indexes.
- **Idempotent loads**: `INSERT ... ON CONFLICT DO UPDATE` inside a single transaction, so re-running never creates duplicates and a failure leaves the database unchanged.
- **SQL analytics**: window functions, CTEs, a view ranking movies within each genre, and a materialized view of genre statistics.
- **Tested**: pytest unit tests for the transform logic, run on every push with GitHub Actions.

## The popularity score

A raw average rating is misleading: a film rated 9.0 by 12 people shouldn't outrank one rated 8.6 by 30,000. So the score first computes an IMDb-style **weighted rating**:

```
WR = (v / (v + m)) · R + (m / (v + m)) · C
```

where `R` is the movie's average rating, `v` its vote count, `C` the mean rating across all movies, and `m` the vote count at the 60th percentile. Movies with few votes are pulled toward the average.

The final score is a weighted blend of min-max normalised signals:

| Signal | Weight | Why |
|---|---|---|
| Weighted rating | 60% | Quality, corrected for small samples |
| log(vote count) | 25% | How widely the movie has been seen |
| log(TMDb popularity) | 15% | Current buzz |

## Data model

```mermaid
erDiagram
    movies ||--o{ movie_genres : has
    genres ||--o{ movie_genres : has
    movies ||--o{ movie_cast : has
    people ||--o{ movie_cast : "acts in"
```

Plus `movies_ranked_by_genre` (view, uses `ROW_NUMBER() OVER (PARTITION BY genre ...)`) and `genre_stats` (materialized view, refreshed after each load).

## Run it yourself

**Requirements:** Python 3.10+, Docker, and a free [TMDb API key](https://www.themoviedb.org/settings/api).

```bash
git clone <your-repo-url> && cd movie-pipeline
python -m venv .venv && source .venv/bin/activate     # Windows: .venv\Scripts\activate
pip install -r requirements.txt

cp .env.example .env          # then paste your TMDb "API Read Access Token" into .env
docker compose up -d          # start Postgres

python pipeline.py --pages 10 # ~200 movies
streamlit run dashboard/app.py
```

Useful options:

```bash
python pipeline.py --pages 25 --sort-by popularity.desc   # trending movies instead of most-voted
python pipeline.py --dry-run                              # extract + transform only
python pipeline.py --raw-file data/raw/tmdb_XXXX.json     # replay a saved extract, no API calls
pytest -v                                                 # run tests
```

Explore the data with the example queries in [`sql/analysis.sql`](sql/analysis.sql) (top directors, actors who appear most in the top 100, best genre per decade, return on investment by genre):

```bash
docker exec -it movies-db psql -U movies -d movies
```

## Project structure

```
├── pipeline.py            # CLI entry point: extract → transform → load
├── src/
│   ├── extract.py         # TMDb API client
│   ├── transform.py       # cleaning, popularity score, genre summary
│   └── load.py            # Postgres upserts
├── sql/
│   ├── schema.sql         # tables, indexes, views
│   └── analysis.sql       # example analytical queries
├── dashboard/app.py       # Streamlit dashboard
├── tests/                 # pytest unit tests
└── docker-compose.yml     # local Postgres
```

## Possible next steps

- Schedule daily runs with Airflow, Prefect, or a cron GitHub Action
- Swap Postgres for BigQuery (`pandas-gbq`) to compare a warehouse workflow
- Incremental loads using TMDb's `/movie/changes` endpoint
- Add dbt models on top of the raw tables

---
*This product uses the TMDb API but is not endorsed or certified by TMDb.*
