"""What several feature tests share: the rules, a conversation played to its outcome, and the
paediatric chatbot behind the platform's sign-up, as the shared number runs it."""

import json
import uuid
import weakref
from datetime import date

import pytest

from shalamar.signup import VOICE, SignUp
from shalamar_paediatrics.description import DESCRIPTION as PAEDIATRIC
from shalamar_paediatrics.rules.engine import Engine

CH = "web"
e = Engine()


def begin_check(conv, who, words, name="Sara", months=36):
    """Start a check for a registered child: "Is this about Sara?", yes, then the parent's own
    `words`. Returns the replies to those words. The child is registered if the family has none."""
    home = conv.store.household_for(CH, who)
    if not conv.store.children(home):
        today = date.today()
        born = date(today.year - (months + 12 - today.month) // 12, (today.month - months - 1) % 12 + 1, 1)
        conv.store.register_child(home, name, dob=born.isoformat())
    conv.greeting(CH, who)
    conv.handle(CH, who, "yes")
    return conv.handle(CH, who, words)


def run_to_outcome(conv, who, answers):
    """Drive a real conversation to its outcome, answering from `answers`
    and "no" to anything not listed. Returns the final turn's replies."""
    out = begin_check(conv, who, "my child is unwell")
    if conv.store.get_conversation(CH, who)["stage"] == "opening":
        # The words said nothing about the child's health: the parent is asked once more.
        out = conv.handle(CH, who, "she is unwell")
    for _ in range(40):
        state = conv.store.get_conversation(CH, who)
        if state["stage"] == "done":
            return out
        if state["stage"] == "harm_check":
            # "Did your child swallow anything harmful or get hurt?" (asked because "my child is
            # unwell" names no symptom): no, so the check goes on.
            out = conv.handle(CH, who, "no")
            continue
        if state["stage"] in ("immunisation", "profile"):
            # The vaccine questions, just before a home-care or seen-today result.
            out = conv.handle(CH, who, "yes" if state["stage"] == "immunisation" else "no")
            continue
        sign = state.get("pending")
        spec = e.signs[sign]
        usual = {"breaths_per_minute": 30, "temperature_f": "not measured"}.get(sign, 2)
        value = answers.get(sign, usual if spec["type"] == "number" else False)
        if value is None:
            reply = "not sure"
        elif isinstance(value, bool):
            # `answers` says whether the sign is present; some questions are
            # asked the other way round ("Is your child able to drink?").
            said_yes = value if e.signs[sign].get("polarity", "yes") == "yes" else not value
            reply = "yes" if said_yes else "no"
        else:
            reply = str(value)
        out = conv.handle(CH, who, reply)
    raise AssertionError("conversation did not finish")


class Chat:
    """The platform's sign-up (src/shalamar/signup.py), then the paediatric chatbot: what a family
    meets on the shared number with that one chatbot (router.Router does the same). Anything else
    is the chatbot's own. "Would you like voice notes?" is answered yes here, for the tests that are not
    about it, unless `asks_voice`."""

    def __init__(self, conv, asks_voice=False):
        self.conv, self.asks_voice = conv, asks_voice
        self.signup = SignUp(
            conv.store,
            {PAEDIATRIC.programme: PAEDIATRIC},
            lambda programme: conv,
            require_enrolment=conv.require_enrolment,
        )

    def handle(self, channel, sender, text):
        said = self.signup.gate(channel, sender, text)
        if said is None:
            said = self.signup.pending(channel, sender, text, PAEDIATRIC.programme)
        if said is None:
            return self.conv.handle(channel, sender, text)
        waiting = (self.conv.store.signup_asking(sender) or "").startswith(VOICE)
        return self.handle(channel, sender, "yes") if waiting and not self.asks_voice else said.replies

    def __getattr__(self, name):
        return getattr(self.conv, name)


def as_messages(replies, token: str = "") -> list[dict]:
    """The paediatric chatbot's replies as WhatsApp gets them: made into plug items by the chatbot
    (paediatric_items) and each sent as the platform sends it (items.render), pictures and voice
    notes uploaded with `whatsapp.upload_file`. Words over WhatsApp's limits fail the test."""
    from shalamar import items, whatsapp
    from shalamar_paediatrics.wording import items as paediatric_items

    out: list[dict] = []
    for item in paediatric_items.items(replies):
        sent = items.render(item, token, lambda path: whatsapp.upload_file(path))
        assert not isinstance(sent, str), sent
        out += sent.bodies
    return out


def paediatric_calls(store):
    """The paediatric chatbot's hooks on the staff side, as the staff pages' server has them
    (src/shalamar/web.py), on this database."""
    from shalamar import plug
    from shalamar_paediatrics.bot import PaediatricBot
    from shalamar_paediatrics.conversation.flow import Conversation
    from shalamar_paediatrics.rules.engine import Engine

    return plug.Calls([plug.Loaded("paediatric", PAEDIATRIC, PaediatricBot(Conversation(Engine(), store), "whatsapp"))])


def registered_for(store, phone, programmes):
    """A number registered for these programmes, with one code of each accepted on it (the
    platform opens a programme only then: router.Router._needs_code). The paediatric chatbot's
    codes are its children's, accepted as the family sends them."""
    from shalamar import codes

    store.set_programmes(phone, set(programmes))
    for p in sorted(set(programmes) - {"paediatrics"}):
        if not store.programme_unlocked(phone, p):
            codes.issue(store, p, f"test-{p}", phone, by="test")
            store.accept_code(p, f"test-{p}")


def listed(store):
    """The case list as staff get it (src/shalamar/cases.py), each row with the check's own id
    (`ref`) beside its case number, for the tests."""
    from shalamar import cases

    calls = paediatric_calls(store)
    rows = cases.case_rows(store, calls, {"roles": ["system_admin"], "programmes": ["paediatrics"]})
    return [{**r, "ref": cases.resolve(store, calls, r["id"]).ref} for r in rows]


def paediatric_case(store, assessment_id):
    """A paediatric check as the shared case actions take it (src/shalamar/cases.py): the case,
    where its family is, and the paediatric chatbot's own words."""
    from shalamar import cases

    calls = paediatric_calls(store)
    case = cases.resolve(store, calls, assessment_id)
    return case, cases.reach(store, calls, case), PAEDIATRIC


def in_the_study(store, sender: str) -> None:
    """The family agreed to the chatbot and said yes to its study, as on WhatsApp: only then are
    their cases in the study export."""
    store.set_consent(sender, "paediatrics", "agreed")
    store.set_study(sender, "paediatrics", True)


def case_data(store) -> list[dict]:
    """The Paediatrics de-identified case data (src/shalamar/study.py), as the downloaded file has it."""
    import csv

    from shalamar import study

    out = study.export(store.platform, paediatric_calls(store), PAEDIATRIC)
    return list(csv.DictReader(out["csv"].lstrip("\ufeff").splitlines()))


def handed_back(store, assessment_id: str, by: str):
    """What the paediatric chatbot tells a check's family as the doctor hands them back (its
    `doctor_ended`), as the staff pages ask it (src/shalamar/api_v2.py)."""
    from shalamar import cases

    calls = paediatric_calls(store)
    reach = cases.reach(store, calls, cases.resolve(store, calls, assessment_id))
    return calls("paediatrics", "doctor_ended", reach.sender, by) if reach and reach.sender else None


def notice_subjects(store):
    """Who a hospital notice can be about, as the staff pages ask the paediatric chatbot."""
    return paediatric_calls(store)("paediatrics", "notice_subjects")


_ROUTERS: weakref.WeakKeyDictionary = weakref.WeakKeyDictionary()


def app_conversation(path, require_enrolment: bool = True):
    """The paediatric chatbot's conversation on a database of its own, as the app makes it."""
    from shalamar_paediatrics.conversation.flow import Conversation
    from shalamar_paediatrics.rules.engine import Engine
    from shalamar_paediatrics.store import SQLiteStore

    return Conversation(Engine(), SQLiteStore(path), require_enrolment)


def paediatric_loaded(conv):
    """The paediatric chatbot made from this conversation, as plug.load gives a chatbot."""
    from shalamar import plug
    from shalamar_paediatrics.bot import PaediatricBot

    return plug.Loaded("shalamar_paediatrics.bot", PAEDIATRIC, PaediatricBot(getattr(conv, "conv", conv), "whatsapp"))


def router_for(conv):
    """The WhatsApp service's router with the paediatric chatbot made from this conversation (one
    per conversation)."""
    from shalamar import whatsapp

    if conv not in _ROUTERS:
        inner = getattr(conv, "conv", conv)
        _ROUTERS[conv] = whatsapp.make_router(
            inner.store.platform, [paediatric_loaded(inner)], require_enrolment=inner.require_enrolment
        )
    return _ROUTERS[conv]


class OnWhatsApp:
    """The paediatric chatbot as families meet it: the whole platform around it, so that staff's stops,
    pauses and doctor chats, sign-up and "voice off" are answered as they are on the shared number. What
    a message got back is read from the conversation staff see. Voice notes are said yes to, as in Chat."""

    def __init__(self, conv):
        self.conv = conv

    def handle(self, channel, sender, text):
        from shalamar import whatsapp
        from shalamar.replies import Reply

        db, router = self.conv.store.db, router_for(self.conv)
        last = db.execute("SELECT COALESCE(MAX(id), 0) FROM message").fetchone()[0]
        message = {"from": sender, "id": uuid.uuid4().hex, "type": "text", "text": {"body": text}}
        with pytest.MonkeyPatch.context() as patch:
            patch.setattr(whatsapp, "send", lambda to, body, store=None: True)
            patch.setattr(whatsapp, "show_typing", lambda wamid: None)
            whatsapp.handle_message(router, message)
        if (self.conv.store.signup_asking(sender) or "").startswith(VOICE):
            return self.handle(channel, sender, "yes")
        rows = db.execute(
            "SELECT kind, text, data FROM message WHERE id>? AND sender_id=? AND direction='out' ORDER BY id",
            (last, sender),
        )
        return [Reply(r["kind"], r["text"], json.loads(r["data"] or "{}")) for r in rows]

    def __getattr__(self, name):
        return getattr(self.conv, name)


def staff_server(conv, **kwargs):
    """The staff pages' server with the paediatric chatbot made from this conversation."""
    from shalamar import web

    inner = getattr(conv, "conv", conv)
    return web.create_app(inner.store.platform, chatbots=[paediatric_loaded(inner)], **kwargs)
