"""Streamlit UI for yt-learn. Run with `uv run streamlit run ui/app.py`."""

import json
import urllib.error
import urllib.request

import streamlit as st

from yt_learn.config import get_settings


class ApiError(Exception):
    """An API call failed; the message is meant to be shown to the user."""


def api_post(path: str, payload: dict) -> dict:
    """POST JSON to the yt-learn API and return the decoded reply."""
    url = get_settings().api_url.rstrip("/") + path
    request = urllib.request.Request(
        url,
        data=json.dumps(payload).encode(),
        headers={"Content-Type": "application/json"},
    )
    try:
        with urllib.request.urlopen(request) as response:
            return json.load(response)
    except urllib.error.HTTPError as exc:
        raise ApiError(f"API error {exc.code}: {_detail(exc)}") from exc
    except urllib.error.URLError as exc:
        raise ApiError(f"Cannot reach the API at {url}: {exc.reason}") from exc


def _detail(exc: urllib.error.HTTPError) -> str:
    """Pull FastAPI's `detail` out of an error reply, falling back to the HTTP reason."""
    try:
        detail = json.load(exc)["detail"]
    except (ValueError, KeyError, TypeError):
        return str(exc.reason)
    if isinstance(detail, list):  # request validation errors
        return "; ".join(str(item.get("msg", item)) for item in detail)
    return str(detail)


st.title("yt-learn")
url = st.text_input("YouTube video or playlist URL")

if st.button("Load videos", disabled=not url.strip()):
    try:
        with st.spinner("Resolving videos..."):
            st.session_state.videos = api_post("/videos/resolve", {"url": url.strip()})["videos"]
    except ApiError as exc:
        st.session_state.pop("videos", None)
        st.error(str(exc))

videos = st.session_state.get("videos")
if videos:
    st.subheader(f"{len(videos)} video{'s' if len(videos) != 1 else ''}")
    for number, video in enumerate(videos, start=1):
        link = f"https://www.youtube.com/watch?v={video['video_id']}"
        st.markdown(f"{number}. [{video['title']}]({link})")
