"""Notices keep IDs only (Nifra, 23 Dec 2026), as the Audit Log does: a notice to one family or
about one child keeps what it said and who it was for in that family's history, deleted with the
family; a notice to every family keeps its words, which are about no one.

    uv run pytest tests/features/test_notices_ids_only.py
"""

from helpers import notice_subjects
from test_audit_ids_only import A, played  # noqa: F401 - the same day's work on two families

from shalamar import numbers


def test_a_notice_to_one_family_keeps_its_words_with_the_family(check, played):  # noqa: F811
    """Notices keep IDs only too: one to a single family, or about one child, keeps what it said and
    who it was for in that family's history; the notices page shows them until the family goes."""
    from shalamar import announcements

    every_family = announcements.Sender(frozenset({"paediatrics"}))
    store, _engine, staff, _aid, z, _b = played
    out = announcements.send(
        store,
        every_family,
        staff,
        "notice",
        "Zainab Testname's results are ready.",
        "child",
        child_id=z.id,
        subjects=notice_subjects(store),
    )
    row = dict(store.db.execute("SELECT text, audience_label FROM announcement WHERE id=?", (out["id"],)).fetchone())
    check(
        "stored as references only",
        (row["text"].startswith("history:"), row["audience_label"].startswith("history:")),
        (True, True),
    )
    shown = next(h for h in announcements.history(store, every_family) if h["id"] == out["id"])
    check("the page shows what was sent and to whom", (shown["text"], shown["audience_label"].startswith("About Zainab Testname")),
          ("Zainab Testname's results are ready.", True))  # fmt: skip
    every = announcements.send(store, every_family, staff, "notice", "The clinic is closed on Friday.", "all")
    check("a notice to every family keeps its words", dict(store.db.execute("SELECT text FROM announcement WHERE id=?", (every["id"],)).fetchone())["text"],
          "The clinic is closed on Friday.")  # fmt: skip
    numbers.remove_family(store, staff, A)
    gone = next(h for h in announcements.history(store, every_family) if h["id"] == out["id"])
    check("once the family is removed, its words are gone", (gone["text"], gone["audience_label"]),
          (announcements.REMOVED_WORDS, announcements.REMOVED_FAMILY))  # fmt: skip
