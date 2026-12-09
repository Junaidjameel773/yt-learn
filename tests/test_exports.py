from pathlib import Path

from yt_learn.exports import to_markdown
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
