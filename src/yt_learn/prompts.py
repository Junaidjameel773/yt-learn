"""Prompt templates for every LLM call. Fill them with `str.format`."""

SUMMARIZE_TRANSCRIPT = """\
Summarize this YouTube video transcript for a student.
Each line starts with its timestamp in seconds, like [125s].

Return:
- overview: a short paragraph (2-4 sentences) on what the video covers
- key_points: the most important ideas, one sentence each
- sections: the main topics in order, each with a short title and the start time in seconds
  taken from the transcript timestamps

Transcript:
{transcript}
"""

COMBINE_SUMMARIES = """\
These are summaries of consecutive parts of one YouTube video, in order, as JSON.
Combine them into a single summary of the whole video.

Return:
- overview: a short paragraph (2-4 sentences) on what the whole video covers
- key_points: the most important ideas across all parts, without duplicates
- sections: the main topics in order; merge neighbouring sections on the same topic and keep
  the start time in seconds of the earliest one

Part summaries:
{summaries}
"""

SUMMARIZE_PLAYLIST = """\
These are summaries of the {count} videos in a YouTube playlist, numbered in playlist order.
Write a course-level summary for a student working through the whole playlist.

Return:
- overview: a short paragraph (2-4 sentences) on what the playlist teaches as a whole
- themes: the main themes that run across the videos, one short phrase each
- one_liners: exactly {count} strings, one sentence per video on what it covers,
  in playlist order (video 1 first)
- learning_order: the video numbers (1 to {count}, each exactly once) in the order a
  beginner should study them

Videos:
{videos}
"""

GENERATE_QUIZ = """\
Write a multiple-choice quiz for a student from these YouTube video summaries.

Return questions: exactly {count} questions at {difficulty} difficulty, each with:
- question: the question text
- options: 4 possible answers, exactly one of them correct
- answer: the 0-based index of the correct option in options
- explanation: one or two sentences on why that answer is correct

Ask about the ideas in the summaries, not about the videos themselves, and spread the
questions across all the material.

Summaries:
{summaries}
"""

GENERATE_FLASHCARDS = """\
Write study flashcards for a student from these YouTube video summaries.
Each video is numbered, and each section line starts with its start time in seconds.

Return cards: exactly {count} flashcards, each with:
- front: a short question or term
- back: the answer or definition, one or two sentences
- video: the number of the video the card comes from
- start: the start time in seconds of the section that covers it, from that video's sections

Cover the most important ideas across all the videos, with no two cards asking the same thing.

Videos:
{videos}
"""
