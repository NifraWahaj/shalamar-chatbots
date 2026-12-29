"""
The temperature comes before the fever question, and vomiting is asked about the last 6 hours.

    uv run pytest tests/features/test_temperature_and_vomiting.py

A reading of 99.5 °F or above is fever (booklet p.7), so the fever question is not asked. After a lower
reading, or none, it still is: the booklet counts a fever by history or by touch too. A temperature nobody
took is kept as "Not measured", apart from "Not sure". Any vomiting at all is asked with diarrhoea, for the
doctor: it never changes a result.
"""

import json

import pytest
from helpers import CH, e

from shalamar import chart
from shalamar_paediatrics.conversation.flow import Conversation
from shalamar_paediatrics.description import DESCRIPTION
from shalamar_paediatrics.rules.engine import _questions_version
from shalamar_paediatrics.rules.questions import needed_questions
from shalamar_paediatrics.staff import cases as staff_cases
from shalamar_paediatrics.staff import study_export
from shalamar_paediatrics.store import SQLiteStore

PHONE = "923000006001"
WELL = {"age_months": 24, "unable_to_drink": False, "vomits_everything": False, "convulsions": False,
        "lethargic_or_unconscious": False, "cough_or_difficult_breathing": False, "diarrhoea": False}  # fmt: skip


def reply_for(sign, yes):
    """The healthy answer to this question, or yes for a sign in `yes`."""
    spec = e.signs[sign]
    if spec["type"] == "number":
        return "not measured" if sign == "temperature_f" else "30" if sign == "breaths_per_minute" else "2"
    return "yes" if (sign in yes) == (spec.get("polarity", "yes") == "yes") else "no"


class Check:
    """One family's check, played up to a question."""

    def __init__(self, tmp_path, language=None):
        self.store = SQLiteStore(tmp_path / "t.db")
        self.conv = Conversation(e, self.store, require_enrolment=False)
        self.store.register_child(self.store.household_for(CH, PHONE), "Sana", dob="2023-01-01")
        if language:
            self.store.set_family_language(PHONE, language)
        for text in ("hi", "yes", "she is unwell"):
            self.out = self.conv.handle(CH, PHONE, text)
        if self.state["stage"] == "harm_check":
            self.out = self.conv.handle(CH, PHONE, "no")

    @property
    def state(self):
        return self.store.get_conversation(CH, PHONE)

    @property
    def pending(self):
        return self.state["pending"] if self.state["stage"] == "asking" else None

    @property
    def facts(self):
        return self.store.facts(self.state["assessment_id"])

    @property
    def sources(self):
        return self.store.sources(self.state["assessment_id"])

    def say(self, text):
        self.out = self.conv.handle(CH, PHONE, text)
        return self.out

    def to(self, sign, yes=()):
        for _ in range(40):
            if self.pending in (sign, None):
                break
            self.say(reply_for(self.pending, yes))
        assert self.pending == sign
        return self

    def shown(self, sign):
        """The answer as the case page shows it."""
        found = staff_cases.case(e, self.store, self.state["assessment_id"])["answered"]
        return next(s for s in found if s["question"] == sign)


def test_the_temperature_comes_first_with_its_button(tmp_path):
    check = Check(tmp_path).to("temperature_f")
    assert "fever" not in check.facts
    question = next(r for r in check.out if r.kind == "question")
    assert question.data["options"] == [{"id": "not measured", "label": "Not measured"}]


@pytest.mark.parametrize(("typed", "kept"), [("99.5", 99.5), ("37.5", 99.5), ("101.2", 101.2)])
def test_a_reading_at_the_cut_off_or_above_is_fever(tmp_path, typed, kept):
    check = Check(tmp_path).to("temperature_f")
    check.say(typed)
    assert (check.facts["temperature_f"], check.facts["fever"]) == (kept, True)
    assert check.pending not in ("fever", None)
    assert check.shown("fever")["how"] == "From the temperature reading"


