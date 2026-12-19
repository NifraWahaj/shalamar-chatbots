"""\"Not sure\" on a danger sign ends the check at once with the emergency result,
not after every remaining question (about three minutes later in a live test); "yes" already ended it at once.

    uv run pytest tests/features/test_unsure_danger_sign.py
"""

from shalamar.conversation import Conversation
from shalamar.engine import Engine
from shalamar.store import SQLiteStore

CH, MUM = "whatsapp", "923000007001"


def test_not_sure_on_a_fit_is_an_emergency_at_once(check, tmp_path):
    store = SQLiteStore(tmp_path / "unsure.db")
    conv = Conversation(Engine(), store, require_enrolment=False)
    store.register_child(store.household_for("phone", MUM), "Ali", dob="2024-04-01")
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
