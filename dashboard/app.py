"""Streamlit dashboard: streamlit run dashboard/app.py"""
import os

import pandas as pd
import plotly.express as px
import streamlit as st
from dotenv import load_dotenv
from sqlalchemy import create_engine, text

load_dotenv()
DATABASE_URL = os.getenv("DATABASE_URL", "postgresql://movies:movies@localhost:5432/movies")

st.set_page_config(page_title="Top Movies by Genre", page_icon="🎬", layout="wide")


@st.cache_resource
def get_engine():
    return create_engine(DATABASE_URL)


@st.cache_data(ttl=600)
def query(sql: str, **params) -> pd.DataFrame:
    with get_engine().connect() as conn:
        return pd.read_sql(text(sql), conn, params=params)


st.title("🎬 Top Movies by Genre")
st.caption("Data from TMDb, scored and loaded by the ETL pipeline.")

try:
    stats = query("SELECT * FROM genre_stats ORDER BY avg_popularity_score DESC")
except Exception as exc:
    st.error(f"Couldn't read from the database. Is Postgres running and has the pipeline run?\n\n{exc}")
    st.stop()

if stats.empty:
    st.warning("No data yet. Run `python pipeline.py` first.")
    st.stop()

totals = query("""
    SELECT COUNT(*) AS movies,
           ROUND(AVG(vote_average)::numeric, 2)::float8 AS avg_rating,
           MAX(updated_at) AS last_load
    FROM movies
""").iloc[0]

c1, c2, c3, c4 = st.columns(4)
c1.metric("Movies", f"{int(totals.movies):,}")
c2.metric("Genres", len(stats))
c3.metric("Avg rating", f"{totals.avg_rating:.2f}")
c4.metric("Last load", pd.to_datetime(totals.last_load).strftime("%Y-%m-%d %H:%M"))

with st.sidebar:
    st.header("Filters")
    genre = st.selectbox("Genre", stats["genre"].tolist())
    top_n = st.slider("Number of movies", 5, 25, 10)
    min_votes = st.slider("Minimum votes", 0, 20000, 500, step=500)

top = query("""
    SELECT title, release_year, director, vote_average, vote_count, popularity_score
    FROM movies_ranked_by_genre
    WHERE genre = :genre AND vote_count >= :min_votes
    ORDER BY popularity_score DESC
    LIMIT :n
""", genre=genre, min_votes=min_votes, n=top_n)

st.subheader(f"Top {genre} movies")
if top.empty:
    st.info("No movies match these filters. Try lowering the minimum votes.")
else:
    fig = px.bar(top, x="popularity_score", y="title", orientation="h",
                 hover_data=["release_year", "director", "vote_average", "vote_count"],
                 labels={"popularity_score": "Popularity score", "title": ""})
    fig.update_layout(yaxis={"categoryorder": "total ascending"}, height=40 * len(top) + 120)
    st.plotly_chart(fig, use_container_width=True)
    st.dataframe(top, use_container_width=True, hide_index=True)

st.subheader("All genres")
fig2 = px.scatter(stats, x="avg_rating", y="avg_popularity_score", size="movie_count", text="genre",
                  labels={"avg_rating": "Average rating", "avg_popularity_score": "Average popularity score"})
fig2.update_traces(textposition="top center")
st.plotly_chart(fig2, use_container_width=True)
st.dataframe(stats.drop(columns="genre_id"), use_container_width=True, hide_index=True)