@pytest.mark.parametrize("typed", ["99.4", "98.4", "36.9"])
def test_a_lower_reading_still_asks_about_fever(tmp_path, typed):
    check = Check(tmp_path).to("temperature_f")
    check.say(typed)
    assert check.pending == "fever"
    check.say("yes")  # a fever earlier in this illness counts
    assert check.facts["fever"] is True
    assert check.sources["fever"] == "asked_parent"
    assert check.pending not in ("fever", None)


@pytest.mark.parametrize("typed", ["not measured", "Not measured", "no", "no thermometer", "nahi", "نہیں", "نہیں ماپا",
                                   "نئیں", "نئیں ناپیا"])  # fmt: skip
def test_not_measured_is_kept_as_that(tmp_path, typed):
    check = Check(tmp_path).to("temperature_f")
    check.say(typed)
    assert check.pending == "fever"
    assert check.facts["temperature_f"] is None
    assert check.shown("temperature_f")["answer"] == "Not measured"
    row = next(r for r in study_export.rows(check.store) if r["ref"] == check.state["assessment_id"])
    assert row["values"]["temperature_f"] == "not measured"


@pytest.mark.parametrize("typed", [
    "I don't have a thermometer", "Sorry, we don't have any thermometer at home", "there is no thermometer in the house",
    "I haven't measured it, but he feels hot", "My thermometer is broken", "not sure, I can't measure it",
    "mere paas thermometer nahi hai", "ghar mein koi thermometer nahi", "abhi tak nahi mapa ji",
    "saade kol thermometer nai", "asi nai napya",
    "میرے پاس تھرمامیٹر نہیں ہے", "ہم نے ابھی تک نہیں ماپا", "ساڈے کول تھرمامیٹر نئیں اے", "اسیں ہالے نئیں ناپیا جی",
])  # fmt: skip
def test_not_measured_in_a_sentence_the_first_time(tmp_path, typed):
    check = Check(tmp_path).to("temperature_f")
    check.say(typed)
    assert (check.pending, check.sources["temperature_f"]) == ("fever", "not_measured")


@pytest.mark.parametrize(("typed", "kept"), [
    ("no fever, it was 98.6", 98.6), ("We don't have a thermometer but the clinic found 101.2", 101.2),
    ("nahi, 99 tha", 99.0), ("نہیں، بخار 101 ہے", 101.0), ("not measured today, yesterday 38", 100.4),
])  # fmt: skip
def test_a_reading_in_a_sentence_is_still_a_reading(tmp_path, typed, kept):
    check = Check(tmp_path).to("temperature_f")
    check.say(typed)
    assert (check.facts["temperature_f"], check.sources["temperature_f"]) == (kept, "asked_coached")


@pytest.mark.parametrize(
    "typed", ["no, the thermometer says he is fine", "thermometer nahi bata raha", "he has no fever"]
)
def test_other_sentences_are_asked_again(tmp_path, typed):
    check = Check(tmp_path).to("temperature_f")
    check.say(typed)
    assert check.pending == "temperature_f"


def test_staff_see_any_vomiting_just_after_diarrhoea(tmp_path):
    check = Check(tmp_path).to("diarrhoea_duration_days", yes=("diarrhoea",))
    found = staff_cases.case(e, check.store, check.state["assessment_id"])["answered"]
    signs = [s["question"] for s in found]
    assert signs.index("diarrhoea") + 1 == signs.index("diarrhoea_any_vomiting")


def test_the_chart_has_the_temperature_above_the_fever_question():
    drawn = chart.of(DESCRIPTION)
    lines = {(line["source"], line["target"]): line["label"] for line in drawn["edges"]}
    assert ("q:temperature_f", "q:fever") in lines
    opens = [n["sign"] for n in drawn["nodes"] if n.get("gate")]
    assert "fever" in opens
    assert "temperature_f" not in opens
    assert sorted(lines[pair] for pair in lines if pair[0] == "q:fever") == ["no", "yes"]


