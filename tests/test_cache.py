from pathlib import Path

import pytest

from conftest import FakeLLM
from yt_learn import summaries
from yt_learn.config import get_settings
from yt_learn.flashcards import Flashcard, _Card, _Reply, generate_flashcards
from yt_learn.llm import LLMError
from yt_learn.quizzes import Question, Quiz, generate_quiz
from yt_learn.summaries import Section, VideoSummary, summarize_video
from yt_learn.transcripts import Segment

SUMMARY = VideoSummary(
    overview="overview", key_points=["point"], sections=[Section(title="intro", start=0)]
)
QUIZ = Quiz(questions=[Question(question="Q?", options=["a", "b"], answer=0, explanation="e")])


@pytest.fixture
def transcript(monkeypatch: pytest.MonkeyPatch) -> list:
    """Serve a fixed transcript and record every fetch."""
    calls = []

    def fake_fetch(video_id, languages=None):
        calls.append(video_id)
        return [Segment("hello", 0, 1)]

    monkeypatch.setattr(summaries, "fetch_transcript", fake_fetch)
    return calls


def test_same_request_calls_llm_once(fake_llm: FakeLLM, transcript: list, data_dir: Path) -> None:
    fake_llm.replies = [SUMMARY]

    assert summarize_video("vid1") == SUMMARY
    assert summarize_video("vid1") == SUMMARY
    assert len(fake_llm.prompts) == 1
    assert transcript == ["vid1"]
    assert len(list((data_dir / "llm" / "summary").glob("*.json"))) == 1


def test_different_video_is_a_new_entry(fake_llm: FakeLLM, transcript: list) -> None:
    fake_llm.replies = [SUMMARY, SUMMARY]

    summarize_video("vid1")
    summarize_video("vid2")
    assert len(fake_llm.prompts) == 2


@pytest.mark.parametrize(
    ("variable", "value"),
    [("LLM_PROVIDER", "openai"), ("LLM_MODEL", "other-model"), ("TRANSCRIPT_LANGUAGES", '["de"]')],
)
def test_changed_setting_is_a_new_entry(
    fake_llm: FakeLLM, transcript: list, monkeypatch: pytest.MonkeyPatch, variable, value
) -> None:
    fake_llm.replies = [SUMMARY, SUMMARY]
    summarize_video("vid1")

    monkeypatch.setenv(variable, value)
    get_settings.cache_clear()
    summarize_video("vid1")
    assert len(fake_llm.prompts) == 2


def test_changed_parameters_are_a_new_entry(fake_llm: FakeLLM) -> None:
    fake_llm.replies = [QUIZ, QUIZ]

    assert generate_quiz([SUMMARY], count=1) == QUIZ
    assert generate_quiz([SUMMARY], count=1) == QUIZ
    generate_quiz([SUMMARY], count=1, difficulty="hard")
    assert len(fake_llm.prompts) == 2


def test_list_results_round_trip(fake_llm: FakeLLM) -> None:
    fake_llm.replies = [_Reply(cards=[_Card(front="F", back="B", video=1, start=3)])]
    expected = [Flashcard(front="F", back="B", video_id="vid1", start=3)]

    assert generate_flashcards([("vid1", SUMMARY)], count=1) == expected
    assert generate_flashcards([("vid1", SUMMARY)], count=1) == expected
    assert len(fake_llm.prompts) == 1


def test_corrupt_entry_is_regenerated_and_overwritten(
    fake_llm: FakeLLM, data_dir: Path, caplog: pytest.LogCaptureFixture
) -> None:
    fake_llm.replies = [QUIZ, QUIZ]
    generate_quiz([SUMMARY], count=1)
    [entry] = (data_dir / "llm" / "quiz").glob("*.json")
    entry.write_text("{truncated", encoding="utf-8")

    assert generate_quiz([SUMMARY], count=1) == QUIZ
    assert "Ignoring corrupt LLM cache" in caplog.text
    assert Quiz.model_validate_json(entry.read_text(encoding="utf-8")) == QUIZ
    assert generate_quiz([SUMMARY], count=1) == QUIZ
    assert len(fake_llm.prompts) == 2


def test_errors_are_not_cached(fake_llm: FakeLLM) -> None:
    fake_llm.replies = ["not json", "still not json", QUIZ]

    with pytest.raises(LLMError):
        generate_quiz([SUMMARY], count=1)
    assert generate_quiz([SUMMARY], count=1) == QUIZ
    assert len(fake_llm.prompts) == 3
