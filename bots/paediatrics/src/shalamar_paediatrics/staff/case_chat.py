"""What the chatbot made of each message of a check, for its case page (src/shalamar/cases.py, `marks`): the
question each of its own asked, and what was taken from each of the parent's."""

from __future__ import annotations

from typing import Any

from shalamar_paediatrics.rules.engine import Engine
from shalamar_paediatrics.rules.guideline import OUTCOME_OF
from shalamar_paediatrics.rules.logic import NOT_MEASURED, Facts, Rules
from shalamar_paediatrics.store import PaediatricStore

Mark = dict[str, Any]
# A parent's "Show picture" (tapped or typed) is a request, not an answer.
_PICTURE_ASKS = {"show picture", "show the picture", "show me the picture", "picture", "photo", "image"}


def marks(engine: Engine, store: PaediatricStore, assessment_id: str, rows: list[Any], facts: Facts) -> dict[str, Mark]:
    """By the message's id in the platform's log: the parent's with the answer to the question it replied to and
    the words of the button they tapped, the chatbot's with the question it asked or the outcome it gave."""
    asks = {" ".join(spec.get("question", "").split()): sign for sign, spec in engine.signs.items()}
    taken = Taken(engine, rows, facts)
    out: dict[str, Mark] = {}
    offered: list[dict[str, Any]] = []  # every button sent since the parent last wrote
    last: list[dict[str, Any]] = []  # the buttons on the latest message (a list of children)
    for m in store.messages(assessment_id):
        data, mark = m["data"] or {}, out.setdefault(str(m["id"]), {})
        if m["direction"] == "out":
            last = list(data.get("options") or [])
            # A question's picture or clip button rides on it (prompts.ask).
            offered = offered + last + list((data.get("offer") or {}).get("options") or [])
            if sign := asks.get(" ".join((m["text"] or "").split())):
                mark["question"] = sign
            if m["kind"] == "result":
                mark["result"] = OUTCOME_OF.get(str(data.get("colour")))
        elif m["direction"] == "in":
            position, label = tapped(m["text"], last, offered)
            offered = []
            mark["notes"] = taken.notes(_norm(position or m["text"]), data.get("pending"))
            if data.get("to_doctor"):
                mark["notes"].append(
                    {"kind": "doctor", "label": "Reply to " + data["to_doctor"], "value": "not read by the chatbot"}
                )
            if words := position or label:
                mark["text"] = words
    return out


def tapped(
    text: str | None, last: list[dict[str, Any]], offered: list[dict[str, Any]]
) -> tuple[str | None, str | None]:
    """The words the parent tapped. A tap arrives as the button's position on a list of children ("1"), or as
    its id ("show picture" for both picture and video): the first is given as (words, None), the second as
    (None, words)."""
    raw = (text or "").strip()
    if raw.isdigit() and 1 <= int(raw) <= len(last) and last[int(raw) - 1].get("label"):
        return str(last[int(raw) - 1]["label"]), None
    return None, next((str(o["label"]) for o in reversed(offered) if o.get("label") and str(o.get("id")) == raw), None)


class Taken:
    """What was taken from each parent message. An answer read from their own words is quoted once."""

    def __init__(self, engine: Engine, rows: list[Any], facts: Facts) -> None:
        self.engine, self.facts = engine, facts
        self.answers = {r["name"]: r for r in rows}
        self.quoted: set[str] = set()

    def notes(self, text: str, pending: str | None) -> list[dict[str, Any]]:
        notes = []
        if text not in _PICTURE_ASKS and pending in self.answers and pending in self.engine.signs:
            answer = self.answers[pending]
            notes.append(self._note("model" if answer["source"] == "extracted" else "answer", pending))
            if answer["evidence"]:
                self.quoted.add(pending)
        for name, answer in self.answers.items():
            quote = answer["evidence"]
            if answer["source"] != "extracted" or name in self.quoted or name == pending or not quote:
                continue
            if _norm(quote) in text and name in self.engine.signs:
                self.quoted.add(name)
                notes.append({**self._note("model", name), "quote": quote})
        return notes

    def _note(self, kind: str, sign: str) -> dict[str, Any]:
        phrases = self.engine.rules.get("display", {}).get("signs", {})
        source = self.answers[sign]["source"] if sign in self.answers else ""
        value = "not measured" if source == NOT_MEASURED else _sign_value(self.engine.signs[sign], self.facts.get(sign))
        return {"kind": kind, "label": phrases.get(sign, sign.replace("_", " ")), "value": value}


def _norm(t: str | None) -> str:
    return " ".join((t or "").lower().replace("\u2019", "'").split())


def _sign_value(spec: Rules, value: Any) -> str:
    """Whether the SIGN is present, to go with the sign's own phrase.
    Not the parent's word: "yes" to "is your child drinking normally?"
    means "cannot drink: no"."""
    if value is None:
        return "not sure"
    if spec.get("type") == "number":
        return f"{value:g}"
    return "yes" if value else "no"
