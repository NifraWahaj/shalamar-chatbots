"""A parent must always be able to get out of a set of questions.

Testing on a handset found the opposite: once a question was pending,
anything the parser did not understand simply re-asked it, so "start
again", "hello" and "stop" all looped forever. A parent with a sick
child who feels trapped stops using the tool, and we never find out.
"""

from datetime import UTC

from shalamar import urdu
from shalamar_paediatrics.answers import RESUME_OPTIONS, _resume_choice
from shalamar_paediatrics.conversation import Conversation, _wants_restart
from shalamar_paediatrics.engine import Engine
from shalamar_paediatrics.store import SQLiteStore

CH = "web"


def texts(replies):
    return " ".join((r.text or "") for r in replies).lower()


def test_restart(check, tmp_path):
    conv = Conversation(Engine(), SQLiteStore(tmp_path / "restart.db"), require_enrolment=False)

    who = "u1"
    conv.greeting(CH, who)
    conv.handle(CH, who, "my son has a cough")
    conv.handle(CH, who, "Ali")
    conv.handle(CH, who, "8 months")  # now mid-assessment, question pending

    state = conv.store.get_conversation(CH, who)
    check("mid-assessment before restart", state["stage"], "asking")

    out = conv.handle(CH, who, "start again")
    check("restart is acknowledged", "starting again" in texts(out), True)
    # Back to the start of the conversation - which, for a family whose
    # child is already on the record, means being asked who it is about
    # rather than being asked for a name again.
    check("restart offers the known child", any(x.kind == "choice" for x in out), True)
    state = conv.store.get_conversation(CH, who)
    check("no question left pending", state["pending"], None)
    check(
        "the unfinished assessment is closed as left unfinished",
        [r["state"] for r in conv.store.db.execute("SELECT state FROM assessment ORDER BY started_at")],
        ["abandoned"],
    )

    # The child stays on the record: restarting abandons an assessment,
    # it does not delete a family.
    household = conv.store.household_for(CH, who)
    check("child is still known", len(conv.store.children(household)), 1)

    # Phrases that must NOT restart, or the assistant becomes unusable.
    for phrase in [
        "hi",
        "hello",
        "yes",
        "no",
        "not sure",
        "should i stop giving her medicine",
        "she cannot stop coughing",
    ]:
        check(f"{phrase!r} does not restart", _wants_restart(phrase), False)

    for phrase in ["start again", "STOP", "Cancel", "reset", "never mind", "dobara"]:
        check(f"{phrase!r} restarts", _wants_restart(phrase), True)

    # A restart before anything has begun should not crash.
    conv.handle(CH, "u2", "stop")
    check("restart with no conversation is harmless", True, True)


