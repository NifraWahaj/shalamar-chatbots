"""Notices keep IDs only (Nifra, 23 Dec 2026), as the Audit Log does: a notice to one family or about
one child keeps its words and who it was for in that family's history, deleted with the family.

Revision: 0007
Follows:  0006

    announcement   for a notice to one family or about one child, `text` and `audience_label`
                   hold "history:<id>" (a row of family_history) instead of the words. Notices
                   already sent are moved the same way, to the family of the number they were sent
                   to. A notice to every family keeps its words: they are about no one.

A downgrade puts the words back where the family still has them.
"""

from alembic import op

revision = "0007"
down_revision = "0006"
branch_labels = None
depends_on = None


def upgrade() -> None:
    db = op.get_bind()
    rows = db.exec_driver_sql(
        """SELECT a.id, a.text, a.audience_label, a.sent_at,
                  (SELECT hp.household_id FROM announcement_delivery d
                     JOIN household_phone hp ON hp.phone = d.phone
                    WHERE d.announcement_id = a.id LIMIT 1)
             FROM announcement a WHERE a.audience != 'all'"""
    ).fetchall()
    for aid, text, label, at, home in rows:
        if not home:
            # Its family is gone (or it reached no one): nothing of it is kept.
            db.exec_driver_sql("UPDATE announcement SET text='', audience_label='' WHERE id=?", (aid,))
            continue
        kept = []
        for words in (text, label):
            cur = db.exec_driver_sql(
                "INSERT INTO family_history (household_id, child_id, action, words, at) VALUES (?,?,?,?,?)",
                (home, "", "announcement_sent", words or "", at),
            )
            kept.append(f"history:{cur.lastrowid}")
        db.exec_driver_sql("UPDATE announcement SET text=?, audience_label=? WHERE id=?", (kept[0], kept[1], aid))


def downgrade() -> None:
    db = op.get_bind()
    for aid, text, label in db.exec_driver_sql(
        "SELECT id, text, audience_label FROM announcement WHERE text LIKE 'history:%'"
    ).fetchall():

        def words(ref: str) -> str:
            row = (
                db.exec_driver_sql(
                    "SELECT words FROM family_history WHERE id=?", (int(ref.split(":", 1)[1]),)
                ).fetchone()
                if ref.startswith("history:")
                else None
            )
            return row[0] if row else ""

        db.exec_driver_sql(
            "UPDATE announcement SET text=?, audience_label=? WHERE id=?", (words(str(text)), words(str(label)), aid)
        )
