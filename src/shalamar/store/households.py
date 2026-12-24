"""Households: each family, its numbers and who each number is; removing a family, and correcting a
number, with every chatbot's records of them (each chatbot's store joins in: `on_forget`,
`on_renumber`)."""

from __future__ import annotations

from collections.abc import Callable

from shalamar.store.base import (
    Connection,
    _new_id,
    _now,
    identity,
    normalise_phone,
)


class Households(Connection):
    _forget_hooks: list[Callable[[list[str], list[str]], dict]]
    _renumber_hooks: list[Callable[[str, str], None]]

    def household_for(self, channel: str, sender_id: str) -> str:
        channel, sender_id = identity(channel, sender_id)
        if channel == "phone":
            linked = self.db.execute("SELECT household_id FROM household_phone WHERE phone=?", (sender_id,)).fetchone()
            if linked:
                return linked["household_id"]
        row = self.db.execute(
            "SELECT id FROM household WHERE channel=? AND sender_id=?",
            (channel, sender_id),
        ).fetchone()
        if row:
            return row["id"]
        hid = _new_id()
        self.db.execute(
            "INSERT INTO household (id, channel, sender_id, created_at) VALUES (?,?,?,?)",
            (hid, channel, sender_id, _now()),
        )
        self.db.commit()
        return hid

    def on_forget(self, hook: Callable[[list[str], list[str]], dict]) -> None:
        """A chatbot's store removing its own records of a family (`forget_phone`):
        `hook(households, numbers)` deletes them without committing, and says what went:
        `{"counts": {"children": 2, ...}, "counted": [(2, "child", "children"), ...],
        "subjects": [...], "codes": [(programme, subject), ...], "cases": [...]}`: its own counts,
        those counts as the Audit Log words them, and the subjects, codes and cases (the chatbot's own
        ids) whose rows the platform holds. `"programme"` too for a chatbot that gives no codes: a
        case's id is its chatbot's own, so two chatbots may use the same one."""
        self._forget_hooks.append(hook)

    def on_renumber(self, hook: Callable[[str, str], None]) -> None:
        """A chatbot's store moving its own records from a family's old number to the corrected one
        (`change_phone`), without committing."""
        self._renumber_hooks.append(hook)

    def forget_phone(self, phone: str) -> dict:
        """Remove one family and everything about them: every number's registration, every
        chatbot's records of them (its children, assessments, answers), messages. The audit log
        keeps its entries. All in one transaction: if any part fails, none of it is kept (review
        A7), and the error is raised. Callers back up first."""
        try:
            return self._forget_phone(phone)
        except BaseException:
            self.db.rollback()  # never a half-removed family, kept by the next commit
            raise

    def _forget_phone(self, phone: str) -> dict:
        from shalamar import programmes  # it reads the chatbots, which read the store

        db = self.db
        phone = normalise_phone(phone)
        linked = db.execute("SELECT household_id FROM household_phone WHERE phone=?", (phone,)).fetchone()
        homes = [r[0] for r in db.execute("SELECT id FROM household WHERE sender_id=?", (phone,))]
        if linked and linked[0] not in homes:
            homes.append(linked[0])
        q0 = ",".join("?" * len(homes)) or "''"
        phones = sorted(
            {phone}
            | {r[0] for r in db.execute(f"SELECT phone FROM household_phone WHERE household_id IN ({q0})", homes)}
        )
        ph = ",".join("?" * len(phones))
        q = ",".join("?" * len(homes)) or "''"
        msgs = db.execute(f"SELECT COUNT(*) FROM message WHERE sender_id IN ({ph})", phones).fetchone()[0]
        gone: dict = {}
        counted: list[tuple[int, str, str]] = []
        subjects: list[str] = []
        codes: list[tuple[str, str]] = []
        cases: list[str] = []
        # Each chatbot's own records first: they point at the household.
        for hook in self._forget_hooks:
            got = hook(homes, phones)
            gone.update(got.get("counts", {}))
            counted += [tuple(c) for c in got.get("counted", [])]
            subjects += got.get("subjects", [])
            codes += got.get("codes", [])
            refs = [str(c) for c in got.get("cases", [])]
            cases += refs
            # Who took a case is kept by its case number for most chatbots (assign._key).
            whose = {got["programme"]} if got.get("programme") else {p for p, _ in got.get("codes", [])}
            cases += [
                programmes.case_number(r["programme"], r["number"])
                for r in db.execute("SELECT programme, ref, number FROM case_number")
                if r["programme"] in whose and r["ref"] in refs
            ]
        k = ",".join("?" * len(subjects)) or "''"
        a = ",".join("?" * len(cases)) or "''"
        for programme, subject in codes:
            db.execute("DELETE FROM access_code WHERE programme=? AND subject=?", (programme, subject))
        for sql, args in [
            (f"DELETE FROM case_assignment WHERE case_ref IN ({a})", cases),
            (
                f"DELETE FROM reminder_message WHERE course_id IN (SELECT id FROM reminder_course WHERE sender_id IN ({ph}))",
                phones,
            ),
            (f"DELETE FROM reminder_course WHERE sender_id IN ({ph})", phones),
            (f"DELETE FROM doctor_finding WHERE household_id IN ({q})", homes),
            # The number is never given to another patient, so it stays, with nobody's name to it.
            (f"UPDATE study_code SET subject=NULL, household_id=NULL WHERE household_id IN ({q})", homes),
            (f"DELETE FROM alert WHERE sender_id IN ({ph}) OR subject IN ({k})", phones + subjects),
            (f"DELETE FROM unavailable_notice WHERE sender_id IN ({ph})", phones),
            (f"DELETE FROM access_code WHERE phone IN ({ph})", phones),
            (f"DELETE FROM code_once_accepted WHERE phone IN ({ph})", phones),
            (f"DELETE FROM person WHERE phone IN ({ph})", phones),
            # Which hospital announcements reached them (0009_announcements).
            (f"DELETE FROM announcement_delivery WHERE phone IN ({ph})", phones),
            (f"DELETE FROM family_language WHERE phone IN ({ph})", phones),
            (f"DELETE FROM hold WHERE household_id IN ({q})", homes),
            # What the family's Audit Log entries said in words (0006): the entries keep only IDs.
            (f"DELETE FROM family_history WHERE household_id IN ({q})", homes),
            # Which chatbot the number was talking to (src/shalamar/router.py).
            (f"DELETE FROM route WHERE phone IN ({ph})", phones),
            (f"DELETE FROM household WHERE id IN ({q})", homes),
            (f"DELETE FROM message WHERE sender_id IN ({ph})", phones),
            (f"DELETE FROM outbox WHERE sender_id IN ({ph})", phones),
            (f"DELETE FROM arrived WHERE sender_id IN ({ph})", phones),
            (f"DELETE FROM doctor_chat WHERE sender_id IN ({ph})", phones),
            (f"DELETE FROM enrolment WHERE phone IN ({ph})", phones),
            (f"DELETE FROM consent WHERE phone IN ({ph})", phones),
            (f"DELETE FROM signup WHERE phone IN ({ph})", phones),
            (f"DELETE FROM household_phone WHERE phone IN ({ph})", phones),
            # The wrong-code counts for these numbers.
            (f"DELETE FROM family_signin WHERE phone IN ({ph})", phones),
        ]:
            db.execute(sql, args)
        db.commit()
        return {**gone, "counted": counted, "messages": msgs, "numbers": len(phones), "phones": phones}

    def change_phone(self, old: str, new: str) -> bool:
        """Correct one wrong digit in a family's number, keeping everything else.

        One digit typed wrong at registration sends every code to a stranger and leaves the
        real family unreachable, and without this the only remedy would be to remove the family
        and register them again, losing the children and their history. The children were
        entered by staff against an MR number and belong to the family whatever number reaches
        them, so the number moves and the records stay: the platform's, and every chatbot's own
        (`on_renumber`), in one transaction.

        Everything keyed on the number moves with it. The audit log deliberately does not: it
        is an append-only chain of hashes, and rewriting an entry would break every hash after
        it, so the old number stays in the history and a `family_number_changed` entry says
        where it went. Sign-ins are not moved but deleted: they may belong to whoever actually
        had the wrong number.

        False if the new number is already registered - the caller checks first, this is the
        guard that makes it true.
        """
        db, old, new = self.db, normalise_phone(old), normalise_phone(new)
        if old == new or db.execute("SELECT 1 FROM enrolment WHERE phone=?", (new,)).fetchone():
            return False
        if not db.execute("SELECT 1 FROM enrolment WHERE phone=?", (old,)).fetchone():
            return False
        db.execute("DELETE FROM family_signin WHERE phone=?", (old,))
        for hook in self._renumber_hooks:
            hook(old, new)
        # A code kept for the old number stays unusable (its hash names the old number), as before.
        for table in (
            "announcement_delivery",
            "enrolment",
            "family_language",
            "household_phone",
            "consent",
            "access_code",
            "code_once_accepted",
            "person",
        ):
            db.execute(f"UPDATE {table} SET phone=? WHERE phone=?", (new, old))
        for table in (
            "alert",
            "doctor_chat",
            "household",
            "message",
            "outbox",
            "reminder_course",
            "unavailable_notice",
        ):
            db.execute(f"UPDATE {table} SET sender_id=? WHERE sender_id=?", (new, old))
        db.commit()
        return True

    def link_phone(self, phone: str, household_id: str, relation: str = "") -> None:
        self.db.execute(
            """INSERT INTO household_phone (phone, household_id, relation, created_at) VALUES (?,?,?,?)
               ON CONFLICT(phone) DO UPDATE SET household_id=excluded.household_id,
                 relation=excluded.relation""",
            (normalise_phone(phone), household_id, relation, _now()),
        )
        self.db.commit()

    def family_phones(self, household_id: str) -> list[dict]:
        return [
            dict(r)
            for r in self.db.execute(
                "SELECT phone, relation FROM household_phone WHERE household_id=? ORDER BY created_at, phone",
                (household_id,),
            )
        ]

    def household_contact(self, household_id: str) -> tuple[str, str] | None:
        """The channel and number a household was first made for."""
        r = self.db.execute("SELECT channel, sender_id FROM household WHERE id=?", (household_id,)).fetchone()
        return (r["channel"], r["sender_id"]) if r else None

    def relation_of(self, phone: str) -> str:
        r = self.db.execute("SELECT relation FROM household_phone WHERE phone=?", (normalise_phone(phone),)).fetchone()
        return r["relation"] if r else ""
