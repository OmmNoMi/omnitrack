#!/usr/bin/env python3
"""Print one version's part of CHANGELOG.md: python3 scripts/release_notes.py v1.2.1"""

import re
import sys
from pathlib import Path

CHANGELOG = Path(__file__).parent.parent / "CHANGELOG.md"


def notes(text, tag):
	found = re.search(
		rf"^## \[{re.escape(tag.removeprefix('v'))}\].*?\n(.*?)(?=^## |\Z)", text, flags=re.M | re.S
	)
	return found.group(1).strip() if found else ""


if __name__ == "__main__":
	if len(sys.argv) != 2:
		sys.exit(__doc__)
	section = notes(CHANGELOG.read_text(), sys.argv[1])
	if not section:
		sys.exit(f"CHANGELOG.md has nothing under {sys.argv[1]}.")
	print(section)
