"""Children's codes in the chat.

    uv run pytest tests/features/test_codes_in_chat.py

A family with several children sends their codes together, and each right one unlocks its
child. A code sent in the middle of another child's check asks whether to finish that check or
switch, instead of dropping it. At the end of a check, a child still locked is named, with how
to unlock them.
"""

from helpers import Chat, born, e

from shalamar import signup
from shalamar.codes import codes_in
from shalamar_paediatrics.conversation.flow import Conversation
from shalamar_paediatrics.staff import registration
from shalamar_paediatrics.store import SQLiteStore

CH = "whatsapp"
STAFF = {"name": "Nurse Test", "username": "nurse"}
RULES = e.rules["child_codes"]


def family(tmp_path, phone, names=("Ali", "Sara")):
    store = SQLiteStore(tmp_path / f"{phone}.db")
    conv = Chat(Conversation(e, store, require_enrolment=True))
    kids = [{"name": n, "dob": born(36)} for n in names]
    out = registration.register(store, STAFF, phone, "", kids)
    return store, conv, [c["code"] for c in out["codes"]]


def words(replies) -> str:
    return " ".join(r.text or "" for r in replies)


def into_a_check(store, conv, phone, code):
    """The first child's code, the consent, English, then into the check with a cough."""
    for text in (code, "English", "I agree", "Yes", "yes"):
        conv.handle(CH, phone, text)
    conv.handle(CH, phone, "he has a cough")
    assert store.get_conversation(CH, phone)["stage"] == "asking"


def finish(store, conv, phone):
    out = []
    for _ in range(80):
        state = store.get_conversation(CH, phone)
        if state["stage"] not in ("asking", "immunisation"):
            break
        spec = e.signs.get(state["pending"] or "", {"type": "bool"})
        if spec["type"] == "number":
            answer = "30" if state["pending"] == "breaths_per_minute" else "2"
        else:
            answer = "no" if spec.get("polarity", "yes") == "yes" else "yes"
        out = conv.handle(CH, phone, answer)
    return out


def test_several_codes_in_one_message(check, tmp_path):
    _, conv, (ali, sara) = family(tmp_path, "923000009001")
    out = conv.handle(CH, "923000009001", f"{ali}\n{sara}")
    check("both accepted at once", out[0].text, signup.WORDS["codes"]["accepted_many"].format(names="Ali and Sara"))
    check("then the language", out[-1].data["options"][0]["id"], "en")
    conv.handle(CH, "923000009001", "English")
    conv.handle(CH, "923000009001", "I agree")
    who = conv.handle(CH, "923000009001", "Yes")  # yes to the study
    check("both children offered", [o["label"].split(" (")[0] for o in who[-1].data["options"]][:2], ["Ali", "Sara"])


def test_several_codes_one_wrong(check, tmp_path):
    store, conv, (ali, _) = family(tmp_path, "923000009002")
    out = conv.handle(CH, "923000009002", f"{ali} and 999999")
    check("the wrong one said first", out[0].text, signup.WORDS["codes"]["wrong_one"])
    check("then the right one goes on: the language", "Which language" in (out[1].text or ""), True)
    check("Sara still locked", store.child_usable(store.children(store.household_for(CH, "923000009002"))[1].id), False)


def test_a_code_mid_check_finish_first(check, tmp_path):
    store, conv, (ali, sara) = family(tmp_path, "923000009003")
    into_a_check(store, conv, "923000009003", ali)
    pending = store.get_conversation(CH, "923000009003")["pending"]
    out = conv.handle(CH, "923000009003", sara)
    check(
        "asked, not jumped: one message", [r.text for r in out], [RULES["mid_check"].format(new="Sara", current="Ali")]
    )
    check("Sara unlocked", "Sara" in words(conv.handle(CH, "923000009003", "?")), True)
    back = conv.handle(CH, "923000009003", "finish")
    state = store.get_conversation(CH, "923000009003")
    check("finish first: the same question again", (state["stage"], state["pending"]), ("asking", pending))
    check("and told how to check Sara after", back[0].text, RULES["finishing"].format(current="Ali", new="Sara"))


def test_a_code_mid_check_switch(check, tmp_path):
    store, conv, (ali, sara) = family(tmp_path, "923000009004")
    into_a_check(store, conv, "923000009004", ali)
    conv.handle(CH, "923000009004", sara)
    out = conv.handle(CH, "923000009004", "switch")
    sara_id = store.children(store.household_for(CH, "923000009004"))[1].id
    check("switched", out[0].text, RULES["switching"].format(new="Sara", current="Ali"))
    check("now Sara's check", store.get_conversation(CH, "923000009004")["child_id"], sara_id)


