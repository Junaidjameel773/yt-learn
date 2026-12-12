"""Streamlit UI for yt-learn. Run with `uv run streamlit run ui/app.py`."""

import json
import urllib.error
import urllib.request
from collections.abc import Callable
from email.message import Message

import streamlit as st

from yt_learn.config import get_settings
from yt_learn.exports import _timestamp


class ApiError(Exception):
    """An API call failed; the message is meant to be shown to the user."""


def _send(path: str, payload: dict) -> tuple[bytes, Message]:
    """POST JSON to the yt-learn API and return the reply body and headers."""
    url = get_settings().api_url.rstrip("/") + path
    request = urllib.request.Request(
        url,
        data=json.dumps(payload).encode(),
        headers={"Content-Type": "application/json"},
    )
    try:
        with urllib.request.urlopen(request) as response:
            return response.read(), response.headers
    except urllib.error.HTTPError as exc:
        raise ApiError(f"API error {exc.code}: {_detail(exc)}") from exc
    except urllib.error.URLError as exc:
        raise ApiError(f"Cannot reach the API at {url}: {exc.reason}") from exc


def api_post(path: str, payload: dict) -> dict:
    """POST JSON to the yt-learn API and return the decoded reply."""
    return json.loads(_send(path, payload)[0])


def api_download(path: str, payload: dict) -> tuple[bytes, str | None]:
    """POST JSON to an export endpoint and return the file and the name the API gave it."""
    body, headers = _send(path, payload)
    return body, headers.get_filename()


def _detail(exc: urllib.error.HTTPError) -> str:
    """Pull FastAPI's `detail` out of an error reply, falling back to the HTTP reason."""
    try:
        detail = json.load(exc)["detail"]
    except (ValueError, KeyError, TypeError):
        return str(exc.reason)
    if isinstance(detail, list):  # request validation errors
        return "; ".join(str(item.get("msg", item)) for item in detail)
    return str(detail)


def reset_quiz() -> None:
    """Forget the quiz answers and score."""
    for key in [k for k in st.session_state if str(k).startswith("answer_")]:
        del st.session_state[key]
    st.session_state.pop("quiz_checked", None)


def generate(
    key: str, path: str, label: str, call: Callable[[str, dict], object] = api_post
) -> None:
    """A button that POSTs the loaded URL to `path` and keeps the reply in session state."""
    if st.button(f"Generate {label}", key=f"generate_{key}"):
        try:
            with st.spinner(f"Generating {label}..."):
                st.session_state[key] = call(path, {"url": st.session_state.url})
        except ApiError as exc:
            st.error(str(exc))
        else:
            if key == "quiz":
                reset_quiz()


def show_summary(summary: dict, video_id: str) -> None:
    st.write(summary["overview"])
    if "themes" in summary:  # playlist summary
        st.markdown("**Themes**\n\n" + "\n".join(f"- {theme}" for theme in summary["themes"]))
        titles = {video["video_id"]: video["title"] for video in summary["videos"]}
        st.markdown(
            "**Videos**\n\n"
            + "\n".join(f"- **{v['title']}**: {v['one_liner']}" for v in summary["videos"])
        )
        st.markdown(
            "**Suggested order**\n\n"
            + "\n".join(f"1. {titles.get(vid, vid)}" for vid in summary["learning_order"])
        )
    else:
        st.markdown("**Key points**\n\n" + "\n".join(f"- {p}" for p in summary["key_points"]))
        st.markdown(
            "**Sections**\n\n"
            + "\n".join(
                f"- {_timestamp(video_id, s['start'])} {s['title']}" for s in summary["sections"]
            )
        )


def show_quiz(questions: list[dict]) -> None:
    checked = st.session_state.get("quiz_checked", False)
    for number, question in enumerate(questions, start=1):
        options = question["options"]
        choice = st.radio(
            f"{number}. {question['question']}",
            range(len(options)),
            format_func=lambda i, options=options: options[i],
            index=None,
            key=f"answer_{number}",
            disabled=checked,
        )
        if checked:
            answer = question["answer"]
            verdict = "Correct." if choice == answer else f"Wrong. Answer: {options[answer]}."
            st.caption(f"{verdict} {question['explanation']}")
    if checked:
        score = sum(
            st.session_state.get(f"answer_{n}") == q["answer"]
            for n, q in enumerate(questions, start=1)
        )
        st.subheader(f"Score: {score}/{len(questions)}")
        st.button("Try again", on_click=reset_quiz)
    else:
        st.button("Check answers", on_click=lambda: st.session_state.update(quiz_checked=True))


def show_flashcards(cards: list[dict]) -> None:
    st.caption("Click a card to flip it.")
    for card in cards:
        with st.expander(card["front"]):
            st.markdown(f"{card['back']}\n\n{_timestamp(card['video_id'], card['start'])}")


st.title("yt-learn")
url = st.text_input("YouTube video or playlist URL")

if st.button("Load videos", disabled=not url.strip()):
    for key in ("videos", "url", "summary", "quiz", "flashcards", "markdown", "anki"):
        st.session_state.pop(key, None)
    reset_quiz()
    try:
        with st.spinner("Resolving videos..."):
            st.session_state.videos = api_post("/videos/resolve", {"url": url.strip()})["videos"]
        st.session_state.url = url.strip()
    except ApiError as exc:
        st.error(str(exc))

videos = st.session_state.get("videos")
if videos:
    st.subheader(f"{len(videos)} video{'s' if len(videos) != 1 else ''}")
    for number, video in enumerate(videos, start=1):
        link = f"https://www.youtube.com/watch?v={video['video_id']}"
        st.markdown(f"{number}. [{video['title']}]({link})")

    summary_tab, quiz_tab, cards_tab, export_tab = st.tabs(
        ["Summary", "Quiz", "Flashcards", "Export"]
    )
    with summary_tab:
        generate("summary", "/summaries", "summary")
        if "summary" in st.session_state:
            show_summary(st.session_state.summary, videos[0]["video_id"])
    with quiz_tab:
        generate("quiz", "/quizzes", "quiz")
        if "quiz" in st.session_state:
            show_quiz(st.session_state.quiz["questions"])
    with cards_tab:
        generate("flashcards", "/flashcards", "flashcards")
        if "flashcards" in st.session_state:
            show_flashcards(st.session_state.flashcards)
    with export_tab:
        for key, label, mime in (
            ("markdown", "Markdown notes", "text/markdown"),
            ("anki", "Anki deck", "application/apkg"),
        ):
            generate(key, f"/exports/{key}", label, api_download)
            if key in st.session_state:
                data, file_name = st.session_state[key]
                st.download_button(
                    f"Download {file_name or label}",
                    data,
                    file_name=file_name,
                    mime=mime,
                    key=f"download_{key}",
                    on_click="ignore",
                )