def test_resume_after_a_long_gap(check, tmp_path):
    """After a long gap the parent is ASKED, not told.

    The previous version expired a part-finished assessment on a fixed
    interval. The design is to let the parent
    decide: they know whether it is the same illness and we do not.
    """
    from datetime import datetime, timedelta

    conv = Conversation(Engine(), SQLiteStore(tmp_path / "resume.db"), require_enrolment=False)

    def age(who, hours):
        old = (datetime.now(UTC) - timedelta(hours=hours)).isoformat(timespec="seconds")
        conv.store.db.execute("UPDATE conversation SET updated_at=? WHERE sender_id=?", (old, who))
        conv.store.db.commit()

    def start(who):
        conv.greeting(CH, who)
        conv.handle(CH, who, "my son has a cough")
        conv.handle(CH, who, "Ali")
        conv.handle(CH, who, "8 months")
        return conv.store.get_conversation(CH, who)["assessment_id"]

    # --- a short gap is not queried at all ---
    first = start("r0")
    age("r0", 1)
    out = conv.handle(CH, "r0", "no")
    check("a short gap is not queried", "already under way" in texts(out), False)

    # --- a long gap asks, and asking changes nothing yet ---
    first = start("r1")
    age("r1", 48)
    out = conv.handle(CH, "r1", "no")
    check("a long gap asks", "already under way" in texts(out), True)
    check("it offers two options", [o["id"] for o in out[-1].data["options"]], ["continue", "fresh"])
    st = conv.store.get_conversation(CH, "r1")
    check("the assessment is untouched while asking", st["assessment_id"], first)
    check("what it was doing is remembered", st["paused_stage"], "asking")

    # --- carrying on keeps the same assessment and re-asks the question ---
    out = conv.handle(CH, "r1", "carry on")
    st = conv.store.get_conversation(CH, "r1")
    check("carrying on keeps the assessment", st["assessment_id"], first)
    check("carrying on restores the stage", st["stage"], "asking")
    check("carrying on clears the marker", st["paused_stage"], None)
    check("carrying on re-asks the question", any(x.kind == "question" for x in out), True)

    # --- starting again opens a new assessment, keeps the family ---
    second = start("r2")
    age("r2", 48)
    conv.handle(CH, "r2", "no")
    conv.handle(CH, "r2", "start again")
    st = conv.store.get_conversation(CH, "r2")
    check("starting again drops the old assessment", st is None or st.get("assessment_id") != second, True)
    check("starting again keeps the child", len(conv.store.children(conv.store.household_for(CH, "r2"))), 1)

    # --- the old answers survive either way ---
    kept = conv.store.db.execute("SELECT COUNT(*) c FROM fact WHERE assessment_id=?", (second,)).fetchone()
    check("the abandoned answers stay on the record", kept["c"] > 0, True)
    check(
        "and the old one is closed as left unfinished, not shown as in progress for good",
        conv.store.db.execute("SELECT state FROM assessment WHERE id=?", (second,)).fetchone()["state"],
        "abandoned",
    )

    # --- an unparsable reply re-offers rather than guessing ---
    start("r3")
    age("r3", 48)
    conv.handle(CH, "r3", "no")
    out = conv.handle(CH, "r3", "what?")
    check("an unclear answer re-offers the choice", any(x.kind == "choice" for x in out), True)

    # --- a finished assessment is never queried ---
    check(
        "a finished conversation is not stale",
        conv._long_gap({"stage": "done", "updated_at": "2020-01-01T00:00:00+00:00"}),
        False,
    )


def test_carrying_on_asks_the_question_of_the_step_they_left(check, tmp_path):
    """Before the medical questions too. The step they left was given the first medical question, and
    their answer to it was read as something else."""
    store = SQLiteStore(tmp_path / "steps.db")
    conv = Conversation(Engine(), store, require_enrolment=False)

    def left(who, *said, children=("Sana",)):
        for name in children:
            store.register_child(store.household_for(CH, who), name, dob="2024-01-01")
        conv.greeting(CH, who)
        for words in said:
            conv.handle(CH, who, words)
        before = store.get_conversation(CH, who)
        store.db.execute("UPDATE conversation SET updated_at='2026-01-01T00:00:00+00:00' WHERE sender_id=?", (who,))
        store.db.commit()
        conv.handle(CH, who, "hello")
        out = conv.handle(CH, who, "carry on")
        after = store.get_conversation(CH, who)
        kept = [after[k] == before[k] for k in ("stage", "pending", "child_id", "assessment_id")]
        return out[-1].text, all(kept)

    check("which child: asked again", left("s1", children=("Sana", "Ali")), ("Who is this about?", True))
    asked, same = left("s2")
    check("the one child: asked again", (asked.startswith("Is this about Sana"), same), (True, True))
    check(
        "what is wrong: asked again",
        left("s3", "yes"),
        ("What has brought you here about Sana today?", True),
    )
    conv.handle(CH, "s3", "she has a cough")
    check("and their answer is the description", store.get_conversation(CH, "s3")["stage"], "asking")
    asked, same = left("s4", "yes", "she is unwell", "she is unwell")
    check("something harmful: asked again", (asked.startswith("Before the questions"), same), (True, True))


def test_the_buttons_words_typed_in_urdu(check):
    """What is on each button is understood when a family types it instead."""
    for option in RESUME_OPTIONS:
        said = urdu.say(option["label"], "ur")
        check(f"{option['label']}: typed", _resume_choice(said), option["id"])
        check(f"{option['label']}: with a full stop", _resume_choice(f"{said}۔"), option["id"])
