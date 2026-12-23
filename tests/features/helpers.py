"""What several feature tests share: the rules, a conversation played to its outcome, and the
paediatric chatbot behind the platform's sign-up, as the shared number runs it."""

from shalamar.engine import Engine
from shalamar.paediatric_description import DESCRIPTION as PAEDIATRIC
from shalamar.signup import SignUp

CH = "web"
e = Engine()


def run_to_outcome(conv, who, answers):
    """Drive a real conversation to its outcome, answering from `answers`
    and "no" to anything not listed. Returns the final turn's replies."""
    conv.greeting(CH, who)
    conv.handle(CH, who, "my child is unwell")
    conv.handle(CH, who, "Sara")
    out = conv.handle(CH, who, "3 years")
    if conv.store.get_conversation(CH, who)["stage"] == "opening":
        # "3 years" was taken as the first description, which says nothing about
        # the child's health: the parent is asked once more.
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
        value = answers.get(sign, (30 if sign == "breaths_per_minute" else 2) if spec["type"] == "number" else False)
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
    is the chatbot's own."""

    def __init__(self, conv):
        self.conv = conv
        self.signup = SignUp(
            conv.store,
            {PAEDIATRIC.programme: PAEDIATRIC},
            lambda programme: conv,
            require_enrolment=conv.require_enrolment,
        )

    def handle(self, channel, sender, text):
        replies = self.signup.gate(channel, sender, text)
        if replies is None:
            replies = self.signup.pending(channel, sender, text, PAEDIATRIC.programme)
        return self.conv.handle(channel, sender, text) if replies is None else replies

    def __getattr__(self, name):
        return getattr(self.conv, name)


def as_messages(replies, token: str = "") -> list[dict]:
    """The paediatric chatbot's replies as WhatsApp gets them: made into plug items by the chatbot
    (paediatric_items) and each sent as the platform sends it (items.render), pictures and voice
    notes uploaded with `whatsapp.upload_file`. Words over WhatsApp's limits fail the test."""
    from shalamar import items, paediatric_items, whatsapp

    out: list[dict] = []
    for item in paediatric_items.items(replies):
        sent = items.render(item, token, lambda path: whatsapp.upload_file(path))
        assert not isinstance(sent, str), sent
        out += sent.bodies
    return out


def paediatric_case(store, assessment_id):
    """A paediatric check as the shared case actions take it (src/shalamar/cases.py): the case,
    where its family is, and the paediatric chatbot's own words."""
    from shalamar import cases
    from shalamar.admin import _where

    case = cases.resolve(store, assessment_id)
    where = _where(store, assessment_id)
    return case, (cases.Reach(*where) if where else None), PAEDIATRIC
