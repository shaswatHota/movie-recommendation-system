import streamlit as st
import requests
import os
from dotenv import load_dotenv
import kagglehub
import pandas as pd
import numpy as np
from sklearn.feature_extraction.text import CountVectorizer
from sklearn.metrics.pairwise import cosine_similarity
from rapidfuzz import process
import ast

load_dotenv()

OMDB_API_KEY = os.getenv('OMDB_API_KEY')

STANDBY_POSTER = "https://c.tenor.com/NM05_o_jGqAAAAAd/tenor.gif"


# ------------ Data Loading & Model Building (On-the-fly) ------------

@st.cache_data(show_spinner="Loading movie data...")
def load_and_build_model():
    path = kagglehub.dataset_download("tmdb/tmdb-movie-metadata")
    credits_path = f"{path}/tmdb_5000_credits.csv"
    movies_path = f"{path}/tmdb_5000_movies.csv"

    credits_df = pd.read_csv(credits_path)
    movies_df = pd.read_csv(movies_path)

    # Merge on title
    credits_df.rename(columns={"movie_id": "id"}, inplace=True)
    movies_df = movies_df.merge(credits_df, on="id")

    # Keep relevant columns
    movies_df = movies_df[['id', 'title_x', 'overview', 'genres', 'keywords', 'cast', 'crew']]
    movies_df.rename(columns={'title_x': 'title'}, inplace=True)
    movies_df.dropna(inplace=True)

    def parse_list(obj):
        try:
            return [i['name'] for i in ast.literal_eval(obj)]
        except:
            return []

    def get_director(obj):
        try:
            for i in ast.literal_eval(obj):
                if i['job'] == 'Director':
                    return [i['name']]
            return []
        except:
            return []

    def top3(obj):
        try:
            return [i['name'] for i in ast.literal_eval(obj)][:3]
        except:
            return []

    movies_df['genres']   = movies_df['genres'].apply(parse_list)
    movies_df['keywords'] = movies_df['keywords'].apply(parse_list)
    movies_df['cast']     = movies_df['cast'].apply(top3)
    movies_df['crew']     = movies_df['crew'].apply(get_director)
    movies_df['overview'] = movies_df['overview'].apply(lambda x: x.split())

    # Remove spaces so multi-word names are treated as single tokens
    def collapse(lst):
        return [i.replace(" ", "") for i in lst]

    movies_df['genres']   = movies_df['genres'].apply(collapse)
    movies_df['keywords'] = movies_df['keywords'].apply(collapse)
    movies_df['cast']     = movies_df['cast'].apply(collapse)
    movies_df['crew']     = movies_df['crew'].apply(collapse)

    movies_df['tags'] = (
        movies_df['overview'] +
        movies_df['genres'] +
        movies_df['keywords'] +
        movies_df['cast'] +
        movies_df['crew']
    )

    final_df = movies_df[['id', 'title', 'tags']].copy()
    final_df['tags'] = final_df['tags'].apply(lambda x: " ".join(x).lower())

    cv = CountVectorizer(max_features=5000, stop_words='english')
    vectors = cv.fit_transform(final_df['tags']).toarray()
    similarity = cosine_similarity(vectors)

    return final_df, similarity


movies_df, similarity = load_and_build_model()
movie_list = movies_df['title'].values


# ------------ Top 10 ------------

@st.cache_data(show_spinner=False)
def get_top10_titles():
    """Top 10 movies by vote_average * vote_count weight from TMDB dataset"""
    path = kagglehub.dataset_download("tmdb/tmdb-movie-metadata")
    movies_path = f"{path}/tmdb_5000_movies.csv"
    raw = pd.read_csv(movies_path)[['title', 'vote_average', 'vote_count']]
    raw = raw[raw['vote_count'] >= 500]
    raw['score'] = raw['vote_average'] * np.log1p(raw['vote_count'])
    return raw.sort_values('score', ascending=False).head(10)['title'].tolist()


# ------------ Helper Functions ------------

def fetch_details(movie_title):
    url = f"https://www.omdbapi.com/?t={movie_title}&apikey={OMDB_API_KEY}"
    try:
        response = requests.get(url, timeout=5)
        response.raise_for_status()
        data = response.json()
        return data if data.get('Response') == 'True' else None
    except requests.exceptions.RequestException:
        return None


