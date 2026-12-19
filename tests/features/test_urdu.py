"""The Urdu for what the chatbot asks (knowledge/urdu.yaml), agreed question by question.

    uv run pytest tests/features/test_urdu.py

Every question, instruction and retry the chatbot can say has its Urdu, and nothing is there
for a question that no longer exists. A family who chose Urdu is asked in it: the questions,
their instructions and retries, the buttons and the danger signs' heading. Typed Urdu works as
the buttons do, "wapas" goes back, and "nahi" on the temperature means it was not measured.
"""

import yaml
from helpers import e

from shalamar import registration
from shalamar.conversation import Conversation
from shalamar.paths import ROOT
from shalamar.store import SQLiteStore

URDU = yaml.safe_load((ROOT / "knowledge" / "urdu.yaml").read_text(encoding="utf-8"))
PARTS = ("question", "instruction", "retry")


def test_every_question_has_its_urdu(check):
    asked = {k: s for k, s in e.signs.items() if s.get("question")}
    missing = [f"{k}.{p}" for k, s in asked.items() for p in PARTS if s.get(p) and p not in URDU["signs"].get(k, {})]
    check("every question, instruction and retry", missing, [])
    check("nothing for a question that is gone", sorted(set(URDU["signs"]) - set(asked)), [])
    intros = {m["id"] for m in e.modules if m.get("intro")}
    check("every section intro", sorted(intros - set(URDU["modules"])), [])
    check("the answer buttons", sorted(URDU["buttons"]), ["no", "not sure", "yes"])


def test_written_in_urdu(check):
    texts = [
        part["text"]
        for group in (URDU["signs"], URDU["modules"])
        for entry in group.values()
        for part in entry.values()
    ] + [b["text"] for b in URDU["buttons"].values()]
    check("each one is in Urdu script", [t for t in texts if not any("؀" <= c <= "ۿ" for c in t)], [])


CH = "whatsapp"
PHONE = "923000007001"


def urdu_family(tmp_path, language="Urdu – اردو"):
    store = SQLiteStore(tmp_path / "u.db")
    conv = Conversation(e, store, require_enrolment=True)
    out = registration.register(
        store, {"name": "N", "username": "n"}, PHONE, "", [{"name": "Zara", "dob": "2024-01-01"}]
    )
    for text in (out["codes"][0]["code"], language, "I agree"):
        conv.handle(CH, PHONE, text)
    # An Urdu family is now asked whether the questions should be read out loud
    # (tests/features/test_read_aloud.py). These tests are about the words, so: no.
    if store.get_conversation(CH, PHONE)["stage"] == "read_aloud":
        conv.handle(CH, PHONE, "No, text only")
    conv.handle(CH, PHONE, "Yes")
    return store, conv


def ur(sign, part="question"):
    return URDU["signs"][sign][part]["text"]


def test_asked_in_urdu(check, tmp_path):
    store, conv = urdu_family(tmp_path)
    out = conv.handle(CH, PHONE, "cough since yesterday")
    check(
        "the danger signs' heading",
        [r.text for r in out if r.kind == "section"],
        # The Urdu once it is agreed; English until then.
        [
            URDU["modules"]["danger_signs"]["intro"]["text"]
            if URDU["modules"]["danger_signs"]["intro"]["agreed"]
            else next(m["intro"] for m in conv.engine.modules if m["id"] == "danger_signs")
        ],
    )
    check("the instruction", [r.text for r in out if r.kind == "instruction"], [ur("unable_to_drink", "instruction")])
    question = next(r for r in out if r.kind == "question")
    check("the question", question.text, ur("unable_to_drink"))
    check("the buttons", [o["label"] for o in question.data["options"]], ["ہاں", "نہیں", "پتہ نہیں"])
    check("their ids stay English", [o["id"] for o in question.data["options"]], ["yes", "no", "not sure"])
    nxt = conv.handle(CH, PHONE, "ہاں")
    check("typed ہاں is yes: on to the next", store.get_conversation(CH, PHONE)["pending"], "vomits_everything")
    check("asked in Urdu", next(r for r in nxt if r.kind == "question").text, ur("vomits_everything"))
    conv.handle(CH, PHONE, "wapas")
    check("wapas goes back", store.get_conversation(CH, PHONE)["pending"], "unable_to_drink")


