"""The usage guide's images and links point at files that exist."""

import re
from pathlib import Path

ROOT = Path(__file__).parent.parent


def test_usage_guide_images_and_links_exist():
    guide = ROOT / "docs" / "usage.md"
    targets = re.findall(r"\]\(([^)#]+)[^)]*\)", guide.read_text(encoding="utf-8"))
    local = [t for t in targets if not t.startswith(("http://", "https://"))]
    assert local, "expected relative image and README links in the guide"
    missing = [t for t in local if not (guide.parent / t).exists()]
    assert not missing, f"broken links in docs/usage.md: {missing}"


def test_readme_links_usage_guide():
    assert "(docs/usage.md)" in (ROOT / "README.md").read_text(encoding="utf-8")


def test_contributing_guide_and_templates_state_the_pr_rules():
    assert "(CONTRIBUTING.md)" in (ROOT / "README.md").read_text(encoding="utf-8")
    guide = (ROOT / "CONTRIBUTING.md").read_text(encoding="utf-8")
    pr_template = (ROOT / ".github" / "pull_request_template.md").read_text(encoding="utf-8")
    assert pr_template.startswith("Closes #")
    # The guide and the PR checklist must list the same commands CI runs.
    ci = (ROOT / ".github" / "workflows" / "ci.yml").read_text(encoding="utf-8")
    for command in ["ruff check .", "ruff format --check .", "pytest"]:
        assert f"uv run {command}" in ci
        assert f"uv run {command}" in guide
        assert f"uv run {command}" in pr_template
    for name in ["bug_report.md", "feature_request.md"]:
        template = (ROOT / ".github" / "ISSUE_TEMPLATE" / name).read_text(encoding="utf-8")
        assert template.startswith("---\nname: "), f"{name} needs front matter"


def test_readme_is_release_ready():
    readme = (ROOT / "README.md").read_text(encoding="utf-8")
    for status in ["| Planned |", "| In progress |"]:
        assert status not in readme, f"a feature or endpoint is still marked {status}"
    images = re.findall(r'<img src="([^"]+)"', readme.split("## Overview")[0])
    assert images, "expected a screenshot above the Overview"
    assert all((ROOT / image).exists() for image in images)
    assert "docker compose up --build" in readme
