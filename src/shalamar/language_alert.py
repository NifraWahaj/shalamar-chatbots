"""Report language gaps once when the WhatsApp service starts."""

import logging
import re
from collections import Counter

from shalamar import readiness

log = logging.getLogger(__name__)

TITLE = "Some messages are not agreed in every language or have no voice note: they go in English or without sound"


def display_line(english: str) -> str:
    """Omit telephone numbers from reports."""
    english = re.sub(r"(?i)(\b(?:call|phone)\s+)\+?\d(?:[\d ()-]*\d)?", r"\1[telephone number omitted]", english)
    return re.sub(r"(?<!\w)(?:\+?\d[\d ()-]{7,}\d)(?!\w)", "[telephone number omitted]", english)


def report(store, chatbots: str | list[str]) -> None:
    """Raise one alert for administrators if messages are not agreed in a language or lack a voice note. Never stops the
    service: a failure here is logged and the service starts as before."""
    try:
        missing = readiness.gaps(chatbots)
    except Exception:
        log.exception("could not check languages and recordings; starting anyway")
        return
    if not missing:
        return
    counts = Counter(gap.owner for gap in missing)
    for gap in missing:
        log.warning("Language gap: %s %s: %s", gap.owner, gap.missing, display_line(gap.english))
    detail = ", ".join(f"{owner}: {count}" for owner, count in sorted(counts.items()))
    # The same gaps after a restart are not raised again; a change in them is.
    store.add_alert(
        "bot_left_out",
        TITLE,
        level="warn",
        detail=detail,
        key=f"language_gaps:{detail}",
        for_role="admin",
        programme="",
    )
