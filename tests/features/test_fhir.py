"""A finished check can be exported as a FHIR R4 Bundle (src/shalamar/fhir.py).

    uv run pytest tests/features/test_fhir.py

A child with cough and 55 breaths a minute is played through the real conversation,
then exported. The Bundle must hold the child, the check, the answers (the breathing
rate with its LOINC code and unit), the classification (provisional), the result, a
readable summary and where it came from, with every reference pointing at an entry in
the same Bundle and no phone number anywhere in it.

After the check a doctor records their own triage and findings, prescribes a medicine and
the family answers a check-in: all three are in the next export, with the parent's own
words. Exporting twice gives the same ids (only the Bundle's is new).
"""

import base64
import json
import uuid
from datetime import UTC, date, datetime, timedelta

from shalamar import accounts, fhir, medicine
from shalamar.conversation import Conversation
from shalamar.engine import Engine
from shalamar.store import SQLiteStore

CH, PHONE = "whatsapp", "923000008888"


def play(conv, store) -> str:
    """Cough, 55 breaths a minute, every other sign no: seen today for fast breathing."""
    conv.greeting(CH, PHONE)
    conv.handle(CH, PHONE, "yes")
    conv.handle(CH, PHONE, "he has a cough")
    for _ in range(60):
        c = store.get_conversation(CH, PHONE)
        done = store.db.execute("SELECT 1 FROM assessment WHERE completed_at IS NOT NULL").fetchone()
        if done or not c:
            break
        if c["stage"] != "asking":  # the vaccine question just before the result
            conv.handle(CH, PHONE, "yes")
            continue
        sign = c["pending"]
        if sign == "cough_or_difficult_breathing":
            conv.handle(CH, PHONE, "yes")
        elif sign == "breaths_per_minute":
            conv.handle(CH, PHONE, "55")
        elif sign and conv.engine.signs.get(sign, {}).get("type") == "number":
            conv.handle(CH, PHONE, "3")
        elif sign and conv.engine.signs.get(sign, {}).get("polarity") == "no":
            conv.handle(CH, PHONE, "yes")  # "drinking normally?" yes = the sign is absent
        else:
            conv.handle(CH, PHONE, "no")
    return store.db.execute("SELECT id FROM assessment ORDER BY started_at DESC LIMIT 1").fetchone()["id"]


