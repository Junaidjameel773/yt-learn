"""End-to-end: playlist URL to exported Markdown and Anki files, offline.

Only the outside world is faked: yt-dlp, the transcript API, and the LLM backend. Everything
in between (URL parsing, caching, prompts, parsing replies, exports, the API) runs for real.
"""

from pathlib import Path
from unittest.mock import patch

from fastapi.testclient import TestClient
from youtube_transcript_api import FetchedTranscript, FetchedTranscriptSnippet

from conftest import FakeLLM
from test_exports import _read_apkg
from yt_learn.api import app
from yt_learn.quizzes import Question, Quiz
from yt_learn.summaries import Section, VideoSummary, _PlaylistReply
from yt_learn.transcripts import Segment

client = TestClient(app)

PL = "PLx0sYbCqOb8TBPRdmBHs5Iftvv9TPboYG"  # tests/fixtures/playlist.json
URL = f"https://www.youtube.com/playlist?list={PL}"
INTRO, PART2, OUTRO = "aaaaaaaaaaa", "ccccccccccc", "eeeeeeeeeee"

QUIZ = Quiz(
    questions=[
        Question(
            question="What does the course open with?",
            options=["hello", "goodbye"],
            answer=0,
            explanation="The first words are hello world.",
        )
    ]
)
CARDS = (
    '{"cards": ['
    '{"front": "First word?", "back": "hello", "video": 1, "start": 0},'
    '{"front": "Last video?", "back": "Outro", "video": 3, "start": 75}'
    "]}"
)


def summary(name: str) -> VideoSummary:
    return VideoSummary(
        overview=f"{name} overview",
        key_points=[f"{name} point"],
        sections=[Section(title=f"{name} start", start=0.0)],
    )


def test_playlist_url_to_markdown_and_anki_files(
    fake_llm: FakeLLM, playlist_info, transcript_segments: list[Segment], tmp_path: Path
) -> None:
    fetched = FetchedTranscript(
        snippets=[
            FetchedTranscriptSnippet(s.text, s.start, s.duration) for s in transcript_segments
        ],
        video_id=INTRO,
        language="English",
        language_code="en",
        is_generated=False,
    )
    fake_llm.replies = [
        summary("intro"),
        summary("part2"),
        summary("outro"),
        _PlaylistReply(
            overview="A three-part course.",
            themes=["Greetings"],
            one_liners=["Starts", "Continues", "Ends"],
            learning_order=[1, 2, 3],
        ),
        QUIZ,
        CARDS,
    ]

    with (
        patch("yt_learn.playlists.YoutubeDL") as ydl_cls,
        patch("yt_learn.transcripts.YouTubeTranscriptApi") as transcript_api,
    ):
        ydl_cls.return_value.__enter__.return_value.extract_info.return_value = playlist_info
        transcript_api.return_value.fetch.return_value = fetched

        # URL: private, deleted, and missing entries are dropped.
        resolved = client.post("/videos/resolve", json={"url": URL})
        assert resolved.status_code == 200
        assert [v["video_id"] for v in resolved.json()["videos"]] == [INTRO, PART2, OUTRO]

        # Transcript
        transcript = client.get(f"/videos/{INTRO}/transcript")
        assert transcript.status_code == 200
        assert [s["text"] for s in transcript.json()["segments"]] == ["hello", "world"]

        # Summary, quiz, flashcards
        course = client.post("/summaries", json={"url": URL})
        assert course.status_code == 200
        assert course.json()["learning_order"] == [INTRO, PART2, OUTRO]
        assert "[0s] hello [2s] world" in fake_llm.prompts[0]

        quiz = client.post("/quizzes", json={"url": URL, "count": 1})
        assert quiz.status_code == 200
        assert Quiz.model_validate(quiz.json()) == QUIZ

        cards = client.post("/flashcards", json={"url": URL, "count": 2})
        assert cards.status_code == 200
        assert [(c["video_id"], c["start"]) for c in cards.json()] == [(INTRO, 0.0), (OUTRO, 75.0)]

        # Exports with the same options come entirely from the cache.
        body = {"url": URL, "title": "Greetings course", "quiz_count": 1, "card_count": 2}
        markdown = client.post("/exports/markdown", json=body)
        anki = client.post("/exports/anki", json=body)

    assert fake_llm.replies == []
    assert len(fake_llm.prompts) == 6  # 3 summaries, course, quiz, cards: no repeat calls
    # Once per available video, then cached; skipped playlist entries are never fetched.
    fetched_ids = [c.args[0] for c in transcript_api.return_value.fetch.call_args_list]
    assert fetched_ids == [INTRO, PART2, OUTRO]

    out = tmp_path / "out"
    out.mkdir()
    for response, name in [(markdown, "greetings-course.md"), (anki, "greetings-course.apkg")]:
        assert response.status_code == 200
        assert response.headers["content-disposition"] == f'attachment; filename="{name}"'
        (out / name).write_bytes(response.content)

    notes = (out / "greetings-course.md").read_text(encoding="utf-8")
    assert notes.startswith("# Greetings course\n\n## Course summary\n\nA three-part course.\n")
    for title, overview in [("Intro", "intro"), ("Part 2", "part2"), ("Outro", "outro")]:
        assert f"## {title}\n\n[Watch on YouTube]" in notes
        assert f"{overview} overview" in notes
    assert (
        "**Q:** First word?\\\n  **A:** hello ([0:00](https://youtu.be/aaaaaaaaaaa?t=0))" in notes
    )
    assert (
        "**Q:** Last video?\\\n  **A:** Outro ([1:15](https://youtu.be/eeeeeeeeeee?t=75))" in notes
    )
    assert "## Quiz\n\n1. What does the course open with?" in notes
    assert "**Answer:** A. hello - The first words are hello world." in notes

    decks, rows = _read_apkg(out / "greetings-course.apkg", out)
    assert "Greetings course" in {d["name"] for d in decks.values()}
    assert [fields.split("\x1f")[:2] for _, fields in rows] == [
        ["First word?", "hello"],
        ["Last video?", "Outro"],
    ]
    assert 'href="https://youtu.be/eeeeeeeeeee?t=75"' in rows[1][1]
