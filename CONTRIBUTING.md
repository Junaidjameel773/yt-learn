# Contributing to yt-learn

Thanks for helping out. Bug reports, feature ideas, and pull requests are all welcome.

## Setup

Requires Python 3.11+ and [uv](https://docs.astral.sh/uv/).

```bash
git clone https://github.com/Junaidjameel773/yt-learn.git
cd yt-learn
uv sync
cp .env.example .env   # only needed to run against a real LLM
```

Tests never touch the network and use a fake LLM, so you do not need an API key to run them.

## Commands

```bash
uv run pytest                # run tests
uv run pytest --cov=yt_learn # run tests with coverage (CI fails below 80%)
uv run ruff check .          # lint
uv run ruff format .         # format
uv run ruff format --check . # verify formatting (as in CI)
uv run uvicorn yt_learn.api:app --reload  # run the API locally
uv run streamlit run ui/app.py            # run the UI locally
```

## Pull requests

- **One issue per PR.** Open or pick an issue first, then reference it in the PR description
  with `Closes #N` so it closes on merge.
- **Tests and lint must be green**: `ruff check`, `ruff format --check`, and `pytest` all pass
  locally and in CI before a PR is merged.
- Add or update tests for every behavior change.
- If the change is user-visible, update the README (Features table status, API table,
  configuration) in the same PR.
- Keep code simple: prefer the standard library and existing dependencies, and add a new
  dependency only when the change needs it.
- Never commit secrets: keep API keys in `.env`, which is git-ignored.

PRs are squash-merged, so the PR title becomes the commit message on `main`.
