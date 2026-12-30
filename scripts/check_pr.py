#!/usr/bin/env python3
"""Check a pull request description before opening it: python3 scripts/check_pr.py body.md

GitHub cannot refuse a half-filled template, so this does. It follows
.github/PULL_REQUEST_TEMPLATE.md: every section answered, and proof of what changed.
"""

import re
import sys
from pathlib import Path

TEMPLATE = Path(__file__).parent.parent / ".github" / "PULL_REQUEST_TEMPLATE.md"
PICTURE = r"!\[[^\]]+\]\([^)]+\)|<img [^>]*src="


def sections(text):
	text = re.sub(r"<!--.*?-->", "", text.replace("\r\n", "\n"), flags=re.S)
	parts = re.split(r"^## (.+)$", text, flags=re.M)
	return {title.strip(): body.strip() for title, body in zip(parts[1::2], parts[2::2], strict=True)}


def problems(body, template=None):
	found, empty = sections(body), sections(template or TEMPLATE.read_text())
	for title, blank in empty.items():
		if found.get(title, "") in ("", blank):
			yield f'"{title}" is not filled in.'
	if not re.search(r"\b(Closes|Fixes|Part of) #\d+|Closes: none", found.get("Issue", "")):
		yield 'No issue named. Write "Closes #12", or "Closes: none filed" and where it came from.'
	proof = found.get("Before and after", "")
	if proof and not re.search(PICTURE, proof) and not re.search(r"No picture, because \S", proof):
		yield 'No pictures. Add them, or write "No picture, because ..." and show the test output.'
	if not re.search(r"^1\. \S", found.get("How to check it", ""), flags=re.M):
		yield '"How to check it" has no numbered steps.'


if __name__ == "__main__":
	if len(sys.argv) != 2:
		sys.exit(__doc__)
	errors = list(problems(Path(sys.argv[1]).read_text()))
	print("\n".join(errors) or "Ready to open.")
	sys.exit(bool(errors))