def test_staff_see_the_temperature_just_before_fever(tmp_path):
    check = Check(tmp_path).to("temperature_f")
    check.say("98.4")
    check.say("yes")
    found = staff_cases.case(e, check.store, check.state["assessment_id"])["answered"]
    signs = [s["question"] for s in found]
    assert signs[0] == "age_months"
    assert signs.index("temperature_f") + 1 == signs.index("fever")


def test_not_sure_is_asked_once_more_with_the_picture(tmp_path):
    check = Check(tmp_path).to("temperature_f")
    out = check.say("not sure")
    assert (check.pending, out[-1].data["image"]) == ("temperature_f", "thermometer.jpg")
    check.say("not sure")
    assert check.pending == "fever"
    assert check.shown("temperature_f")["answer"] == "Not sure"


@pytest.mark.parametrize("unclear", ["she is a bit warm", "150"])
def test_two_unclear_replies_move_on(tmp_path, unclear):
    check = Check(tmp_path).to("temperature_f")
    out = check.say("she is a bit warm")
    assert check.pending == "temperature_f"
    assert out[0].text == "Please send the number on the thermometer, or tap Not measured."
    check.say(unclear)
    assert check.pending == "fever"
    assert check.shown("temperature_f")["answer"] == "Not sure"


def test_go_back_undoes_the_reading_and_its_fever_together(tmp_path):
    check = Check(tmp_path).to("temperature_f")
    check.say("102")
    check.say("go back")
    assert check.pending == "temperature_f"
    assert not {"temperature_f", "fever"} & set(check.facts)
    check.say("98.4")
    assert check.pending == "fever"


def test_go_back_leaves_a_fever_the_family_answered(tmp_path):
    check = Check(tmp_path).to("temperature_f")
    check.say("98.4")
    check.say("yes")
    check.say("go back")
    assert check.pending == "fever"
    assert check.facts["temperature_f"] == 98.4


def test_a_not_measured_taken_back_is_shown_as_that(tmp_path):
    check = Check(tmp_path).to("temperature_f")
    check.say("no")
    check.say("go back")
    check.say("101")
    assert check.shown("temperature_f")["changed_from"] == "Not measured"


@pytest.mark.parametrize("answer", ["yes", "not sure"])
def test_any_vomiting_is_asked_with_diarrhoea(answer):
    facts = WELL | {"diarrhoea": {"yes": True, "not sure": None}[answer]}
    assert next(needed_questions(e, facts))[1] == "diarrhoea_any_vomiting"


def test_any_vomiting_is_not_asked_without_diarrhoea():
    assert next(needed_questions(e, WELL))[1] == "temperature_f"


def test_any_vomiting_never_changes_a_result():
    """Over every made-up child of the rules' snapshot (tools/make_snapshot.py)."""
    from make_snapshot import children

    for name, facts in children(e).items():
        without = {k: v for k, v in facts.items() if k != "diarrhoea_any_vomiting"}
        plain = e.classify(without)
        for said in (True, False, None):
            now = e.classify(without | {"diarrhoea_any_vomiting": said})
            assert (now.colour, now.findings) == (plain.colour, plain.findings), name


def test_the_danger_sign_names_the_last_6_hours():
    for words in (e.signs["vomits_everything"]["question"], json.dumps(e.rules["checkins"], default=str)):
        assert "In the last 6 hours, has" in words
        assert "so that nothing stayed down?" in words


def test_the_cut_off_is_part_of_what_a_check_asks():
    """Changed, it starts a check under way again, as any change to a question does."""
    rules = json.loads(json.dumps(e.rules, default=str))
    before = _questions_version(rules)
    rules["signs"]["temperature_f"]["opens"]["at_least"] = 100.4
    assert _questions_version(rules) != before