def test_a_child_still_locked_at_the_end(check, tmp_path):
    store, conv, (ali, _) = family(tmp_path, "923000009005")
    into_a_check(store, conv, "923000009005", ali)
    out = finish(store, conv, "923000009005")
    check("named at the end, with how to unlock", out[-1].text, RULES["locked_one"].format(name="Sara"))


def test_nothing_said_when_all_unlocked(check, tmp_path):
    store, conv, (ali, sara) = family(tmp_path, "923000009006")
    conv.handle(CH, "923000009006", f"{ali} {sara}")
    for text in ("English", "I agree", "Yes", "Ali"):
        conv.handle(CH, "923000009006", text)
    conv.handle(CH, "923000009006", "he has a cough")
    out = finish(store, conv, "923000009006")
    check("no locked note", any("cannot be checked here yet" in (r.text or "") for r in out), False)


def test_how_codes_can_be_written(check):
    for text in ("123456 654321", "123456, 654321", "123456,654321", "123456\n654321", "123456 and 654321",
                 "123 456, 654 321", "۱۲۳۴۵۶، ۶۵۴۳۲۱"):  # fmt: skip
        check(f"read: {text!r}", codes_in(text), ["123456", "654321"])
    check("an answer is not a code", codes_in("2"), [])
    check("a sentence with a number is not a code", codes_in("she is 123456 days"), [])


# ---- guessing a code --------------------------------------------------------


def test_one_message_cannot_carry_hundreds_of_codes(check):
    """A WhatsApp message holds 4096 characters. Every six-digit group in it used to be tried."""
    check("at most five codes are read", len(codes_in(" ".join(["123456"] * 585))), 5)
    check("a real family is untouched", codes_in("123456 654321 111111"), ["123456", "654321", "111111"])


def test_five_wrong_codes_stop_this_number(check, tmp_path):
    """Without a limit, a number that knew a registered family's phone could work through all
    one million codes."""
    phone = "923000009101"
    store, conv, (ali, _sara) = family(tmp_path, phone)
    wrong = "000000" if ali != "000000" else "000001"

    for _ in range(5):
        conv.handle(CH, phone, wrong)

    out = words(conv.handle(CH, phone, wrong))
    check("the sixth try is refused, not checked", "Too many tries" in out, True)
    check("and the family is told how long to wait", "15 minutes" in out, True)

    # The right code is not even looked at while the number is locked out.
    out = words(conv.handle(CH, phone, ali))
    check("a locked number cannot guess its way past the lock", "Too many tries" in out, True)
    kid = store.children(store.household_for("phone", phone))[0]
    check("so the child stays locked", store.child_usable(kid.id), False)


def test_a_family_who_mistypes_twice_is_not_punished(check, tmp_path):
    """Five is for a stranger working through the codes, not for a parent with fat fingers."""
    phone = "923000009102"
    store, conv, (ali, _sara) = family(tmp_path, phone)
    wrong = "000000" if ali != "000000" else "000001"

    conv.handle(CH, phone, wrong)
    conv.handle(CH, phone, wrong)
    out = words(conv.handle(CH, phone, ali))
    check("the right code still works after two mistakes", "Too many tries" in out, False)
    check("and the count starts over", store.family_signin(phone)["failures"], 0)


def test_a_wrong_code_counts_once_before_the_first_code(check, tmp_path):
    """Before a number had sent its first right code, one wrong code was counted twice, so it was
    stopped after three tries instead of five."""
    phone = "923000009103"
    store, conv, (ali, _sara) = family(tmp_path, phone)
    wrong = "000000" if ali != "000000" else "000001"

    for n in range(1, 5):
        out = words(conv.handle(CH, phone, wrong))
        check(f"wrong code {n}: told it is wrong", "Too many tries" in out, False)
        check(f"wrong code {n}: counted once", store.family_signin(phone)["failures"], n)
    out = words(conv.handle(CH, phone, wrong))
    check("the fifth stops the number", "Too many tries" in out, True)
    out = words(conv.handle(CH, phone, ali))
    check("and the right code is not looked at after it", "Too many tries" in out, True)


def test_four_wrong_codes_then_the_right_one_before_the_first_code(check, tmp_path):
    phone = "923000009104"
    store, conv, (ali, _sara) = family(tmp_path, phone)
    wrong = "000000" if ali != "000000" else "000001"
    for _ in range(4):
        conv.handle(CH, phone, wrong)
    out = words(conv.handle(CH, phone, ali))
    check("still let in", "Too many tries" in out, False)
    kid = store.children(store.household_for("phone", phone))[0]
    check("the child is usable", store.child_usable(kid.id), True)
    check("and the count starts over", store.family_signin(phone)["failures"], 0)