def test_temperature_nahi_is_not_measured(check, tmp_path):
    store, conv = urdu_family(tmp_path)
    conv.handle(CH, PHONE, "she has fever")
    for _ in range(40):
        state = store.get_conversation(CH, PHONE)
        if state["stage"] != "asking" or state["pending"] == "temperature_f":
            break
        spec = e.signs[state["pending"]]
        if spec["type"] == "number":
            conv.handle(CH, PHONE, "2")
        else:
            well = "no" if spec.get("polarity", "yes") == "yes" else "yes"
            conv.handle(CH, PHONE, "yes" if state["pending"] == "fever" else well)
    check("the temperature is asked", store.get_conversation(CH, PHONE)["pending"], "temperature_f")
    conv.handle(CH, PHONE, "nahi")
    check("nahi: not measured, and moved on", store.get_conversation(CH, PHONE)["pending"] != "temperature_f", True)


def test_english_family_unchanged(check, tmp_path):
    _, conv = urdu_family(tmp_path, "English")
    question = next(r for r in conv.handle(CH, PHONE, "cough since yesterday") if r.kind == "question")
    check("in English", question.text, " ".join(e.signs["unable_to_drink"]["question"].split()))
    check("English buttons", [o["label"] for o in question.data["options"]], ["Yes", "No", "Not sure"])


# ---- everything else the chatbot says (urdu.yaml `messages`) ----------------------------------

import re

import pytest

from shalamar import urdu, whatsapp

# Placeholders as the chatbot fills them, for checking a message comes out in Urdu.
FILL = {
    "name": "Zara",
    "days": "3 days",
    "quote": "she fell",
    "by": "Dr. Test",
    "due": "6 weeks",
    "next": "9 months",
    "doctor": "Dr. Test",
    "medicine": "Amoxicillin 5 ml.",
    "start": "10 Nov",
    "end": "13 Nov",
    "times": "08:00, 20:00",
    "time": "08:00",
    "day": "2",
    "signs": "becomes sicker or develops a fever",
    "n": "3",
    "child": "Zara",
    "age": "2 years",
    "word": "cough",
}
# Words left in English on purpose: names, the parent's own words, a medicine, the address.
KEPT = re.compile(
    r"\"[^\"]*\"|Zara|Dr\. Test|Amoxicillin|she fell|cough|ml\b|Shalamar Hospital, 2 Shalimar Link Road.*54000|https://\S+"
)
# Rulebook parts the family never reads: ids, word lists, sources, staff labels, vaccine names.
NOT_SAID = re.compile(
    r"\.(source|id|words|when|phrases|whole_message|match|not_if|unless|key|sign|improved_if|if_not|if_unsure|"
    r"skip_if|not_with|only_with|visit|colour|image|picture|video|emoji|name|urgent_source|behind_source|vaccines|under_development|"
    r"food|pause_reasons|label|already_has|classifications)\b|^language\.|^staff_messages\[\d\]\.label|"
    r"^result\.location\.|^emergency\.(?!response)|^injury\.(?!response)|^out_of_scope\.(?!now)"
)
FAMILY_FACING = (
    "tiers", "return_advice", "result", "not_covered", "out_of_scope", "injury", "cannot_attend", "immunisation",
    "home_care", "consent", "picture", "supplements", "doctor_chat", "availability", "medicine", "staff_messages",
    "emergency", "conversation", "checkins",
)  # fmt: skip


def english_left(text: str) -> bool:
    return bool(re.search(r"[A-Za-z]{3,}", KEPT.sub("", text)))


@pytest.fixture
def drafts_agreed(monkeypatch):
    """As if every Urdu draft were agreed: to check each message has its Urdu, agreed or not."""
    monkeypatch.setattr(urdu, "_agreed", lambda entry, drafts=False: entry["text"] if entry else None)
    urdu._table.cache_clear()
    yield
    urdu._table.cache_clear()


def leaves(x, path=""):
    if isinstance(x, str):
        yield path, x
    elif isinstance(x, dict):
        for k, v in x.items():
            yield from leaves(v, f"{path}.{k}")
    elif isinstance(x, list):
        for i, v in enumerate(x):
            yield from leaves(v, f"{path}[{i}]")


def test_every_message_has_its_urdu(check, drafts_agreed):
    missing = []
    for top in FAMILY_FACING:
        for path, text in leaves(e.rules[top], top):
            if NOT_SAID.search(path) or not re.search(r"[A-Za-z]{3,}", text):
                continue
            said = text.format(**FILL) if "\n" in text else " ".join(text.split()).format(**FILL)
            if english_left(urdu.say(said, "ur")):
                missing.append(path)
    check("every message in the rulebook a family can be sent", missing, [])


