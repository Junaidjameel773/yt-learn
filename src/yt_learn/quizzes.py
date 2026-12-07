"""Generate multiple-choice quizzes from video summaries with the configured LLM."""

from collections.abc import Sequence
from typing import Literal, Self

from pydantic import BaseModel, ValidationError, model_validator

from yt_learn import prompts
from yt_learn.llm import LLMError, cached, generate
from yt_learn.summaries import VideoSummary

Difficulty = Literal["easy", "medium", "hard"]


class Question(BaseModel):
    question: str
    options: list[str]
    answer: int  # 0-based index of the correct option
    explanation: str

    @model_validator(mode="after")
    def _check_answer(self) -> Self:
        if len(self.options) < 2:
            raise ValueError(f"needs at least 2 options, got {len(self.options)}")
        if not 0 <= self.answer < len(self.options):
            raise ValueError(f"answer {self.answer} is not an index into the options")
        return self


class Quiz(BaseModel):
    questions: list[Question]


@cached("quiz")
def generate_quiz(
    summaries: Sequence[VideoSummary], count: int = 5, difficulty: Difficulty = "medium"
) -> Quiz:
    """Generate `count` multiple-choice questions from one or more video summaries.

    Pass one summary for a single video, or each video's summary for a playlist. A reply
    that fails validation (bad JSON, answer not among the options, wrong question count)
    is retried once. Raises ValueError for no summaries or a count below 1, and LLMError
    when the second reply is invalid too.
    """
    if not summaries:
        raise ValueError("Cannot generate a quiz without summaries")
    if count < 1:
        raise ValueError(f"Question count must be at least 1, got {count}")

    blocks = []
    for number, summary in enumerate(summaries, start=1):
        points = "\n".join(f"- {p}" for p in summary.key_points)
        blocks.append(f"Video {number}\n{summary.overview}\nKey points:\n{points}")
    prompt = prompts.GENERATE_QUIZ.format(
        count=count, difficulty=difficulty, summaries="\n\n".join(blocks)
    )

    for _ in range(2):
        try:
            # The OpenAI backend validates against the schema itself, so generate() can raise.
            quiz = Quiz.model_validate_json(generate(prompt, schema=Quiz))
        except ValidationError as exc:
            error = str(exc)
            continue
        if len(quiz.questions) == count:
            return quiz
        error = f"expected {count} questions, got {len(quiz.questions)}"
    raise LLMError(f"LLM returned an invalid quiz twice: {error}")
