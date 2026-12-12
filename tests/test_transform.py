import pandas as pd

from src.transform import add_popularity_score, clean_movies, transform


def movie(mid, title="Movie", votes=100, avg=7.0, pop=10.0, genres=((28, "Action"),),
          release="2020-05-01", budget=1_000_000, revenue=5_000_000):
    return {
        "id": mid, "title": title, "release_date": release, "runtime": 120,
        "budget": budget, "revenue": revenue, "vote_average": avg, "vote_count": votes,
        "popularity": pop, "original_language": "en", "overview": "A film.",
        "genres": [{"id": g, "name": n} for g, n in genres],
        "credits": {
            "cast": [{"id": mid * 10, "name": "Actor", "character": "Hero", "order": 0, "credit_id": f"c{mid}"}],
            "crew": [{"name": "Some Director", "job": "Director"}],
        },
    }


def test_removes_duplicates_and_blank_titles():
    df = clean_movies([movie(1), movie(1), movie(2, title="  ")])
    assert df["movie_id"].tolist() == [1]


def test_zero_means_unknown():
    df = clean_movies([movie(1, budget=0, revenue=0, votes=0)])
    assert pd.isna(df.loc[0, "budget"])
    assert pd.isna(df.loc[0, "revenue"])
    assert pd.isna(df.loc[0, "vote_average"])


def test_bad_release_date_becomes_null():
    df = clean_movies([movie(1, release=""), movie(2, release="not-a-date")])
    assert df["release_year"].isna().all()


def test_popularity_score_in_range():
    raw = [movie(i, votes=i * 50, avg=5 + i % 5, pop=i) for i in range(1, 30)]
    scores = add_popularity_score(clean_movies(raw))["popularity_score"]
    assert scores.between(0, 100).all()


def test_many_votes_beat_few_votes_at_similar_rating():
    raw = [movie(1, votes=20, avg=9.0), movie(2, votes=30000, avg=8.6)]
    raw += [movie(i, votes=500, avg=6.5) for i in range(3, 20)]
    df = add_popularity_score(clean_movies(raw)).set_index("movie_id")
    assert df.loc[2, "weighted_rating"] > df.loc[1, "weighted_rating"]


def test_genre_missing_from_official_list_is_added():
    raw = {"genres": [{"id": 28, "name": "Action"}], "movies": [movie(1, genres=((99, "Documentary"),))]}
    tables = transform(raw)
    assert 99 in tables["genres"]["genre_id"].tolist()


def test_genre_summary():
    raw = {
        "genres": [{"id": 28, "name": "Action"}, {"id": 18, "name": "Drama"}],
        "movies": [movie(1, genres=((28, "Action"), (18, "Drama"))), movie(2, genres=((18, "Drama"),))],
    }
    summary = transform(raw)["genre_summary"].set_index("genre")
    assert summary.loc["Drama", "movie_count"] == 2
    assert summary.loc["Action", "movie_count"] == 1


def test_empty_input():
    tables = transform({"genres": [], "movies": []})
    assert tables["movies"].empty
