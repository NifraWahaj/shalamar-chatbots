"""The paediatric chatbot as the platform sees it: a `router.Bot` like any plugged-in chatbot, with its
optional hooks (src/shalamar/router.py, src/shalamar/signup.py). Its answers are the conversation's
(bots/paediatrics/src/shalamar_paediatrics/conversation.py), made into plug items in its own layout (bots/paediatrics/src/shalamar_paediatrics/items.py).

On the staff pages' server it gives its cases (src/shalamar/cases.py) and its own routes
(bots/paediatrics/src/shalamar_paediatrics/api.py).
"""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import TYPE_CHECKING, Any

from shalamar import staff_actions
from shalamar.items import Item
from shalamar.plug import Answer, Refused
from shalamar.replies import Reply
from shalamar_paediatrics import admin, checkins, description, registration, study_export
from shalamar_paediatrics import audit as paediatric_audit
from shalamar_paediatrics import items as paediatric_items
from shalamar_paediatrics import models as paediatric_models
from shalamar_paediatrics.answers import parse_answer
from shalamar_paediatrics.conversation import Conversation
from shalamar_paediatrics.description import PROGRAMME

if TYPE_CHECKING:
    from shalamar.store import PlatformStore

# A family that stops answering part-way through a check (the same rule as "Needs attention"):
# no message for this long, within the last day.
# Why a check-in or reminder was not sent: the family asked to stop taking part.
WITHDRAWN = "withdrawn from the study"
QUIET_AFTER = timedelta(minutes=30)
QUIET_WITHIN = timedelta(hours=24)


