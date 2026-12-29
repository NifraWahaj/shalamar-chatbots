"""A family's WhatsApp on the shared number, through the platform alone, with stand-in chatbots
(standin.py): what the platform's own tests drive."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest
from standin import OTHER, SAMPLE, StandIn

from shalamar import access as acc
from shalamar import codes, plug, programmes, whatsapp
from shalamar.store import PlatformStore

PHONE = "923000007901"


class Phone:
    def __init__(self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch, descriptions=(SAMPLE, OTHER)) -> None:
        described = tuple(descriptions)
        monkeypatch.setattr(programmes, "described", lambda: described)
        monkeypatch.setattr(programmes, "declared", lambda: described)
        self.store = PlatformStore(tmp_path / "platform.db")
        self.bots = {d.programme: StandIn(d) for d in described}
        self.loaded = [plug.Loaded(f"standin.{p}", b.description, b) for p, b in self.bots.items()]
        self.got: list[dict] = []
        self.clock = datetime(2026, 12, 22, 9, 0, tzinfo=UTC)
        self.n = 0
        monkeypatch.setattr(whatsapp, "send", lambda to, body, store=None: self.got.append(body) or True)
        self.router = whatsapp.make_router(self.store, self.loaded, require_enrolment=True)
        self.router._now = lambda: self.clock

    # ---- set-up -------------------------------------------------------------------------------
    def register(self, programmes_: set[str], phone: str = PHONE) -> None:
        """Registered at the desk for these programmes: waiting for its code."""
        self.store.enrol(phone, "", "", acc.otp_expiry(), by="desk", programmes=programmes_)
        self.store.link_phone(phone, self.store.household_for("phone", phone), "Mother")  # its family

    def code(self, programme: str, subject: str = "s1", phone: str = PHONE) -> str:
        return codes.issue(self.store, programme, subject, phone, by="desk")

    def ready(self, programmes_: set[str], phone: str = PHONE, language: str = "en") -> None:
        """Signed up: each programme's code accepted, language chosen, each programme's consent given
        and yes to its study."""
        self.register(programmes_, phone)
        self.store.grant_access(phone)
        for p in programmes_:
            self.unlock(p, phone)
        self.store.set_family_language(phone, language)
        for p in programmes_:
            self.store.set_consent(phone, p, "agreed")
            self.store.set_study(phone, p, True)

    def unlock(self, programme: str, phone: str = PHONE) -> None:
        """One of this programme's codes accepted on the number (as if the family had sent it)."""
        subject = f"s-{programme}" if phone == PHONE else f"s-{programme}-{phone}"  # a code is one number's
        codes.issue(self.store, programme, subject, phone, by="desk")
        self.store.accept_code(programme, subject)

    def later(self, hours: float) -> None:
        self.clock += timedelta(hours=hours)

    # ---- talking ------------------------------------------------------------------------------
    def say(self, text: str, tap: str | None = None, phone: str = PHONE) -> list[str]:
        self.n += 1
        if tap:
            message = {"from": phone, "id": f"w{self.n}", "type": "interactive",
                       "interactive": {"type": "button_reply", "button_reply": {"id": tap, "title": text}}}  # fmt: skip
        else:
            message = {"from": phone, "id": f"w{self.n}", "type": "text", "text": {"body": text}}
        start = len(self.got)
        whatsapp.handle_message(self.router, message)
        return [words(b) for b in self.got[start:]]

    def buttons(self) -> list[str]:
        last = next(b for b in reversed(self.got) if b["type"] == "interactive")
        action = last["interactive"]["action"]
        return [b["reply"]["id"] for b in action.get("buttons", [])] or [
            r["id"] for s in action.get("sections", []) for r in s["rows"]
        ]


def words(body: dict) -> str:
    if body["type"] == "text":
        return body["text"]["body"]
    if body["type"] == "interactive":
        return body["interactive"]["body"]["text"]
    return f"({body['type']})"
