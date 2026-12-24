"""Family messages: what a family reads is safe and fits WhatsApp. Families are never told a
condition name, a medicine or a dose; only Shalamar is named; every result that is not an
emergency says when to come back; and nothing is cut off by WhatsApp's limits."""

import re
from pathlib import Path

import pytest
import yaml
from helpers import as_messages

from shalamar import urdu
from shalamar.replies import Reply
from shalamar_paediatrics.conversation import prompts
from shalamar_paediatrics.conversation.flow import Conversation
from shalamar_paediatrics.conversation.steps import identify
from shalamar_paediatrics.paths import KNOWLEDGE
from shalamar_paediatrics.rules import checkin_plan
from shalamar_paediatrics.rules.engine import Engine
from shalamar_paediatrics.wording import items as paediatric_items
from shalamar_paediatrics.wording.results import format_result

ROOT = Path(__file__).resolve().parents[3]  # the project folder
RULES = yaml.safe_load((KNOWLEDGE / "imci_rules.yaml").read_text(encoding="utf-8"))
ENGINE = Engine()
CASES = yaml.safe_load((Path(__file__).parent / "data" / "vignettes.yaml").read_text(encoding="utf-8"))

# Never in a family's message: condition names (that is diagnosing) and medicines or doses.
DIAGNOSIS = [
    "pneumonia",
    "dysentery",
    "malaria",
    "measles",
    "mastoiditis",
    "anaemia",
    "anemia",
    "malnutrition",
    "dengue",
    "meningitis",
    "sepsis",
    "infection",
]
MEDICINE = [
    "amoxicillin",
    "paracetamol",
    "antibiotic",
    "ciprofloxacin",
    "zinc",
    "salbutamol",
    "iron tablet",
    " mg",
    "mg/",
    "tablet",
    "syrup",
    "dose",
]
OTHER_PLACES = ["nearest", "bhu", "another hospital", "other hospital", "health centre", "clinic near"]
FAMILY_BLOCKS = [
    "tiers",
    "return_advice",
    "not_covered",
    "home_care",
    "consent",
    "supplements",
    "staff_messages",
    "immunisation",
    "checkins",
    "picture",
]
SKIP_KEYS = {
    "source",
    "note",
    "means",
    "behind_source",
    "id",
    "key",
    "improved_if",
    "if_not",
    "visit",
    "not_with",
    "only_with",
}


def _strings(node, path=""):
    if isinstance(node, dict):
        for k, v in node.items():
            if k not in SKIP_KEYS:
                yield from _strings(v, f"{path}.{k}")
    elif isinstance(node, list):
        for i, v in enumerate(node):
            yield from _strings(v, f"{path}[{i}]")
    elif isinstance(node, str):
        yield path, node


FAMILY_TEXT = [(p, s) for b in FAMILY_BLOCKS for p, s in _strings(RULES[b], b)]
FAMILY_TEXT += [(f"emergency.extra[{i}]", s) for i, s in enumerate(RULES["emergency"]["extra"])]
FAMILY_TEXT += [
    (f"action:{c['name']}", c["action"]) for m in RULES["modules"] for c in m["classifications"] if c.get("action")
]


# Allowed on purpose: vaccine names ("MR-I (measles and rubella)") in the national schedule, and "a dose of
# vitamin A" in the booklet's own reminder (p.11).
ALLOWED = {"immunisation.schedule": {"measles"}, "supplements": {"dose"}}


@pytest.mark.parametrize("where,text", FAMILY_TEXT, ids=[p for p, _ in FAMILY_TEXT])
def test_family_text_names_no_condition_medicine_or_other_place(where, text):
    t = text.lower()
    allowed = set().union(*(v for k, v in ALLOWED.items() if where.startswith(k)))
    found = [
        w
        for w in DIAGNOSIS + MEDICINE + OTHER_PLACES
        if w.strip() not in allowed and re.search(rf"\b{re.escape(w.strip())}", t)
    ]
    assert not found, f"{where}: {found} in {text!r}"


def _result(case):
    return format_result(ENGINE.classify(case["facts"]), ENGINE, case["facts"])


@pytest.mark.parametrize("case", CASES, ids=[c["id"] for c in CASES])
def test_result_message(case):
    data = _result(case)
    text = paediatric_items.result_text(data).lower()
    assert len(text) <= 4096, "longer than a WhatsApp message"
    assert not [w for w in DIAGNOSIS + MEDICINE if re.search(rf"\b{re.escape(w.strip())}", text)], text
    assert "shalamar" in text
    if data["colour"] == "pink":
        assert not data["follow_up"] and not data["advice"] and not data["home_care"], (
            "a family sent to emergency gets no list of reasons to come back later"
        )
    else:
        assert "within 72 hours" in text, "every result that is not an emergency gives Shalamar's 72 hours"
        assert data["advice"] and "come back straight away" in text


