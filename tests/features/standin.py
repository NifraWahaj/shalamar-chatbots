"""Stand-in chatbots for the platform's own tests: as small as a chatbot can be and still take part
in everything the platform does (src/shalamar/plug.py, router.Bot, cases.py). Test-only: never
shipped, never listed in CHATBOTS outside the tests.

Each keeps its families in memory: what it was told, whether its check has finished, one case per
family. It answers with plug items, says when it has an outcome ("done" finishes a check), raises
an alert on "chest pain", and can be made to fail or to be slow.
"""

from __future__ import annotations

import threading
from dataclasses import replace

from shalamar.items import Item
from shalamar.plug import Description, Outcome, Part, Refused


def describe(programme: str, prefix: str, name: str) -> Description:
    return Description(
        programme=programme,
        name=name,
        menu_line=f"{name} help",
        button=name,
        pick_words=frozenset({programme}),
        register_line=f"Please register for {name} first.",
        case_prefix=prefix,
        consent=f"The {name} study. Do you agree?",
        consent_agree="I agree",
        consent_decline="I don't agree",
        consent_thanks=f"Thank you. This is {name}.",
        consent_declined="No problem.",
        time_limit=2,
        outcomes=(Outcome("emergency", "Go to emergency", "red"), Outcome("home", "Care at home", "green")),
        stopped_line=f"{name} is not available to you just now. In an emergency, call 1122.",
        resumed_line=f"{name} is available again.",
        staff_messages=({"id": "call", "label": "We will call", "text": "Shalamar staff will call you."},),
        parts=(
            Part("readings", "Readings", acts="review_cases"),
            Part("clinic", "Clinic list", where="menu"),
            Part("admin_only", "Settings", where="menu", needs="manage_staff"),
        ),
    )


class StandIn:
    """One stand-in chatbot."""

    def __init__(self, description: Description) -> None:
        self.description = description
        self.seen: dict[str, list[str]] = {}
        self.done: set[str] = set()
        self.crash = False
        self.slow: float | None = None
        self.release = threading.Event()
        self.notes: list[str] = []

    # ---- router.Bot -----------------------------------------------------------------------------
    def handle(self, patient, text=None, *, message_id=None):
        if self.crash:
            raise RuntimeError(f"{self.description.name} broke")
        if self.slow is not None:
            self.release.wait(self.slow)
        self.seen.setdefault(patient, []).append(text or "")
        if (text or "").strip().lower() == "done":
            self.done.add(patient)
            return [Item("text", f"{self.description.name}: finished")]
        return [Item("text", f"{self.description.name} heard: {text}")]

    def open(self, patient):
        self.seen.setdefault(patient, []).append("(opened)")
        self.done.discard(patient)
        return [Item("text", f"{self.description.name}: first question")]

    def finished(self, patient):
        return patient in self.done

    # ---- its cases on the staff pages (src/shalamar/cases.py) ------------------------------------
    def _row(self, patient: str) -> dict:
        said = self.seen.get(patient, [])
        red = any("chest pain" in s for s in said)
        return {
            "ref": f"c-{patient[-4:]}",
            "patient": "Zara Testname",
            "phone": patient,
            "started_at": "2026-12-22T09:00:00+00:00",
            "last_at": "2026-12-22T09:05:00+00:00",
            "state": "finished" if patient in self.done else "open",
            "outcome": "emergency" if red else None,
        }

    def cases(self):
        return [self._row(p) for p in self.seen]

    def case(self, ref):
        patient = next((p for p in self.seen if self._row(p)["ref"] == ref), None)
        if patient is None:
            return None
        return {
            **self._row(patient),
            "sections": [{"heading": "What it heard", "lines": self.seen[patient]}],
            "conversation": [
                {"who": "family", "text": s, "at": "2026-12-22T09:00:00+00:00"} for s in self.seen[patient]
            ],
        }

    # ---- its own parts of the staff pages (plug.Part) --------------------------------------------
    def staff_part(self, part, ref):
        if self.crash:
            raise RuntimeError(f"{self.description.name} broke")
        return {"part": part, "ref": ref, "notes": list(self.notes)}

    def staff_act(self, part, ref, sent, by):
        if not sent.get("note"):
            raise Refused("Write a note first.")
        self.notes.append(f"{sent['note']} ({by['name']})")
        return {"notes": list(self.notes)}

    def alerts(self, patient):
        if any("chest pain" in s for s in self.seen.get(patient, [])):
            return [{"ref": self._row(patient)["ref"], "level": "bad", "title": "Red outcome: phone the family"}]
        return []


SAMPLE = describe("sample", "S", "Sample")
OTHER = describe("other", "O", "Other")


def quick(d: Description, seconds: float) -> Description:
    return replace(d, time_limit=seconds)
