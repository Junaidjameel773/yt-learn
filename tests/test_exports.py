import json
import sqlite3
import zipfile
from pathlib import Path

from yt_learn.exports import to_anki, to_markdown
from yt_learn.flashcards import Flashcard
from yt_learn.playlists import PlaylistVideo
from yt_learn.quizzes import Question, Quiz
from yt_learn.summaries import PlaylistSummary, Section, VideoOneLiner, VideoSummary

FIXTURES = Path(__file__).parent / "fixtures"

INTRO = PlaylistVideo(video_id="aaaaaaaaaaa", title="Intro to Python", duration=600.0)
LOOPS = PlaylistVideo(video_id="bbbbbbbbbbb", title="Loops", duration=4000.0)

INTRO_SUMMARY = VideoSummary(
    overview="What Python is and how to run it.",
    key_points=["Python is interpreted", "Use the REPL to experiment"],
    sections=[Section(title="Welcome", start=0.0), Section(title="Installing", start=95.6)],
)
LOOPS_SUMMARY = VideoSummary(
    overview="How for and while loops work.",
    key_points=["for iterates over any iterable"],
    sections=[Section(title="while loops", start=3725.0)],
)

QUIZ = Quiz(
    questions=[
        Question(
            question="Which loop iterates over an iterable?",
            options=["while", "for"],
            answer=1,
            explanation="for takes any iterable.",
        )
    ]
)

CARDS = [
    Flashcard(
        front="Is Python compiled?", back="No, interpreted", video_id=INTRO.video_id, start=95.6
    ),
    Flashcard(
        front="What ends a while loop?",
        back="A false condition",
        video_id=LOOPS.video_id,
        start=3725.0,
    ),
]


def test_playlist_markdown_matches_fixture() -> None:
    course = PlaylistSummary(
        overview="A short Python course.",
        themes=["Basics", "Control flow"],
        videos=[
            VideoOneLiner(video_id=INTRO.video_id, title=INTRO.title, one_liner="Setup"),
            VideoOneLiner(video_id=LOOPS.video_id, title=LOOPS.title, one_liner="Loops"),
        ],
        learning_order=[INTRO.video_id, LOOPS.video_id],
    )

    markdown = to_markdown(
        "Python course",
        [(INTRO, INTRO_SUMMARY), (LOOPS, LOOPS_SUMMARY)],
        QUIZ,
        CARDS,
        course,
    )

    assert markdown == (FIXTURES / "notes_playlist.md").read_text()


def test_single_video_has_no_course_section_or_empty_parts() -> None:
    summary = VideoSummary(overview="Overview.", key_points=["Point"], sections=[])

    markdown = to_markdown(INTRO.title, [(INTRO, summary)], Quiz(questions=[]), [])

    assert markdown == (
        "# Intro to Python\n\n"
        "## Intro to Python\n\n"
        "[Watch on YouTube](https://youtu.be/aaaaaaaaaaa)\n\n"
        "Overview.\n\n"
        "### Key points\n\n"
        "- Point\n"
    )


def _read_apkg(path: Path, tmp_path: Path) -> tuple[dict, list[tuple[str, str]]]:
    """Return the decks JSON and (guid, fields) rows from an .apkg file."""
    with zipfile.ZipFile(path) as package:
        package.extract("collection.anki2", tmp_path)
    db = sqlite3.connect(tmp_path / "collection.anki2")
    try:
        decks = json.loads(db.execute("SELECT decks FROM col").fetchone()[0])
        notes = db.execute("SELECT guid, flds FROM notes ORDER BY id").fetchall()
    finally:
        db.close()
    return decks, notes


def test_anki_deck_has_one_note_per_card_and_is_named_after_title(tmp_path: Path) -> None:
    path = to_anki("Python course", "PLxyz", CARDS, tmp_path / "deck.apkg")

    decks, notes = _read_apkg(path, tmp_path)

    assert len(notes) == len(CARDS)
    assert "Python course" in {deck["name"] for deck in decks.values()}
    front, back, source = notes[0][1].split("\x1f")
    assert (front, back) == ("Is Python compiled?", "No, interpreted")
    assert 'href="https://youtu.be/aaaaaaaaaaa?t=95"' in source
    assert ">1:35<" in source


def test_anki_ids_are_stable_per_source(tmp_path: Path) -> None:
    first = _read_apkg(to_anki("A", "PLxyz", CARDS, tmp_path / "a.apkg"), tmp_path / "a")
    renamed = _read_apkg(to_anki("B", "PLxyz", CARDS, tmp_path / "b.apkg"), tmp_path / "b")
    other = _read_apkg(to_anki("A", "PLother", CARDS, tmp_path / "c.apkg"), tmp_path / "c")

    def deck_id(decks: dict, name: str) -> int:
        return next(deck["id"] for deck in decks.values() if deck["name"] == name)

    assert deck_id(first[0], "A") == deck_id(renamed[0], "B") != deck_id(other[0], "A")
    assert [g for g, _ in first[1]] == [g for g, _ in renamed[1]]
    assert [g for g, _ in first[1]] != [g for g, _ in other[1]]


def test_anki_fields_escape_html(tmp_path: Path) -> None:
    card = Flashcard(front="What does <b> do?", back="Bold & strong", video_id="x", start=0)

    _, notes = _read_apkg(to_anki("T", "x", [card], tmp_path / "deck.apkg"), tmp_path)

    front, back, _ = notes[0][1].split("\x1f")
    assert (front, back) == ("What does &lt;b&gt; do?", "Bold &amp; strong")
