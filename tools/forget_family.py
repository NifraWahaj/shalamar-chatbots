"""
Remove one family completely: registration, every chatbot's records of them, conversations and
messages. For resetting a test phone, or honouring a family's request to be forgotten.

    python3 tools/forget_family.py 0333            # shows what would go
    python3 tools/forget_family.py 0333 --yes      # does it

The number can be given in full or by its last digits, as long as only one
registered or known number matches. The database is backed up to
data/backups/ first. The audit log keeps its entries (who did what, when)
and gains one recording the removal.

The same removal as the staff pages': each chatbot listed in CHATBOTS that keeps records of its own is
told to remove them, and one that could not is named here and in the audit log.
"""

from __future__ import annotations

import sys
from pathlib import Path

from shalamar import envfile  # noqa: F401 - reads .env on any OS, before anything below

# isort: split
from shalamar import numbers, plug, settings
from shalamar.store import PlatformStore


def main(argv: list[str]) -> int:
    if not argv:
        print(__doc__)
        return 1
    tail = "".join(ch for ch in argv[0] if ch.isdigit())
    if not tail:
        print("  Give the number, or its last digits.")
        return 1
    store = PlatformStore()
    loaded, left_out = plug.load(plug.listed(settings.get().chatbots), Path(store.path).parent, platform=store)
    if left_out:
        # Its records could not be removed, and would be left behind with nothing pointing at them.
        names = ", ".join(one.description.name if one.description else one.module for one in left_out)
        print(f"  Nothing removed: {names} could not be loaded. Fix that first, then run this again.")
        return 1
    db = store.db
    phones = {r[0] for r in db.execute("SELECT phone FROM enrolment WHERE phone LIKE ?", ("%" + tail,))}
    phones |= {r[0] for r in db.execute("SELECT sender_id FROM household WHERE sender_id LIKE ?", ("%" + tail,))}
    if len(phones) != 1:
        print(f"  {len(phones)} numbers match '{argv[0]}': {sorted(phones) or 'none'}. Give more digits.")
        return 1
    phone = phones.pop()
    messages = db.execute("SELECT COUNT(*) FROM message WHERE sender_id=?", (phone,)).fetchone()[0]
    registered = "registered" if store.enrolment(phone) else "not registered"
    print(f"  Number ending {phone[-4:]}: {registered}, {numbers.count(messages, 'message')}.")
    if "--yes" not in argv:
        print("  Nothing removed. Add --yes to remove the family and every chatbot's records of them.")
        return 0

    gone = numbers.forget_number(store, {"username": "forget_family.py"}, phone, plug.Calls(loaded).forget)
    print("  Backed up to data/backups/")
    print(
        "  Removed: "
        + ", ".join([numbers.count(gone["numbers"], "number"), *(numbers.count(*c) for c in gone["counted"])])
    )
    if gone["left"]:
        print(f"  NOT removed by: {', '.join(gone['left'])}. Its own records of the family may still be there.")
        return 1
    print("  Register the family again on the Registration page to give a new code.")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
