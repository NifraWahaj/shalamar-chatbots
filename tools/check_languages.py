"""Report unaccepted language and recording gaps."""

import re
from itertools import groupby

from shalamar import readiness, settings


def display_line(english: str) -> str:
    """Omit telephone numbers from the report."""
    english = re.sub(r"(?i)(\b(?:call|phone)\s+)\+?\d(?:[\d ()-]*\d)?", r"\1[telephone number omitted]", english)
    return re.sub(r"(?<!\w)(?:\+?\d[\d ()-]{7,}\d)(?!\w)", "[telephone number omitted]", english)


def main() -> int:
    missing = readiness.gaps(settings.get().chatbots)
    for owner, entries in groupby(missing, key=lambda gap: gap.owner):
        print(f"{owner}:")
        for gap in entries:
            print(f"  {gap.missing}: {display_line(gap.english)}")
    return int(bool(missing))


if __name__ == "__main__":
    raise SystemExit(main())
