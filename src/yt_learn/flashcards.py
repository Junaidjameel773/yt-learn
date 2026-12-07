"""Generate question/answer flashcards from video summaries with the configured LLM."""

from collections.abc import Sequence

from pydantic import BaseModel, Field, ValidationError

from yt_learn import prompts
from yt_learn.llm import LLMError, cached, generate
from yt_learn.summaries import VideoSummary


class Flashcard(BaseModel):
    front: str
    back: str
    video_id: str
    start: float  # timestamp in seconds from the start of the video


class _Card(BaseModel):
    """What the LLM returns; the video is referred to by its 1-based number in the prompt."""

    front: str
    back: str
    video: int
    start: float = Field(ge=0)


class _Reply(BaseModel):
    cards: list[_Card]


@cached("flashcards")
def generate_flashcards(
    videos: Sequence[tuple[str, VideoSummary]], count: int = 10
) -> list[Flashcard]:
    """Generate `count` flashcards from (video ID, summary) pairs.

    Pass one pair for a single video, or one per video for a playlist. Each card carries
    its source video ID and the start time of the section it comes from. Cards with the
    same front (ignoring case, spacing, and trailing punctuation) are dropped as duplicates.
    A reply that fails validation (bad JSON, unknown video number, fewer than `count`
    unique cards) is retried once. Raises ValueError for no videos or a count below 1, and
    LLMError when the second reply is invalid too.
    """
    if not videos:
        raise ValueError("Cannot generate flashcards without videos")
    if count < 1:
        raise ValueError(f"Card count must be at least 1, got {count}")

    blocks = []
    for number, (_, summary) in enumerate(videos, start=1):
        points = "\n".join(f"- {p}" for p in summary.key_points)
        sections = "\n".join(f"[{s.start:.0f}s] {s.title}" for s in summary.sections)
        blocks.append(
            f"Video {number}\n{summary.overview}\nKey points:\n{points}\nSections:\n{sections}"
        )
    prompt = prompts.GENERATE_FLASHCARDS.format(count=count, videos="\n\n".join(blocks))

    for _ in range(2):
        try:
            reply = _Reply.model_validate_json(generate(prompt, schema=_Reply))
        except ValidationError as exc:
            error = str(exc)
            continue
        bad = [c.video for c in reply.cards if not 1 <= c.video <= len(videos)]
        if bad:
            error = f"unknown video numbers {bad}, expected 1-{len(videos)}"
            continue
        cards = _dedupe(reply.cards)
        if len(cards) >= count:
            return [
                Flashcard(
                    front=c.front, back=c.back, video_id=videos[c.video - 1][0], start=c.start
                )
                for c in cards[:count]
            ]
        error = f"expected {count} unique cards, got {len(cards)}"
    raise LLMError(f"LLM returned invalid flashcards twice: {error}")


def _dedupe(cards: list[_Card]) -> list[_Card]:
    seen = set()
    unique = []
    for card in cards:
        key = " ".join(card.front.casefold().split()).rstrip("?.!")
        if key not in seen:
            seen.add(key)
            unique.append(card)
    return unique
