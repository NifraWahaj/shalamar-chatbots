"""A number the question cannot accept is not the same as no number at all.

    uv run pytest tests/features/test_out_of_range.py

A parent who counts 2 breaths a minute, or types 150 °F, has answered: they just answered with
something outside what the question can mean. Telling them "I need a number for that one" leaves
them with nothing to try, because they did send one (Nielsen #9, recognise and recover from
errors). The reply now says what range is expected, and the parse keeps the two cases apart.
"""

from helpers import CH, e

from shalamar.conversation import OUT_OF_RANGE, Conversation, _OutOfRange, parse_answer
from shalamar.paediatric_store import SQLiteStore

BREATHS = e.signs["breaths_per_minute"]
TEMPERATURE = e.signs["temperature_f"]
COUGH_DAYS = e.signs["cough_duration_days"]


def test_the_parse_keeps_the_two_apart(check):
    # The number comes back with the verdict, because which side it fell off decides what is
    # said: above the top is a slip, below the bottom of a breath count is an emergency.
    check("2 breaths a minute is out of range, not unreadable", parse_answer(BREATHS, "2"), (_OutOfRange(2.0), False))
    check("so is 500", parse_answer(BREATHS, "500"), (_OutOfRange(500.0), False))
    check("and the number it could not take is kept", parse_answer(BREATHS, "500")[0].value, 500.0)
    check("a bare sentinel carries none", OUT_OF_RANGE.value, None)
    check("a real count is still a count", parse_answer(BREATHS, "48"), (48.0, True))
    check("no number at all is still no number", parse_answer(BREATHS, "quite fast"), (None, False))
    check("not sure is still not sure", parse_answer(BREATHS, "not sure"), (None, True))
    check("150 °F is out of range", parse_answer(TEMPERATURE, "150"), (_OutOfRange(150.0), False))
    check("no thermometer is still not measured", parse_answer(TEMPERATURE, "no"), (None, True))
    check("300 days of cough is out of range", parse_answer(COUGH_DAYS, "300 days"), (_OutOfRange(300.0), False))


def test_the_range_is_never_quoted_to_a_family(check):
    """The bottom of the breath count is 10. A parent whose child is not breathing types 0, and
    answering that with "I need a number between 10 and 120" argues with the worst news a parent
    can give. Nothing that reaches a family may name the bounds."""
    import yaml

    from shalamar.paths import ROOT

    book = yaml.safe_load((ROOT / "knowledge" / "urdu.yaml").read_text(encoding="utf-8"))
    for english, entry in book["messages"].items():
        if "look right" in english:
            check(f"no bound in {english[:30]!r}", any(str(n) in english for n in (10, 120, 94, 110)), False)
            check("nor in its Urdu", any(str(n) in entry["text"] for n in (10, 120, 94, 110)), False)


def _to_breath_count(conv, who):
    """A real conversation, played until the breath count is the question being asked."""
    conv.greeting(CH, who)
    conv.handle(CH, who, "my child is unwell")
    conv.handle(CH, who, "Sara")
    out = conv.handle(CH, who, "3 years")
    if conv.store.get_conversation(CH, who)["stage"] == "opening":
        out = conv.handle(CH, who, "she is unwell")
    if conv.store.get_conversation(CH, who)["stage"] == "harm_check":
        out = conv.handle(CH, who, "no")  # not swallowed anything harmful, not hurt
    for _ in range(40):
        state = conv.store.get_conversation(CH, who)
        if state.get("pending") == "breaths_per_minute":
            return out
        sign = state.get("pending")
        assert sign, f"the breath count was never reached (stage {state['stage']})"
        spec = e.signs[sign]
        if spec["type"] == "number":
            lo, _hi = spec.get("range", (0, 10))
            reply = str(int(lo) + 2)  # inside the range, whatever this question takes
        elif sign == "cough_or_difficult_breathing":
            reply = "yes"  # the only yes, so that the breathing questions are asked at all
        else:
            reply = "yes" if spec.get("polarity", "yes") != "yes" else "no"
        out = conv.handle(CH, who, reply)
    raise AssertionError("the breath count was never reached")


