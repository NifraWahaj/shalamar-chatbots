"""Report unaccepted language and recording gaps."""

from itertools import groupby

from shalamar import language_alert, readiness, settings


def main() -> int:
    missing = readiness.gaps(settings.get().chatbots)
    for owner, entries in groupby(missing, key=lambda gap: gap.owner):
        print(f"{owner}:")
        for gap in entries:
            print(f"  {gap.missing}: {language_alert.display_line(gap.english)}")
    return int(bool(missing))


if __name__ == "__main__":
    raise SystemExit(main())