def test_fhir(check, tmp_path):

    tmp = tmp_path / "fhir.db"
    store = SQLiteStore(tmp)
    e = Engine()
    conv = Conversation(e, store, require_enrolment=False)
    home = store.household_for("phone", PHONE)
    store.register_child(home, "Bilal", dob="2025-12-01", emr_id="MR-12345")
    aid = play(conv, store)

    b = fhir.bundle(e, store, aid)
    check("an unknown check gives nothing", fhir.bundle(e, store, "nope"), None)
    check("a Bundle of type collection", (b["resourceType"], b["type"]), ("Bundle", "collection"))
    res = [x["resource"] for x in b["entry"]]
    kinds = {x["resourceType"] for x in res}
    check(
        "holds the child, the check, answers, classification, summary and source",
        {"Patient", "Encounter", "Observation", "Condition", "DocumentReference", "Provenance"} <= kinds,
        True,
    )

    patient = next(x for x in res if x["resourceType"] == "Patient")
    bilal = store.children(home)[0]
    ident = {i["system"]: i["value"] for i in patient["identifier"]}
    check(
        "the child's name, date of birth, id and MR number",
        (patient["name"][0]["text"], patient["birthDate"], ident[fhir.CHILD_SYSTEM], ident[fhir.MR_SYSTEM]),
        ("Bilal", "2025-12-01", bilal.id, "MR-12345"),
    )
    check("the Patient's id is the child's id", patient["id"], str(uuid.UUID(hex=bilal.id)))
    enc = next(x for x in res if x["resourceType"] == "Encounter")
    check(
        "the Encounter's id is the check's", (enc["id"], enc["identifier"][0]["value"]), (str(uuid.UUID(hex=aid)), aid)
    )
    check("with the parent's own words", "cough" in enc["reasonCode"][0]["text"], True)

    rate = [
        x
        for x in res
        if x["resourceType"] == "Observation" and any(c.get("code") == "9279-1" for c in x["code"].get("coding", []))
    ]
    check(
        "the breathing rate with its LOINC code, value and unit",
        (
            len(rate),
            rate[0]["valueQuantity"]["value"] if rate else None,
            rate[0]["valueQuantity"]["code"] if rate else None,
        ),
        (1, 55, "/min"),
    )

    cond = [x for x in res if x["resourceType"] == "Condition"]
    check(
        "the classification is PNEUMONIA, provisional",
        [(c["code"]["coding"][0]["code"], c["verificationStatus"]["coding"][0]["code"]) for c in cond],
        [("PNEUMONIA", "provisional")],
    )

    byurl = {x["fullUrl"]: x["resource"] for x in b["entry"]}
    cited = {byurl[d["reference"]]["code"]["text"] for d in cond[0]["evidence"][0]["detail"]} if cond else set()
    check(
        "the classification cites the answers its rule used (breathing rate), not every answer",
        ("Respiratory rate" in cited, any("ear" in t.lower() for t in cited)),
        (True, False),
    )

    result = [x for x in res if x["resourceType"] == "Observation" and x.get("valueCodeableConcept")]
    check("the result is seen today", result[0]["valueCodeableConcept"]["coding"][0]["code"], "seen-today")

    doc = next(x for x in res if x["resourceType"] == "DocumentReference")

    text = base64.b64decode(doc["content"][0]["attachment"]["data"]).decode()
    check(
        "the summary is readable and says it is not a diagnosis",
        ("Should be seen at Shalamar OPD today" in text, "Not a diagnosis" in text),
        (True, True),
    )

    prov = next(x for x in res if x["resourceType"] == "Provenance")
    check("the chatbot is the author", prov["agent"][0]["type"]["coding"][0]["code"], "author")

    ids = {x["fullUrl"] for x in b["entry"]}
    refs = set()

    def walk(o):
        if isinstance(o, dict):
            if "reference" in o:
                refs.add(o["reference"])
            for v in o.values():
                walk(v)
        elif isinstance(o, list):
            for v in o:
                walk(v)

    walk(res)
    check("every reference points at an entry in the Bundle", refs - ids, set())
    check("no phone number anywhere", PHONE in json.dumps(b), False)

    # ---- afterwards: the doctor, a medicine, a check-in -------------------------------------
    again = fhir.bundle(e, store, aid)
    check(
        "exported again: the same ids, a new Bundle id",
        ([x["fullUrl"] for x in again["entry"]] == [x["fullUrl"] for x in b["entry"]], again["id"] != b["id"]),
        (True, True),
    )
    store.set_doctor_review(aid, "yellow", "Fast breathing 54/min, mild chest indrawing.", "Dr. Hina")
    boss = {"id": "x", "username": "boss", "name": "Boss"}
    doctor = accounts.create(
        store, boss, "dr.hina", "Dr Hina", ["doctor"], "a long password 1", job_title="medical_officer"
    )
    start = (date.today() + timedelta(days=1)).isoformat()
    form = {
        "medicine": "Amoxicillin syrup",
        "strength": "250 mg / 5 ml",
        "dose": "5 ml",
        "per_day": 2,
        "times": ["08:00", "20:00"],
        "food": "after",
        "days": 5,
        "start_date": start,
        "reminder": "both",
        "prescribed_by": "Dr. Khan (SR)",
    }
    assert "error" not in medicine.start(store, e, doctor["staff"], aid, form)
    ci = store.add_checkin(
        aid,
        CH,
        PHONE,
        bilal.id,
        datetime.now(UTC).isoformat(),
        [{"key": "breathing_slower", "text": "Is {name} breathing slower than before?", "improved_if": "yes"}],
    )
    store.update_checkin(
        ci,
        status="answered",
        answers={"breathing_slower": True},
        outcome="green",
        answered_at=datetime.now(UTC).isoformat(),
    )
    later = [x["resource"] for x in fhir.bundle(e, store, aid)["entry"]]
    obs = [x for x in later if x["resourceType"] == "Observation"]
    doc = next(x for x in obs if x["code"]["coding"][0]["code"] == "doctor-urgency")
    check(
        "the doctor's triage and findings, by name",
        (doc["valueCodeableConcept"]["coding"][0]["code"], doc["note"][0]["text"][:14], doc["performer"][0]["display"]),
        ("seen-today", "Fast breathing", "Dr. Hina"),
    )
    follow = next(x for x in obs if x["code"]["coding"][0]["code"] == "check-in")
    check(
        "the check-in: its outcome and each answer, the child's name filled in",
        (
            follow["valueCodeableConcept"]["coding"][0]["code"],
            follow["component"][0]["code"]["text"],
            follow["component"][0]["valueBoolean"],
        ),
        ("home-care", "Is Bilal breathing slower than before?", True),
    )
    med = next(x for x in later if x["resourceType"] == "MedicationRequest")
    check(
        "the medicine: name, how often, for how long, who prescribed it",
        (
            med["medicationCodeableConcept"]["text"],
            med["dosageInstruction"][0]["timing"]["repeat"]["count"],
            med["requester"]["display"],
            med["status"],
        ),
        ("Amoxicillin syrup 250 mg / 5 ml", 10, "Dr. Khan (SR)", "active"),
    )
    summary = base64.b64decode(
        next(x for x in later if x["resourceType"] == "DocumentReference")["content"][0]["attachment"]["data"]
    ).decode()
    check(
        "the summary has the doctor's findings and the medicine",
        ("Doctor's findings: Fast breathing" in summary, "Medicine: Amoxicillin syrup" in summary),
        (True, True),
    )
