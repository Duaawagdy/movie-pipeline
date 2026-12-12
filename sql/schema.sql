-- Normalised schema: movies <-> genres (many-to-many), movies <-> people via cast (many-to-many)

CREATE TABLE IF NOT EXISTS genres (
    genre_id INTEGER PRIMARY KEY,
    name     TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS people (
    person_id            INTEGER PRIMARY KEY,
    name                 TEXT NOT NULL,
    known_for_department TEXT
);

CREATE TABLE IF NOT EXISTS movies (
    movie_id          INTEGER PRIMARY KEY,
    title             TEXT NOT NULL,
    original_language TEXT,
    release_date      DATE,
    release_year      SMALLINT,
    runtime_min       SMALLINT,
    budget            BIGINT,
    revenue           BIGINT,
    director          TEXT,
    vote_average      DOUBLE PRECISION,
    vote_count        INTEGER NOT NULL DEFAULT 0,
    tmdb_popularity   DOUBLE PRECISION,
    weighted_rating   DOUBLE PRECISION,
    popularity_score  DOUBLE PRECISION,
    overview          TEXT,
    created_at        TIMESTAMPTZ NOT NULL DEFAULT now(),
    updated_at        TIMESTAMPTZ NOT NULL DEFAULT now()
);

CREATE TABLE IF NOT EXISTS movie_genres (
    movie_id INTEGER REFERENCES movies(movie_id) ON DELETE CASCADE,
    genre_id INTEGER REFERENCES genres(genre_id),
    PRIMARY KEY (movie_id, genre_id)
);

CREATE TABLE IF NOT EXISTS movie_cast (
    credit_id      TEXT PRIMARY KEY,
    movie_id       INTEGER NOT NULL REFERENCES movies(movie_id) ON DELETE CASCADE,
    person_id      INTEGER NOT NULL REFERENCES people(person_id),
    character_name TEXT,
    cast_order     SMALLINT
);

CREATE INDEX IF NOT EXISTS idx_movies_score       ON movies (popularity_score DESC);
CREATE INDEX IF NOT EXISTS idx_movie_genres_genre ON movie_genres (genre_id);
CREATE INDEX IF NOT EXISTS idx_movie_cast_person  ON movie_cast (person_id);

-- Every movie ranked within each of its genres (window function)
CREATE OR REPLACE VIEW movies_ranked_by_genre AS
SELECT
    g.name AS genre,
    m.movie_id,
    m.title,
    m.release_year,
    m.director,
    m.vote_average,
    m.vote_count,
    m.popularity_score,
    ROW_NUMBER() OVER (PARTITION BY g.genre_id ORDER BY m.popularity_score DESC) AS genre_rank
FROM movies m
JOIN movie_genres mg USING (movie_id)
JOIN genres g        USING (genre_id);

-- All-time genre statistics, refreshed at the end of every load
CREATE MATERIALIZED VIEW IF NOT EXISTS genre_stats AS
SELECT
    g.genre_id,
    g.name                                                  AS genre,
    COUNT(*)                                                AS movie_count,
    ROUND(AVG(m.vote_average)::numeric, 2)::float8          AS avg_rating,
    ROUND(AVG(m.popularity_score)::numeric, 2)::float8      AS avg_popularity_score,
    SUM(m.revenue)::bigint                                  AS total_revenue,
    (ARRAY_AGG(m.title ORDER BY m.popularity_score DESC))[1] AS top_movie
FROM genres g
JOIN movie_genres mg USING (genre_id)
JOIN movies m        USING (movie_id)
GROUP BY g.genre_id, g.name;