class PaediatricBot:
    """The Paediatrics conversation on one channel (WhatsApp)."""

    def __init__(self, conv: Conversation, channel: str) -> None:
        self.conv, self.channel = conv, channel

    # ---- router.Bot --------------------------------------------------------------------------
    def handle(self, patient: str, text: str | None = None, *, message_id: str | None = None) -> Answer:
        return _answer(self.conv.receive, self.channel, patient, text or "")

    def unreadable(self, patient: str, what: str) -> Answer:
        """A message it cannot open (a voice note): `what` it was, "sent a voice note"."""
        return _answer(self.conv.receive, self.channel, patient, None, what)

    def open(self, patient: str) -> Answer:
        """Picked from the menu: the question that was waiting, or a new check."""
        return _answer(self.conv.carry_on, self.channel, patient)

    def finished(self, patient: str) -> bool:
        state = self.conv.store.get_conversation(self.channel, patient)
        return state is not None and state["stage"] == "done"

    def tap_state(self, patient: str) -> str:
        return self.conv.tap_state(self.channel, patient)

    def stale_tap(self, patient: str) -> Answer:
        return _answer(self.conv.stale_tap, self.channel, patient)

    def awaits_reply(self, patient: str) -> bool:
        """A check-in it sent, or staff have stopped it for the family or paused
        it for everyone (it answers those itself)."""
        return self.conv.awaits_reply(self.channel, patient)

    def follows_outcome(self, patient: str, text: str) -> bool:
        """ "Thanks" after a result, or "I can't get there" after an emergency."""
        return self.conv.follows_outcome(self.channel, patient, text)

    def case_of(self, patient: str) -> str | None:
        """The check the family is on, for an alert about them and the messages staff send them."""
        return self.conv.case_now(self.channel, patient)

    def due(self, now: datetime, outbox) -> list[str]:
        """Its scheduled round (src/shalamar/router.py, `Outbox`): check-ins that
        have fallen due, and an alert for each family gone quiet part-way through a check.
        What was done, for the log."""

        def deliver(to: str, replies: list[Reply]) -> bool:
            # The family's own lock, so a message from them waits; False if any message did not go,
            # so it is not recorded as sent (every message is still tried).
            with outbox.lock(to):
                return outbox.send(to, self.reply_items(replies))

        done = checkins.run_due(
            self.conv.store, self.conv, self.channel, deliver, now=now, template=outbox.template, lock=outbox.lock
        )
        return done + alert_quiet(self.conv, now)

    @staticmethod
    def reply_items(replies: list[Reply]) -> list[Item]:
        """Its `Reply` objects (its own and sign-up's, when sign-up is about it) in its layout."""
        return paediatric_items.items(replies)

    # ---- its cases on the staff pages (src/shalamar/cases.py) ---------------------------------
    case_model = paediatric_models.CaseDetail  # its case page's shape, in the staff API's contract

    def cases(self) -> list[dict]:
        """Every check, newest first, for the case list (src/shalamar/cases.py): its own records only.
        Every check is numbered in the order they started, older ones beyond the list's length too."""
        from shalamar import cases

        store = self.conv.store
        order = [r[0] for r in store.db.execute("SELECT id FROM assessment ORDER BY started_at, id")]
        cases.numbers(store, PROGRAMME, order)
        return admin.case_list(store, engine=self.conv.engine)

    def withdrawn(self, numbers: list[str]) -> None:
        """Staff withdrew this family from the study (src/shalamar/staff_actions.py): their
        check-ins still waiting are cancelled (the platform cancels their medicine reminders)."""
        self.conv.store.withdraw_numbers(numbers, WITHDRAWN)

    def has_case(self, ref: str) -> bool:
        """Whether this check is still on record (it goes with a removed family)."""
        return self.conv.store.db.execute("SELECT 1 FROM assessment WHERE id=?", (ref,)).fetchone() is not None

    def case_page(self, ref: str) -> dict:
        """One check: its path, conversation, check-ins and the child's profile."""
        store = self.conv.store
        out = admin.path(self.conv.engine, store, ref) or {}
        child = store.db.execute(
            """SELECT c.label, c.emr_id, c.source FROM assessment a JOIN child c ON c.id = a.child_id WHERE a.id=?""",
            (ref,),
        ).fetchone()
        where = admin._where(store, ref)
        out["patient"] = {
            "name": child["label"] if child else "",
            "mr": child["emr_id"] if child else None,
            "who": staff_actions.who("phone", (where[2] or "") if where else ""),
        }
        out["on_record"] = bool(child) and child["source"] == "registered"
        return out

    def checkin_now(self, ref: str) -> None:
        """Bring the check's waiting check-in forward to now; the next round (`due`) sends it."""
        store = self.conv.store
        waiting = [c for c in store.checkins_for(ref) if c["status"] == "scheduled"]
        if not waiting:
            raise Refused("No check-in is waiting for this conversation.")
        store.update_checkin(waiting[-1]["id"], due_at=datetime.now(UTC).isoformat(timespec="seconds"))

    def medicine_started(self, ref: str, until: datetime) -> bool:
        """A check-in for this check that falls before its medicine reminders end waits for their end,
        so the family is not asked twice."""
        return self.conv.store.move_checkin(ref, until + timedelta(hours=1), "moved to the end of the medicine course",
                                            before=until)  # fmt: skip

    def yes_or_no(self, text: str) -> bool | None:
        """A yes or no typed to a medicine reminder, read as one typed to any of its questions."""
        value, understood = parse_answer({"type": "bool", "polarity": "yes"}, text)
        return bool(value) if understood and value is not None else None

    def study_case(self, ref: str) -> dict:
        """The parent's opening words and the check's result, beside the doctor's own (src/shalamar/study.py)."""
        row = self.conv.store.db.execute("SELECT colour, state FROM assessment WHERE id=?", (ref,)).fetchone()
        told = description.OUTCOME_OF.get(row["colour"]) if row and row["state"] == "complete" else None
        return {"opening": self.conv.store.parent_words(ref), "outcome": told}

    def study_rows(self) -> list[dict]:
        """Every check, for its de-identified case data."""
        return study_export.rows(self.conv.store)

    def case_reach(self, ref: str) -> tuple[str, str | None, str | None] | None:
        """Where the check's family is: their household, and the channel and number it was on."""
        return admin._where(self.conv.store, ref)

    def case_subject(self, ref: str) -> str:
        """The child the check is about."""
        row = self.conv.store.db.execute("SELECT child_id FROM assessment WHERE id=?", (ref,)).fetchone()
        return row["child_id"] if row else ""

    def doctor_ended(self, patient: str, by: str) -> str | None:
        """What the family is told when the doctor hands them back mid-check: their next message
        brings the questions back. None after a check (nothing to come back to)."""
        state = self.conv.store.get_conversation(self.channel, patient)
        if not state or state.get("stage") in (None, "done"):
            return None
        return str(self.conv.engine.rules["doctor_chat"]["ended"]).format(by=by)

    # ---- its entries in the Audit Log (src/shalamar/audit_log.py) -------------------------------
    audit_words = paediatric_audit.WORDS

    def audit_names(self, subjects: list[str], refs: list[str]) -> dict:
        """The children and checks its entries give by id, for the page to name."""
        return paediatric_audit.names(self.conv.store, subjects, refs)

    def audit_details(self, items: list[tuple[str, str, str]]) -> list[str]:
        """Its entries' details in plain words (each: action, its words, the child)."""
        return paediatric_audit.details(self.conv.engine.rules.get("display", {}).get("signs", {}), items)

    def notice_subjects(self) -> list[dict]:
        """Every child, for a hospital notice about one (src/shalamar/announcements.py)."""
        rows = self.conv.store.db.execute("SELECT * FROM child ORDER BY created_at").fetchall()
        return [
            {
                "id": k.id,
                "name": k.label,
                "mr": k.emr_id,
                "household": k.household_id,
                "registered": k.source == "registered",
            }
            for k in (self.conv.store._child(r) for r in rows)
        ]

    def staff_api(self, app: Any) -> None:
        """Its own routes on the staff pages' server (bots/paediatrics/src/shalamar_paediatrics/api.py)."""
        from shalamar_paediatrics import api as paediatric_api

        paediatric_api.install(app)

    # ---- its children in the shared Patient Registry (src/shalamar/registering.py) ---------------
    def subjects(self, phone: str) -> list[dict]:
        return registration.subjects(self.conv.store, phone)

    def find_subjects(self, words: str) -> list[str]:
        return registration.find_subjects(self.conv.store, words)

    def register_subject(self, phone: str, values: dict, by: dict, confirmed: bool) -> dict:
        return registration.register_subject(self.conv.store, by, phone, values, confirmed)

    def edit_subject(self, child_id: str, values: dict, by: dict, confirmed: bool) -> dict:
        return registration.edit_subject(self.conv.store, by, child_id, values, confirmed)

    # ---- sign-up's hooks (src/shalamar/signup.py) --------------------------------------------
    unreadable_urgent = Conversation.unreadable_urgent

    def answer_first(self, channel: str, number: str, text: str) -> list[Reply] | None:
        return self.conv.answer_first(channel, number, text)

    def emergency(self, channel: str, number: str, text: str) -> list[Reply] | None:
        """The emergency reply alone, staff alerted; the check under way stays as it was while the
        chatbot is paused or stopped, as when it answers such a family itself."""
        conv = self.conv
        held = bool(conv.paused_all() or conv.stopped(channel, number))
        before = conv.store.get_conversation(channel, number)
        replies = conv._emergency_typed(channel, number, text.strip(), close=not held)
        if replies:
            conv._log(channel, number, text, replies, pending=before.get("pending") if before else None)
        return replies

    def subject_label(self, child_id: str) -> str:
        return self.conv.subject_label(child_id)

    def code_accepted(self, channel: str, number: str, child_id: str) -> None:
        self.conv.code_accepted(channel, number, child_id)

    def after_language(self, channel: str, number: str, language: str) -> list[Reply]:
        return self.conv.after_language(channel, number, language)

    def begin(self, channel: str, number: str) -> list[Reply]:
        return self.conv.begin(channel, number)

    def codes_accepted(self, channel: str, number: str, child_ids: list[str], notes: list[Reply]) -> list[Reply]:
        return self.conv.codes_accepted(channel, number, child_ids, notes)

    def wrong_code(self, channel: str, number: str) -> list[Reply] | None:
        return self.conv.wrong_code(channel, number)

    def case_now(self, channel: str, number: str) -> str | None:
        return self.conv.case_now(channel, number)


