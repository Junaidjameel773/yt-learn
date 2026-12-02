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