def get_recommended_titles(movie):
    try:
        index = movies_df[movies_df['title'] == movie].index[0]
    except IndexError:
        return []

    distances = sorted(list(enumerate(similarity[index])), reverse=True, key=lambda x: x[1])
    recommended_titles = []

    for i in distances[1:6]:
        movie_title = movies_df.iloc[i[0]].title
        recommended_titles.append(movie_title)

    return recommended_titles


def fuzzy_match_movie(query, choices, limit=5, score_cutoff=50):
    matches = process.extract(query, choices, limit=limit, score_cutoff=score_cutoff)
    return [m[0] for m in matches]


def set_movie_from_recommendation(movie_title):
    st.session_state.final_movie = movie_title
    st.session_state.search_bar = ""


# ------------ UI ------------

st.title("🎬 Movie Recommendation System")

search_query = st.text_input("Search for a movie:", key="search_bar")

if search_query:
    matches = fuzzy_match_movie(search_query, list(movie_list))

    if matches:
        matched_title = st.selectbox("Choose the closest match:", matches, key="fuzzy_select")

        if matched_title:
            st.session_state.final_movie = matched_title
    else:
        st.warning("No similar movie found. Try a different spelling.")
        st.session_state.final_movie = None


if st.session_state.get('final_movie') and search_query:
    movie_details = fetch_details(st.session_state.final_movie)

    st.subheader("Your Searched Result")

    if movie_details:
        col1_details, col2_details = st.columns([1, 2])
        with col1_details:
            poster_url = movie_details.get('Poster')
            if poster_url and poster_url != 'N/A':
                st.image(poster_url, caption=st.session_state.final_movie)
            else:
                st.write("No Poster Available")
        with col2_details:
            st.markdown(f"**Plot:** {movie_details.get('Plot', 'N/A')}")
            st.markdown(f"**Genre:** {movie_details.get('Genre', 'N/A')}")
            st.markdown(f"**Director:** {movie_details.get('Director', 'N/A')}")
            st.markdown(f"**Cast:** {movie_details.get('Actors', 'N/A')}")
            st.markdown(f"**Country:** {movie_details.get('Country', 'N/A')}")
            st.markdown(f"**Rotten Tomatoes:** {movie_details.get('Ratings', [])[1].get('Value', 'N/A') if len(movie_details.get('Ratings', [])) > 1 else 'N/A'}")
            st.markdown(f"**Metacritic:** {movie_details.get('Ratings', [])[2].get('Value', 'N/A') if len(movie_details.get('Ratings', [])) > 2 else 'N/A'}")

        st.subheader("You May Also Like")

        recommended_titles = get_recommended_titles(st.session_state.final_movie)

        if recommended_titles:
            cols = st.columns(5)
            poster_placeholders = []

            for idx, movie_title in enumerate(recommended_titles):
                with cols[idx]:
                    poster_placeholder = st.empty()
                    poster_placeholders.append(poster_placeholder)
                    poster_placeholder.image(STANDBY_POSTER, use_container_width=True)
                    st.button(
                        label=movie_title,
                        key=f"rec_{movie_title}",
                        on_click=set_movie_from_recommendation,
                        args=(movie_title,)
                    )

            for idx, movie_title in enumerate(recommended_titles):
                details = fetch_details(movie_title)
                if details and details.get('Poster') not in (None, 'N/A'):
                    poster_placeholders[idx].image(details.get('Poster'), use_container_width=True)
                else:
                    poster_placeholders[idx].image(STANDBY_POSTER, use_container_width=True)
        else:
            st.warning("Could not find recommendations for this movie.")
    else:
        st.error(f"Could not fetch details for '{st.session_state.final_movie}'.")

else:
    # ------------ Top 10 Homepage ------------
    st.subheader("🏆 Top 10 Rated Movies")
    top10 = get_top10_titles()

    cols1 = st.columns(5)
    for i in range(5):
        with cols1[i]:
            details = fetch_details(top10[i])
            poster = details.get('Poster') if details else None
            st.image(poster if poster and poster != 'N/A' else STANDBY_POSTER, use_container_width=True)
            st.caption(top10[i])

    cols2 = st.columns(5)
    for i in range(5):
        with cols2[i]:
            details = fetch_details(top10[i + 5])
            poster = details.get('Poster') if details else None
            st.image(poster if poster and poster != 'N/A' else STANDBY_POSTER, use_container_width=True)
            st.caption(top10[i + 5])