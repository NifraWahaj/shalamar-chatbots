"""Where a chatbot's rules and questions come from, for its staff: the documents it declares
(Description.sources), opened at a page, and what each question is for (Description.questions).
Every word is the chatbot's own; the platform only lays them out and checks who opens a file."""

from __future__ import annotations

from collections.abc import Iterable
from typing import Any

from shalamar import programmes
from shalamar.plug import Description, Outcome, Question, Source


def find(programme: str, source: str) -> Source | None:
    """A source a chatbot declares, by its id."""
    return next(
        (s for d in programmes.described() if d.programme == programme for s in d.sources if s.id == source), None
    )


def link(d: Description, source: str, page: int | None = None) -> str | None:
    """Its file's address (src/shalamar/web.py), at that page; None if it has no file."""
    if not any(s.id == source and s.file for s in d.sources):
        return None
    return f"/sources/{d.programme}/{source}" + (f"#page={page}" if page else "")


def name(d: Description, source: str) -> str:
    return next((s.name for s in d.sources if s.id == source), "")


def outcome(d: Description, id: str | None) -> dict[str, str] | None:
    """One of the results a chatbot declares, in the staff API's shape (api_models.Outcome)."""
    return outcome_in(d.outcomes, id)


def outcome_in(outcomes: Iterable[Outcome], id: str | None) -> dict[str, str] | None:
    return next(({"id": o.id, "label": o.label, "colour": o.colour} for o in outcomes if o.id == id), None)


def about(d: Description, q: Question) -> dict[str, Any]:
    """Where a question comes from, in the staff API's shape (api_models.QuestionHelp)."""
    pages: dict[str, set[int]] = {}
    for r in q.rules:
        if r.page and link(d, r.source):
            pages.setdefault(r.source, set()).add(r.page)
    return {
        "question": q.text,
        "records": q.records,
        "who": q.who,
        "rules": [
            {
                "name": r.name,
                "outcome": outcome(d, r.outcome),
                "source": r.where or name(d, r.source),
                "page": r.page,
                "link": link(d, r.source, r.page) if r.page else None,
            }
            for r in q.rules
        ],
        "documents": [
            {"name": name(d, s), "pages": [{"page": p, "link": link(d, s, p)} for p in sorted(found)]}
            for s, found in pages.items()
        ],
    }