@pytest.mark.parametrize("case", [c for c in CASES if c["expect_colour"] != "pink"], ids=lambda c: c["id"])
def test_check_in_within_72_hours(case):
    planned = checkin_plan.plan(ENGINE, ENGINE.classify(case["facts"]))
    assert planned and planned[0] <= 3


def _asked(sign):
    return prompts.ask(ENGINE, sign, None)


@pytest.mark.parametrize("sign", [n for n, s in ENGINE.signs.items() if s.get("asked") is not False])
def test_question_fits_whatsapp(sign):
    for body in as_messages(_asked(sign)):
        if body["type"] == "interactive":
            inter = body["interactive"]
            assert len(inter["body"]["text"]) <= 1024
            for b in inter["action"].get("buttons", []):
                assert len(b["reply"]["title"]) <= 20
        elif body["type"] == "text":
            assert len(body["text"]["body"]) <= 4096


def test_every_button_label_fits_without_being_cut():
    """WhatsApp cuts a button label at 20 characters."""
    labels = [
        RULES["consent"]["agree"],
        RULES["consent"]["decline"],
        "Yes",
        "No",
        "Not sure",
        "Carry on",
        "Start again",
        RULES["picture"]["option"],
        *(
            label
            for block in ("dose_options", "daily_options", "side_options", "stop_options")
            for label in RULES["medicine"][block].values()
        ),
    ]
    assert [label for label in labels if len(label) > 20] == []
    # And in Urdu: the label is put into Urdu after it is cut, so an Urdu label over 20 made
    # Meta refuse the whole message (found in a phone test: a button went missing).
    urdu_labels = [urdu.say(label, "ur") for label in labels]
    assert [label for label in urdu_labels if len(label) > 20] == []


def test_consent_fits_whatsapp():
    reply = Reply(
        "choice",
        RULES["consent"]["text"],
        {
            "options": [
                {"id": "agree", "label": RULES["consent"]["agree"]},
                {"id": "decline", "label": RULES["consent"]["decline"]},
            ]
        },
    )
    body = as_messages([reply])[0]
    assert body["interactive"]["type"] == "button" and len(body["interactive"]["body"]["text"]) <= 1024


# ---- Keeping the result short and the chat tidy --------------------------------------------


def _family(require=True):
    import tempfile

    from shalamar_paediatrics.store import SQLiteStore

    store = SQLiteStore(Path(tempfile.mkdtemp()) / "f.db")
    store.register_child(store.household_for("phone", "923000009001"), "Sana", dob="2025-01-01")
    return store, Conversation(ENGINE, store, require_enrolment=False)


def test_certain_emergency_is_not_called_cautious():
    """A danger sign said yes: the result is certain, so no "cautious on purpose" and no
    "this rests on" notes, even though other questions were never asked."""
    _store, conv = _family()
    conv.greeting("whatsapp", "923000009001")
    conv.handle("whatsapp", "923000009001", "yes")
    conv.handle("whatsapp", "923000009001", "she is unwell")
    conv.handle("whatsapp", "923000009001", "no")  # not swallowed anything harmful, not hurt
    conv.handle("whatsapp", "923000009001", "yes")  # drinking normally
    out = conv.handle("whatsapp", "923000009001", "yes")  # vomits everything: an emergency
    result = next(r for r in out if r.kind == "result").data
    text = paediatric_items.result_text(result)
    assert result["colour"] == "pink"
    assert "cautious on purpose" not in text and "rests on" not in text


def test_same_outcome_after_go_back_says_nothing_extra():
    _store, conv = _family()
    p = "923000009001"
    conv.greeting("whatsapp", p)
    conv.handle("whatsapp", p, "yes")
    conv.handle("whatsapp", p, "she is unwell")
    conv.handle("whatsapp", p, "no")  # not swallowed anything harmful, not hurt
    conv.handle("whatsapp", p, "yes")
    conv.handle("whatsapp", p, "yes")  # emergency: vomits everything
    conv.handle("whatsapp", p, "go back")
    out = conv.handle("whatsapp", p, "yes")  # same answer again
    assert not any("does not change" in (r.text or "") for r in out)


def test_someone_else_is_one_short_message():
    import tempfile

    from shalamar_paediatrics.store import SQLiteStore

    store = SQLiteStore(Path(tempfile.mkdtemp()) / "s.db")
    conv = Conversation(ENGINE, store, require_enrolment=True)
    out = identify.not_on_record(conv.turn("whatsapp", "923000009002"))
    assert len(out) == 1 and "042-111-205-205" in out[0].text and "emergency" not in out[0].text.lower()


def test_instruction_travels_with_its_question():
    msgs = as_messages(
        [
            Reply("instruction", "Look at your child's chest while they breathe in."),
            Reply(
                "question",
                "Does the skin just below the ribs pull inwards?",
                {"options": [{"id": "yes", "label": "Yes"}, {"id": "no", "label": "No"}]},
            ),
        ]
    )
    assert len(msgs) == 1 and msgs[0]["type"] == "interactive"
    assert msgs[0]["interactive"]["body"]["text"].startswith("Look at your child's chest")
