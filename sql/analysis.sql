-- Example analysis queries to run once the pipeline has loaded data.

-- 1. Top 5 movies per genre
SELECT genre, genre_rank, title, release_year, popularity_score
FROM movies_ranked_by_genre
WHERE genre_rank <= 5
ORDER BY genre, genre_rank;

-- 2. Directors with the highest average score (at least 3 films)
SELECT director, COUNT(*) AS films, ROUND(AVG(popularity_score)::numeric, 1) AS avg_score
FROM movies
WHERE director IS NOT NULL
GROUP BY director
HAVING COUNT(*) >= 3
ORDER BY avg_score DESC
LIMIT 10;

-- 3. Actors who appear most often in the top 100 movies
WITH top_100 AS (
    SELECT movie_id FROM movies ORDER BY popularity_score DESC LIMIT 100
)
SELECT p.name, COUNT(*) AS appearances
FROM top_100 t
JOIN movie_cast mc USING (movie_id)
JOIN people p      USING (person_id)
GROUP BY p.name
ORDER BY appearances DESC
LIMIT 10;

-- 4. Best-rated genre in each decade
SELECT decade, genre, avg_rating
FROM (
    SELECT (m.release_year / 10) * 10 AS decade,
           g.name AS genre,
           ROUND(AVG(m.vote_average)::numeric, 2) AS avg_rating,
           RANK() OVER (PARTITION BY (m.release_year / 10) * 10
                        ORDER BY AVG(m.vote_average) DESC) AS rnk
    FROM movies m
    JOIN movie_genres mg USING (movie_id)
    JOIN genres g        USING (genre_id)
    WHERE m.release_year IS NOT NULL
    GROUP BY 1, 2
    HAVING COUNT(*) >= 3
) t
WHERE rnk = 1
ORDER BY decade;

-- 5. Return on investment by genre (only movies with known budget and revenue)
SELECT g.name AS genre,
       COUNT(*) AS movies,
       ROUND(AVG(m.revenue::numeric / m.budget), 2) AS avg_revenue_multiple
FROM movies m
JOIN movie_genres mg USING (movie_id)
JOIN genres g        USING (genre_id)
WHERE m.budget > 0 AND m.revenue > 0
GROUP BY g.name
ORDER BY avg_revenue_multiple DESC;
