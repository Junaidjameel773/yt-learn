"""Export generated study material to files."""

from collections.abc import Sequence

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


def _link(video_id: str, seconds: float | None = None) -> str:
    url = f"https://youtu.be/{video_id}"
    return url if seconds is None else f"{url}?t={int(seconds)}"


def _timestamp(video_id: str, seconds: float) -> str:
    """A `[h:mm:ss]` or `[m:ss]` link that opens the video at that moment."""
    minutes, secs = divmod(int(seconds), 60)
    hours, minutes = divmod(minutes, 60)
    label = f"{hours}:{minutes:02}:{secs:02}" if hours else f"{minutes}:{secs:02}"
    return f"[{label}]({_link(video_id, seconds)})"
