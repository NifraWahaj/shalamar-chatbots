"""What several feature tests share: the rules, and a conversation played to its outcome."""

from shalamar.engine import Engine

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
