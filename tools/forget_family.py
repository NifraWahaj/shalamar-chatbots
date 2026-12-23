"""
Remove one family completely: registration, children, conversations,
answers and messages. For resetting a test phone, or honouring a family's
request to be forgotten.

    python3 tools/forget_family.py 0333            # shows what would go
    python3 tools/forget_family.py 0333 --yes      # does it

The number can be given in full or by its last digits, as long as only one
registered or known number matches. The database is backed up to
data/backups/ first. The audit log keeps its entries (who did what, when)
and gains one recording the removal.
"""

from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
from shalamar import envfile  # noqa: F401 - reads .env on any OS, before anything below

# isort: split
from shalamar import clock
from shalamar.store import DB_PATH
from shalamar_paediatrics.store import SQLiteStore


def main(argv: list[str]) -> int:
    if not argv:
        print(__doc__)
        return 1
    tail = "".join(ch for ch in argv[0] if ch.isdigit())
    store = SQLiteStore()
    db = store.db
    phones = {r[0] for r in db.execute("SELECT phone FROM enrolment WHERE phone LIKE ?", ("%" + tail,))}
    phones |= {r[0] for r in db.execute("SELECT sender_id FROM household WHERE sender_id LIKE ?", ("%" + tail,))}
    if len(phones) != 1:
        print(f"  {len(phones)} numbers match '{argv[0]}': {sorted(phones) or 'none'}. Give more digits.")
        return 1
    phone = phones.pop()
    homes = [r[0] for r in db.execute("SELECT id FROM household WHERE sender_id=?", (phone,))]
    q = ",".join("?" * len(homes)) or "''"
    kids = [r[0] for r in db.execute(f"SELECT id FROM child WHERE household_id IN ({q})", homes)]
    k = ",".join("?" * len(kids)) or "''"
    visits = [r[0] for r in db.execute(f"SELECT id FROM assessment WHERE child_id IN ({k})", kids)]
    msgs = db.execute("SELECT COUNT(*) FROM message WHERE sender_id=?", (phone,)).fetchone()[0]
    print(
        f"  Number ending {phone[-4:]}: {len(kids)} children, {len(visits)} assessments, {msgs} messages,"
        f" registration {'yes' if db.execute('SELECT 1 FROM enrolment WHERE phone=?', (phone,)).fetchone() else 'no'}."
    )
    if "--yes" not in argv:
        print("  Nothing removed. Add --yes to remove it all.")
        return 0

    store.backup_to(DB_PATH.parent / "backups" / f"before-forget-{phone[-4:]}-{clock.file_stamp()}.db")
    print("  Backed up to data/backups/")
    family = store.family_of("phone", phone)
    store.forget_phone(phone)
    # IDs only in the Audit Log: the family by its id, not its number.
    store.audit("family_forgotten", family=family, detail=f"{len(kids)} children, {len(visits)} assessments")
    print("  Removed. Register the family again on the Registration page to give a new code.")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