def test_a_whole_check_in_urdu(check, tmp_path, drafts_agreed):
    """A family who chose Urdu, through checks that end in each outcome: nothing in English but
    the child's name and what the parent typed."""
    english = []
    for first, sick in (("she has cough and fever", True), ("diarrhoea for 3 days", False), ("ear pain", True)):
        path = tmp_path / first.replace(" ", "_")
        path.mkdir()
        store, conv = urdu_family(path)
        out = conv.handle(CH, PHONE, first)
        for _ in range(80):
            state = store.get_conversation(CH, PHONE)
            if state["stage"] not in ("asking", "immunisation"):
                break
            spec = e.signs.get(state["pending"] or "", {"type": "bool"})
            danger = state["pending"] in ("unable_to_drink", "vomits_everything", "convulsions",
                                           "lethargic_or_unconscious", "other_worry")  # fmt: skip
            if spec["type"] == "number":
                answer = "60" if state["pending"] == "breaths_per_minute" else "nahi" if spec.get("unit") else "3"
            else:
                present = sick and not danger and state["stage"] != "immunisation"
                answer = "yes" if present == (spec.get("polarity", "yes") == "yes") else "no"
            out += conv.handle(CH, PHONE, answer)
        out += conv.handle(CH, PHONE, "I can't get there") + conv.handle(CH, PHONE, "thanks")
        for m in whatsapp.as_messages(out):
            text = str(urdu.message(m, "ur"))
            english += [ln for ln in re.findall(r"'(?:body|text|title)': '([^']*)'", text) if english_left(ln)]
    check("nothing left in English", english, [])


def test_staff_messages_in_urdu(check, tmp_path, drafts_agreed):
    store, _ = urdu_family(tmp_path)
    store.queue_out(CH, PHONE, "A member of Shalamar staff will contact you shortly.")
    store.queue_out(CH, PHONE, "Ali is fine, we checked the report.")
    sent = [r["text"] for r in store.take_outbox(CH, PHONE)]
    check("a prewritten message in Urdu", sent[0], "شالامار کا عملہ جلد آپ سے رابطہ کرے گا۔")
    check("a doctor's own words as written", sent[1], "Ali is fine, we checked the report.")


def test_only_agreed_urdu_is_said(check, tmp_path):
    urdu._table.cache_clear()
    entry = urdu._words()["messages"]["Noted."]
    said = urdu.say("Noted.", "ur")
    check(
        "an Urdu draft not yet agreed is said in English",
        said,
        entry["text"] if entry["agreed"] else "Noted.",
    )


def test_urdu_families_get_no_english_heading_or_age(check):
    """Found in a phone test: the check-in's heading and the children's buttons."""
    from shalamar import urdu

    rules = e.rules["result"]["headline"]
    for colour in ("pink", "yellow", "green"):
        line = rules[colour].format(name="Ali")
        check(f"the {colour} heading is said in Urdu", urdu.say(line, "ur") != line, True)
    check("a child's button keeps the name, the age in Urdu", urdu.say("Ali (2 years)", "ur"), "Ali (2 سال)")


def test_a_line_starting_with_an_english_name_reads_right_to_left(check):
    from shalamar import urdu

    check("marked right-to-left", urdu.right_to_left("Khadija کو دست لگے ہیں"), "‏Khadija کو دست لگے ہیں")
    check("an Urdu line is left alone", urdu.right_to_left("آج ہی معائنہ: Khadija"), "آج ہی معائنہ: Khadija")
    check("so is an English line", urdu.right_to_left("Ali is fine"), "Ali is fine")


def test_switching_language_carries_on(check, tmp_path):
    """Found in a web app test: after "urdu" / "english" the chatbot said "We will carry on in
    ..." and then nothing, so the parent was left waiting. It now asks again, in the new
    language, the question that was on screen, or starts a check if none is under way."""
    from shalamar.store import SQLiteStore

    store = SQLiteStore(tmp_path / "switch.db")
    conv = Conversation(e, store, require_enrolment=False)
    who = "923000008801"
    store.register_child(store.household_for("phone", who), "Ali", dob="2024-04-01")
    conv.greeting("whatsapp", who)
    conv.handle("whatsapp", who, "yes")
    out = conv.handle("whatsapp", who, "urdu")
    check("at the opening question: asked again", [r.kind for r in out], ["note", "question"])
    conv.handle("whatsapp", who, "cough")
    out = conv.handle("whatsapp", who, "english")
    check("mid-check: the question on screen again", out[-1].kind, "question")
    check("the same question", out[-1].text, e.signs[store.get_conversation("whatsapp", who)["pending"]]["question"])
