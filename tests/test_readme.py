"""The English README must embed several real, committed screenshots."""

from __future__ import annotations

import re
from pathlib import Path


def test_readme_embeds_multiple_existing_screenshots() -> None:
    root = Path(__file__).resolve().parents[1]
    readme = (root / "README.md").read_text(encoding="utf-8")
    references = set(re.findall(r"docs/screenshots/([A-Za-z0-9_-]+\.png)", readme))
    assert len(references) >= 8, "README needs several different screenshots"
    for name in references:
        path = root / "docs" / "screenshots" / name
        assert path.is_file(), f"missing README screenshot: {path}"
        assert path.stat().st_size > 10_000, f"suspiciously small screenshot: {path}"


def test_screenshot_generator_is_documented() -> None:
    root = Path(__file__).resolve().parents[1]
    readme = (root / "README.md").read_text(encoding="utf-8")
    assert "tools/capture_screenshots.py" in readme
    assert (root / "tools" / "capture_screenshots.py").is_file()