def alert_quiet(conv: Conversation, now: datetime) -> list[str]:
    """Alert staff when a family goes quiet part-way through a check (no message for 30 minutes,
    within the last day): once per check, not while paused for everyone or stopped for them."""
    if conv.paused_all():
        return []
    rows = conv.store.db.execute(
        """SELECT channel, sender_id, child_id, assessment_id FROM conversation
            WHERE stage IN ('opening', 'asking') AND assessment_id IS NOT NULL
              AND updated_at BETWEEN ? AND ?""",
        ((now - QUIET_WITHIN).isoformat(timespec="seconds"), (now - QUIET_AFTER).isoformat(timespec="seconds")),
    ).fetchall()
    done = []
    for r in rows:
        if conv.stopped(r["channel"], r["sender_id"]):
            continue
        new = conv.store.add_alert(
            "quiet",
            "A family went quiet part-way through a check",
            level="warn",
            detail=conv._who(r["sender_id"], r["child_id"]),
            case_ref=r["assessment_id"],
            subject=r["child_id"],
            sender_id=r["sender_id"],
            key=f"quiet:{r['assessment_id']}",
            programme=PROGRAMME,
        )
        if new:
            done.append(f"{r['assessment_id']} quiet")
    return done


# ---- how the platform loads it (CHATBOTS, src/shalamar/plug.py) ------------------------------------
DESCRIPTION = description.DESCRIPTION


def make(data_dir: Path, platform: PlatformStore) -> PaediatricBot:
    """The chatbot on the shared WhatsApp number, keeping its tables in the platform's database file
    on the platform's connection (store/)."""
    from shalamar import settings
    from shalamar_paediatrics.engine import Engine
    from shalamar_paediatrics.store import PaediatricStore

    conv = Conversation(Engine(), PaediatricStore(platform), settings.get().require_enrolment)
    return PaediatricBot(conv, "whatsapp")


def _answer(call: Any, *args: Any) -> Answer:
    """This chatbot's answer to the platform: its replies, in its `reply_items` layout. What it
    said is already in the platform's log (Conversation.keep), so nothing more is handed over."""
    return Answer(tuple(call(*args)), ())
