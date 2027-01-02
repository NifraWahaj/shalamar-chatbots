"""\"Not sure\" on a sign that would make it an emergency ends the check at once with the emergency result,
not after every remaining question (about three minutes later in a live test); "yes" already ended it at once.

    uv run pytest tests/features/test_unsure_danger_sign.py
"""

from helpers import born

from shalamar_paediatrics.conversation.flow import Conversation
from shalamar_paediatrics.rules.engine import Engine
from shalamar_paediatrics.store import SQLiteStore

CH, MUM = "whatsapp", "923000007001"


def test_not_sure_about_stridor_is_asked_again_with_the_clip_then_an_emergency(check, tmp_path):
    store = SQLiteStore(tmp_path / "stridor.db")
    conv = Conversation(Engine(), store, require_enrolment=False)
    store.register_child(store.household_for("phone", MUM), "Ali", dob=born(33))
    conv.greeting(CH, MUM)
    conv.handle(CH, MUM, "yes")
    conv.handle(CH, MUM, "he has a cough")
    for _ in range(12):
        pending = store.get_conversation(CH, MUM)["pending"]
        if pending == "stridor":
            break
        conv.handle(CH, MUM, "yes" if pending in ("unable_to_drink", "cough_or_difficult_breathing") else "no")
    first = conv.handle(CH, MUM, "not sure")
    check("the first time, asked again with the clip", [r for r in first if r.kind == "result"], [])
    check("still on the same question", store.get_conversation(CH, MUM)["pending"], "stridor")
    second = conv.handle(CH, MUM, "not sure")
    check("still not sure: an emergency", [r.data.get("colour") for r in second if r.kind == "result"], ["pink"])
    check("at once, with no further question", store.get_conversation(CH, MUM)["stage"], "done")


def test_not_sure_on_a_fit_is_an_emergency_at_once(check, tmp_path):
    store = SQLiteStore(tmp_path / "unsure.db")
    conv = Conversation(Engine(), store, require_enrolment=False)
    store.register_child(store.household_for("phone", MUM), "Ali", dob=born(33))
    conv.greeting(CH, MUM)
    conv.handle(CH, MUM, "yes")
    conv.handle(CH, MUM, "he has a cough")
    out = []
    for _ in range(10):
        pending = store.get_conversation(CH, MUM)["pending"]
        if pending == "convulsions":
            out = conv.handle(CH, MUM, "not sure")
            break
        conv.handle(CH, MUM, "yes" if pending == "unable_to_drink" else "no")  # "able to drink?" yes
    results = [r for r in out if r.kind == "result"]
    check(
        "the emergency result comes straight after the unsure answer", [r.data.get("colour") for r in results], ["pink"]
    )
    check("and the check has ended: no further question", store.get_conversation(CH, MUM)["stage"], "done")
