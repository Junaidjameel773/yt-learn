"""Export generated study material to files."""

import hashlib
import html
from collections.abc import Sequence
from pathlib import Path

import genanki

from yt_learn.flashcards import Flashcard
from yt_learn.playlists import PlaylistVideo
from yt_learn.quizzes import Quiz
from yt_learn.summaries import PlaylistSummary, VideoSummary


def to_markdown(
    title: str,
    videos: Sequence[tuple[PlaylistVideo, VideoSummary]],
    quiz: Quiz,
    flashcards: Sequence[Flashcard],
    course: PlaylistSummary | None = None,
) -> str:
    """Render summaries, flashcards, and a quiz as one Markdown document.

    `videos` are (video, summary) pairs in playlist order; pass one pair for a single video.
    Pass `course` for a playlist to add the course summary and learning order up front.
    Each video gets its own section with its summary, timestamped sections, and the
    flashcards taken from it; the quiz comes last. Empty quizzes and card lists are left out.
    """
    lines = [f"# {title}", ""]
    titles = {video.video_id: video.title for video, _ in videos}

    if course is not None:
        lines += ["## Course summary", "", course.overview, "", "### Themes", ""]
        lines += [f"- {theme}" for theme in course.themes]
        lines += ["", "### Suggested learning order", ""]
        lines += [
            f"{n}. [{titles.get(video_id, video_id)}]({_link(video_id)})"
            for n, video_id in enumerate(course.learning_order, start=1)
        ]
        lines.append("")

    for video, summary in videos:
        lines += [f"## {video.title}", "", f"[Watch on YouTube]({_link(video.video_id)})", ""]
        lines += [summary.overview, "", "### Key points", ""]
        lines += [f"- {point}" for point in summary.key_points]
        if summary.sections:
            lines += ["", "### Sections", ""]
            lines += [
                f"- {_timestamp(video.video_id, s.start)} {s.title}" for s in summary.sections
            ]
        cards = [c for c in flashcards if c.video_id == video.video_id]
        if cards:
            lines += ["", "### Flashcards", ""]
            for card in cards:
                lines += [
                    f"- **Q:** {card.front}\\",  # backslash = Markdown line break
                    f"  **A:** {card.back} ({_timestamp(card.video_id, card.start)})",
                ]
        lines.append("")

    if quiz.questions:
        lines += ["## Quiz", ""]
        for n, question in enumerate(quiz.questions, start=1):
            lines += [f"{n}. {question.question}", ""]
            lines += [f"   - {chr(65 + i)}. {option}" for i, option in enumerate(question.options)]
            answer = f"{chr(65 + question.answer)}. {question.options[question.answer]}"
            lines += ["", f"   **Answer:** {answer} - {question.explanation}", ""]

    return "\n".join(lines).rstrip() + "\n"


# One note type shared by every deck, so imports do not pile up duplicate note types.
_ANKI_MODEL = genanki.Model(
    1607392319,
    "yt-learn flashcard",
    fields=[{"name": "Front"}, {"name": "Back"}, {"name": "Source"}],
    templates=[
        {
            "name": "Card 1",
            "qfmt": "{{Front}}",
            "afmt": '{{FrontSide}}<hr id="answer">{{Back}}<br><br>{{Source}}',
        }
    ],
)


def to_anki(title: str, source_id: str, flashcards: Sequence[Flashcard], path: Path) -> Path:
    """Write flashcards to an Anki `.apkg` deck named `title` at `path` and return `path`.

    `source_id` is the video or playlist ID. The deck ID and each note's GUID are derived
    from it (and the card front), so importing a newer export of the same source updates
    the existing deck and cards instead of duplicating them.
    """
    deck = genanki.Deck(_stable_id(source_id), title)
    for card in flashcards:
        link = _link(card.video_id, card.start)
        deck.add_note(
            genanki.Note(
                model=_ANKI_MODEL,
                fields=[
                    html.escape(card.front),
                    html.escape(card.back),
                    f'<a href="{link}">{_label(card.start)}</a>',
                ],
                guid=genanki.guid_for(source_id, card.front),
            )
        )
    genanki.Package(deck).write_to_file(path)
    return path


def _stable_id(value: str) -> int:
    """A deterministic ID in the range genanki recommends (2**30 to 2**31)."""
    digest = int.from_bytes(hashlib.sha256(value.encode()).digest()[:4])
    return (1 << 30) + digest % (1 << 30)


def _link(video_id: str, seconds: float | None = None) -> str:
    url = f"https://youtu.be/{video_id}"
    return url if seconds is None else f"{url}?t={int(seconds)}"


def _timestamp(video_id: str, seconds: float) -> str:
    """A `[h:mm:ss]` or `[m:ss]` link that opens the video at that moment."""
    return f"[{_label(seconds)}]({_link(video_id, seconds)})"


def _label(seconds: float) -> str:
    minutes, secs = divmod(int(seconds), 60)
    hours, minutes = divmod(minutes, 60)
    return f"{hours}:{minutes:02}:{secs:02}" if hours else f"{minutes}:{secs:02}"