def test_too_few_breaths_is_an_emergency(check, tmp_path):
    """The case that decided this. A count of 0 means the child is not breathing.

    It used to be answered with "That does not look right for this question.
    Please check and send it again" - which argues with the worst news a parent can give and
    costs minutes. It is now the same emergency, in the same words, as writing "not breathing".

    The threshold is ASSUMED, not IMNCI: IMNCI gives no lower limit for 2-59 months, because it
    counts fast breathing, not slow. It sits at the bottom of the range the question already
    took, so nothing a parent could answer normally changed, and it errs towards sending the
    child in.
    """
    store = SQLiteStore(tmp_path / "t.db")
    conv = Conversation(e, store, require_enrolment=False)
    _to_breath_count(conv, "z")
    out = conv.handle(CH, "z", "0")

    check("the parse keeps the 0", parse_answer(BREATHS, "0"), (_OutOfRange(0.0), False))
    check("0 is not counted again first - there is nothing to recount", len(out), 1)
    check("the family is given the result, not another question", out[-1].kind, "result")
    # The result carries its words in `data`, not in `text`.
    said = out[-1].data
    check("and it is the emergency one", said["colour"], "pink")
    check("told to call 1122", "1122" in " ".join(said["todo"]), True)
    check("without a why: families are not told", said["why"], None)
    check(
        "in the same words as writing 'not breathing'",
        said["action"],
        conv._emergency("not breathing")[-1].data["action"],
    )
    check("no range is quoted at them", any(n in said["action"] for n in ("10", "120")), False)
    check("the check is over, not left hanging", store.get_conversation(CH, "z"), None)
    check(
        "staff can see why",
        [a for a in store.audit_between(None, None) if a["action"] == "too_few_breaths"] != [],
        True,
    )


def test_between_one_and_nine_is_counted_again_first(check, tmp_path):
    """The commonest mistake is timing fifteen seconds and forgetting to multiply: a child
    breathing a normal 40 reads as 10 over a quarter of a minute, and one breathing 24 reads
    as 6. So a first answer of 6 is far more likely a short count than a dying child, and the
    parent is asked to count a full minute before anything is concluded."""
    store = SQLiteStore(tmp_path / "r.db")
    conv = Conversation(e, store, require_enrolment=False)
    _to_breath_count(conv, "r")

    out = conv.handle(CH, "r", "6")
    check("not the result yet", out[-1].kind, "question")
    check("they are told how to count", "full minute" in out[0].text, True)
    check("and the check is still running", store.get_conversation(CH, "r") is not None, True)

    # Counted properly this time: an ordinary answer, no emergency.
    out = conv.handle(CH, "r", "44")
    aid = store.get_conversation(CH, "r")["assessment_id"]
    check("a real count is taken normally", conv._facts(aid).get("breaths_per_minute"), 44.0)


def test_still_under_ten_after_counting_again_is_an_emergency(check, tmp_path):
    """Once the parent has been told to count a full minute and still reports under ten, the
    short-count explanation is gone."""
    store = SQLiteStore(tmp_path / "r2.db")
    conv = Conversation(e, store, require_enrolment=False)
    _to_breath_count(conv, "r2")
    conv.handle(CH, "r2", "6")
    out = conv.handle(CH, "r2", "5")
    check("the second one ends it", out[-1].kind, "result")
    check("as an emergency", out[-1].data["colour"], "pink")
    check("the check is over", store.get_conversation(CH, "r2"), None)


def test_a_count_above_the_range_is_still_asked_about_again(check, tmp_path):
    """The other side is unchanged: 500 is a slip of the thumb, not a dying child."""
    conv = Conversation(e, SQLiteStore(tmp_path / "t.db"), require_enrolment=False)
    _to_breath_count(conv, "a")
    out = conv.handle(CH, "a", "500")

    check(
        "they are told the answer does not fit, not that a number is needed",
        out[0].text,
        "That does not look right for this question. Please check and send it again, or say you are not sure.",
    )
    check("and the question comes again", out[-1].kind, "question")
    aid = conv.store.get_conversation(CH, "a")["assessment_id"]
    check("nothing out of range was recorded", conv._facts(aid).get("breaths_per_minute"), None)
    check(
        "the question is still the one being asked",
        conv.store.get_conversation(CH, "a")["pending"],
        "breaths_per_minute",
    )

    out = conv.handle(CH, "a", "48")
    check("a plausible count is accepted", conv._facts(aid).get("breaths_per_minute"), 48.0)


def test_words_instead_of_a_number_are_unchanged(check, tmp_path):
    conv = Conversation(e, SQLiteStore(tmp_path / "t.db"), require_enrolment=False)
    _to_breath_count(conv, "b")
    out = conv.handle(CH, "b", "it was going up and down")
    check(
        "no number at all still asks for a number",
        out[0].text,
        "Sorry, I need a number for that one - or just say you are not sure.",
    )


def test_an_urdu_family_is_told_in_urdu(check):
    """Every Urdu line is agreed before a family sees it. This one is agreed, so an
    Urdu family now gets it in Urdu rather than the English sentence."""
    import yaml

    from shalamar import urdu
    from shalamar.paths import ROOT

    book = yaml.safe_load((ROOT / "knowledge" / "urdu.yaml").read_text(encoding="utf-8"))
    english = "That does not look right for this question. Please check and send it again, or say you are not sure."
    check("it is in the book", english in book["messages"], True)
    check("and agreed", book["messages"][english]["agreed"], True)
    check(
        "so an Urdu family hears it in Urdu",
        urdu.say(english, "ur"),
        "یہ اس سوال کے لیے ٹھیک نہیں لگتا۔ دوبارہ دیکھ کر بھیج دیں، یا بتا دیں کہ آپ کو پتہ نہیں۔",
    )
    check("an English family is unchanged", urdu.say(english, "en"), english)
