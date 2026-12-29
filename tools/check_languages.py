"""Report unaccepted language and recording gaps."""

import re
from itertools import groupby

from shalamar import languages, readiness, settings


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
    for p in readiness.in_progress(languages.homes()):
        print(
            f"{languages.name(p.language)} is shown in draft: {p.written} of {p.lines} lines written, {p.agreed} agreed, "
            f"{p.recorded} of {p.to_record} read aloud recorded"
        )
    return int(bool(missing))


if __name__ == "__main__":
    raise SystemExit(main())
