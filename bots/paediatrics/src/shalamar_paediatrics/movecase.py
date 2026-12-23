"""Put a finished check on the right child, when the wrong one was picked.

A family with more than one child picks which child a check is about at the start. Picking
the wrong one is easy, and until now nothing could undo it: the check sat on the wrong
child's record for good, and the only remedy was to delete it and ask the parent to answer
twenty questions again.

What this does instead is move it, and say so. The old child is kept in the Audit Log and
the case shows a line naming where it came from, who moved it and when. A clinical record is
never quietly rewritten: it is corrected in the open, which is how a paper chart is corrected
too.

Two rules it will not bend:

  * The new child must be in the SAME family. Moving a check to another household would put
    one family's clinical record in another family's notes, and no one would see it happen.
  * A check cannot be moved onto the child it is already on, which is a mis-click rather than
    a correction and would leave a misleading line in the Audit Log.
"""

from __future__ import annotations

import re


class Refused(Exception):
    """The move was not allowed. The message is written to be shown to staff."""


def _household_of(store, child_id: str) -> str | None:
    row = store.db.execute("SELECT household_id FROM child WHERE id=?", (child_id,)).fetchone()
    return row["household_id"] if row else None


def siblings(store, assessment_id: str) -> list[dict]:
    """The other children in this family, as the staff page offers them."""
    row = store.db.execute("SELECT child_id FROM assessment WHERE id=?", (assessment_id,)).fetchone()
    if row is None:
        return []
    home = _household_of(store, row["child_id"])
    if not home:
        return []
    return [
        {"id": kid.id, "name": kid.label, "dob": kid.dob or ""}
        for kid in store.children(home)
        if kid.id != row["child_id"]
    ]


def moves(store, assessment_id: str) -> list[dict]:
    """Every time this check has been moved, oldest first, from the Audit Log.

    Read from the Audit Log rather than kept on the assessment, so that the record of the
    move is the chained, tamper-evident one and there is no second copy to disagree with it.
    The children's names at the time are in the family's history (the log keeps IDs only);
    entries from before that hold the names themselves.
    """
    out = []
    rows = store.db.execute(
        "SELECT at, detail, actor FROM audit WHERE action='case_moved' AND detail LIKE ? ORDER BY id",
        (assessment_id + " %",),
    ).fetchall()
    kept = store.history_words([int(m) for r in rows for m in re.findall(r"\bhistory:(\d+)", r["detail"])])
    for r in rows:
        # "<assessment> <old child id> -> <new child id> | <old name> -> <new name>", the names
        # as "history:<id>" since 0006
        _, _, rest = r["detail"].partition(" ")
        names = re.sub(r"\bhistory:(\d+)", lambda m: kept.get(int(m[1]), ""), rest.partition(" | ")[2])
        was, _, now = names.partition(" -> ")
        out.append({"at": r["at"], "by": r["actor"], "was": was, "now": now})
    return out


def move(store, user: dict, assessment_id: str, child_id: str) -> dict:
    """Move the check, record it, and give back the list of moves for the case."""
    row = store.db.execute("SELECT child_id, state FROM assessment WHERE id=?", (assessment_id,)).fetchone()
    if row is None:
        raise Refused("That case no longer exists.")
    was = row["child_id"]
    if child_id == was:
        raise Refused("The case is already on that child.")

    home = _household_of(store, was)
    if _household_of(store, child_id) != home or home is None:
        raise Refused("A case can only be moved to another child in the same family.")

    by_id = {kid.id: kid for kid in store.children(home)}
    old_name = by_id[was].label if was in by_id else was
    new_name = by_id[child_id].label if child_id in by_id else child_id

    from shalamar_paediatrics import admin  # imported here: admin reads moves() for the case page

    store.move_assessment(assessment_id, child_id)
    where = admin._where(store, assessment_id)
    store.audit(
        "case_moved",
        channel=(where[1] or "") if where else "",
        sender_id=(where[2] or "") if where else "",
        child_id=child_id,
        detail=f"{assessment_id} {was} -> {child_id} | {{words}}",
        words=f"{old_name} -> {new_name}",
        actor=user.get("username", ""),
    )
    return {"moves": moves(store, assessment_id), "siblings": siblings(store, assessment_id)}
