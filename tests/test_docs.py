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
