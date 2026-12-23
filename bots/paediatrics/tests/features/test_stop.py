"""Staff can stop the assistant for a family from the admin view.

    uv run pytest tests/features/test_stop.py

Stopped means: the family's messages are kept, and each one only gets the polite
"not available" notice (every time,
because silence looks like a broken chatbot), with one exception - an emergency is
always answered, because silencing the assistant must not remove its safety net.
They are told once that it is available again.
"""

from helpers import paediatric_case

from shalamar import staff_actions
from shalamar_paediatrics import admin
from shalamar_paediatrics.conversation import Conversation
from shalamar_paediatrics.engine import Engine
from shalamar_paediatrics.store import SQLiteStore

CH, PHONE = "whatsapp", "923000007777"


def test_stop(check, tmp_path):

    tmp = tmp_path / "stop.db"
    store = SQLiteStore(tmp)
    e = Engine()
    conv = Conversation(e, store, require_enrolment=False)
    home = store.household_for("phone", PHONE)
    store.register_child(home, "Sana", dob="2024-01-01")

    conv.greeting(CH, PHONE)
    conv.handle(CH, PHONE, "yes")
    conv.handle(CH, PHONE, "she has fever")
    aid = store.get_conversation(CH, PHONE)["assessment_id"]

    rules = e.rules["availability"]
    out = staff_actions.stop(store, *paediatric_case(store, aid), "come_today")
    check("stop with a message succeeds", out.get("ok"), True)
    queued = store.take_outbox(CH, PHONE)
    check(
        "the family is told it is not available, then the staff message",
        [q["text"] for q in queued],
        [rules["stopped"], "Please bring your child to Shalamar to be seen today."],
    )
    check("and only once", store.take_outbox(CH, PHONE), [])
    chat = store.messages(aid)
    check(
        "the notice shows as the chatbot's, the message as staff's",
        [m["kind"] for m in chat[-2:]],
        ["note", "staff"],
    )
    check("the list shows it stopped", bool(admin.conversations(store, engine=e)[0]["stopped_at"]), True)

    reply = conv.handle(CH, PHONE, "no")
    check("while stopped, each message gets the notice again", [x.text for x in reply], [rules["stopped"]])
    check("and what the parent sent is kept", store.messages(aid)[-2]["text"], "no")
    check("a new greeting is not sent either", conv.greeting(CH, PHONE), [])

    reply = conv.handle(CH, PHONE, "she is not breathing")
    check("an emergency is still answered", bool(reply) and reply[0].data.get("emergency"), True)

    check("the list counts messages since the stop", admin.conversations(store, engine=e)[0]["since_stop"] >= 2, True)
    check(
        "a message can be sent after stopping",
        staff_actions.send(store, *paediatric_case(store, aid), "call_us").get("ok"),
        True,
    )
    check("sending resets the count", admin.conversations(store, engine=e)[0]["since_stop"], 0)
    conv.handle(CH, PHONE, "hello?")
    conv.handle(CH, PHONE, "anyone?")
    check("then counts only what came after it", admin.conversations(store, engine=e)[0]["since_stop"], 2)
    check("and it is queued once", len(store.take_outbox(CH, PHONE)), 1)

    # Another number of the same family, writing while stopped: told too, each time.
    OTHER = "923000007778"
    store.link_phone(OTHER, store.household_for("phone", PHONE), "Father")
    first, again = conv.handle(CH, OTHER, "hello"), conv.handle(CH, OTHER, "hello?")
    check(
        "the family's other number is told every time it writes",
        ([x.text for x in first], [x.text for x in again]),
        ([rules["stopped"]], [rules["stopped"]]),
    )

    staff_actions.resume(store, *paediatric_case(store, aid))
    back = [q["text"] for q in store.take_outbox(CH)]
    check("resuming tells each number that was told, once, that it is available again", back, [rules["resumed"]] * 2)
    reply = conv.handle(CH, PHONE, "no")
    check("after resuming, it replies again", len(reply) > 0, True)

    check(
        "stopping with no other message still tells the family it is not available",
        (
            staff_actions.stop(store, *paediatric_case(store, aid), None).get("sent"),
            [q["text"] for q in store.take_outbox(CH)],
        ),
        (None, [rules["stopped"]]),
    )
    staff_actions.resume(store, *paediatric_case(store, aid))
    store.take_outbox(CH)
    check(
        "an unknown message is refused",
        "error" in staff_actions.stop(store, *paediatric_case(store, aid), "made_up"),
        True,
    )
