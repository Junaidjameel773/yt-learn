import pytest

from conftest import FakeLLM
from yt_learn.llm import LLMError
from yt_learn.quizzes import Question, Quiz, generate_quiz
from yt_learn.summaries import Section, VideoSummary


def make_summary(name: str) -> VideoSummary:
    return VideoSummary(
        overview=f"{name} overview",
        key_points=[f"{name} point"],
        sections=[Section(title=name, start=0.0)],
    )


def make_quiz(count: int) -> Quiz:
    return Quiz(
        questions=[
            Question(
                question=f"Q{n}?",
                options=["a", "b", "c", "d"],
                answer=n % 4,
                explanation=f"because {n}",
            )
            for n in range(count)
        ]
    )


def test_quiz_from_one_video(fake_llm: FakeLLM) -> None:
    fake_llm.replies = [make_quiz(3)]

    assert generate_quiz([make_summary("intro")], count=3, difficulty="hard") == make_quiz(3)
    assert fake_llm.schemas == [Quiz]
    prompt = fake_llm.prompts[0]
    assert "exactly 3 questions at hard difficulty" in prompt
    assert "Video 1\nintro overview\nKey points:\n- intro point" in prompt


def test_quiz_from_playlist_includes_every_video(fake_llm: FakeLLM) -> None:
    fake_llm.replies = [make_quiz(5)]

    generate_quiz([make_summary("intro"), make_summary("basics")])

    prompt = fake_llm.prompts[0]
    assert "exactly 5 questions at medium difficulty" in prompt
    assert prompt.index("intro overview") < prompt.index("Video 2\nbasics overview")


@pytest.mark.parametrize(
    "invalid",
    [
        "not json",
        '{"questions": [{"question": "Q?"}]}',  # missing fields
        make_quiz(2),  # wrong question count
        Quiz.model_construct(  # answer outside the options
            questions=[
                Question.model_construct(
                    question="Q?", options=["a", "b"], answer=2, explanation="e"
                )
            ]
        ),
        Quiz.model_construct(  # only one option
            questions=[
                Question.model_construct(question="Q?", options=["a"], answer=0, explanation="e")
            ]
        ),
    ],
)
def test_invalid_reply_is_retried_once(fake_llm: FakeLLM, invalid) -> None:
    fake_llm.replies = [invalid, make_quiz(1)]

    assert generate_quiz([make_summary("intro")], count=1) == make_quiz(1)
    assert len(fake_llm.prompts) == 2
    assert fake_llm.prompts[0] == fake_llm.prompts[1]


def test_two_invalid_replies_raise(fake_llm: FakeLLM) -> None:
    fake_llm.replies = [make_quiz(2), make_quiz(2)]

    with pytest.raises(LLMError, match="invalid quiz twice: expected 3 questions, got 2"):
        generate_quiz([make_summary("intro")], count=3)
    assert len(fake_llm.prompts) == 2


def test_no_summaries_raises(fake_llm: FakeLLM) -> None:
    with pytest.raises(ValueError, match="without summaries"):
        generate_quiz([])
    assert fake_llm.prompts == []


def test_count_below_one_raises(fake_llm: FakeLLM) -> None:
    with pytest.raises(ValueError, match="at least 1"):
        generate_quiz([make_summary("intro")], count=0)
    assert fake_llm.prompts == []
