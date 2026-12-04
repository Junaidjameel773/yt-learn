import pytest

from conftest import FakeLLM
from yt_learn.flashcards import Flashcard, _Card, _Reply, generate_flashcards
from yt_learn.llm import LLMError
from yt_learn.summaries import Section, VideoSummary


def make_summary(name: str) -> VideoSummary:
    return VideoSummary(
        overview=f"{name} overview",
        key_points=[f"{name} point"],
        sections=[Section(title=f"{name} start", start=0.0), Section(title=name, start=95.4)],
    )


def card(front: str, video: int = 1, start: float = 95.0) -> _Card:
    return _Card(front=front, back=f"{front} answer", video=video, start=start)


def test_cards_from_one_video(fake_llm: FakeLLM) -> None:
    fake_llm.replies = [_Reply(cards=[card("What is X?"), card("Define Y", start=0.0)])]

    cards = generate_flashcards([("vid1", make_summary("intro"))], count=2)

    assert cards == [
        Flashcard(front="What is X?", back="What is X? answer", video_id="vid1", start=95.0),
        Flashcard(front="Define Y", back="Define Y answer", video_id="vid1", start=0.0),
    ]
    assert fake_llm.schemas == [_Reply]
    prompt = fake_llm.prompts[0]
    assert "exactly 2 flashcards" in prompt
    assert "Video 1\nintro overview\nKey points:\n- intro point\nSections:\n" in prompt
    assert "[0s] intro start\n[95s] intro" in prompt


def test_playlist_cards_map_video_numbers_to_ids(fake_llm: FakeLLM) -> None:
    fake_llm.replies = [_Reply(cards=[card("A?", video=2), card("B?", video=1)])]

    cards = generate_flashcards(
        [("vid1", make_summary("intro")), ("vid2", make_summary("basics"))], count=2
    )

    assert [c.video_id for c in cards] == ["vid2", "vid1"]
    prompt = fake_llm.prompts[0]
    assert prompt.index("intro overview") < prompt.index("Video 2\nbasics overview")


def test_duplicates_removed_and_extra_cards_trimmed(fake_llm: FakeLLM) -> None:
    fake_llm.replies = [
        _Reply(cards=[card("What is X?"), card("  what   is x "), card("Y?"), card("Z?")])
    ]

    cards = generate_flashcards([("vid1", make_summary("intro"))], count=2)

    assert [c.front for c in cards] == ["What is X?", "Y?"]


@pytest.mark.parametrize(
    "invalid",
    [
        "not json",
        '{"cards": [{"front": "Q?"}]}',  # missing fields
        _Reply(cards=[card("A?", video=3)]),  # unknown video number
        _Reply(cards=[card("A?", video=0)]),
        '{"cards": [{"front": "A?", "back": "b", "video": 1, "start": -1}]}',  # negative time
        _Reply(cards=[card("A?"), card("a")]),  # too few once duplicates are removed
    ],
)
def test_invalid_reply_is_retried_once(fake_llm: FakeLLM, invalid) -> None:
    fake_llm.replies = [invalid, _Reply(cards=[card("A?"), card("B?")])]

    cards = generate_flashcards([("vid1", make_summary("intro"))], count=2)

    assert [c.front for c in cards] == ["A?", "B?"]
    assert len(fake_llm.prompts) == 2
    assert fake_llm.prompts[0] == fake_llm.prompts[1]


def test_two_invalid_replies_raise(fake_llm: FakeLLM) -> None:
    fake_llm.replies = [_Reply(cards=[card("A?", video=2)])] * 2

    with pytest.raises(LLMError, match=r"invalid flashcards twice: unknown video numbers \[2\]"):
        generate_flashcards([("vid1", make_summary("intro"))], count=1)
    assert len(fake_llm.prompts) == 2


def test_no_videos_raises(fake_llm: FakeLLM) -> None:
    with pytest.raises(ValueError, match="without videos"):
        generate_flashcards([])
    assert fake_llm.prompts == []


def test_count_below_one_raises(fake_llm: FakeLLM) -> None:
    with pytest.raises(ValueError, match="at least 1"):
        generate_flashcards([("vid1", make_summary("intro"))], count=0)
    assert fake_llm.prompts == []
