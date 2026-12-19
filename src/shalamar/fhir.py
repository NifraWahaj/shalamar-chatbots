"""
One triage check as a FHIR R4 Bundle, so another system (an EMR, or the Sehat app)
can read it in the standard health-records format.

    from shalamar.fhir import bundle
    bundle(engine, store, assessment_id)   ->  dict (JSON-ready)

What goes in, and why each piece:

  Patient            the child: name, date of birth, the chatbot's id for the child and the
                     Shalamar MR numbers when known
  RelatedPerson      who answered on WhatsApp (mother, father, guardian), linked to the
                     child; the phone number is left out on purpose
  Encounter          the check itself: a virtual (WhatsApp) visit, its start and end, and
                     the parent's own words for what is wrong (the presenting complaint)
  Observation        - the result (emergency / seen today / home care)
                     - every answer the decision rested on: yes / no / not sure, or a number;
                       breathing rate and temperature carry their LOINC codes
  Condition          each IMNCI classification reached (for example PNEUMONIA), marked
                     provisional: no clinician has confirmed it
  Observation        the doctor's own triage and findings, when a doctor recorded them
  Observation        each check-in answered afterwards: the answers and the outcome
  MedicationRequest  each medicine the doctor prescribed for this check, with its dose
  DocumentReference  a plain-text summary a person can read
  Provenance         who produced all of it: the chatbot (rules decide; the language
                     model only reads), with the parent as the informant

The shapes follow what the Sehat app exports (lab Observations with derivedFrom,
Provenance with author and informant, a record-source tag), so a check written there
looks like the rest of a child's record. Nothing is sent anywhere: this only builds
the document. Entries refer to each other by urn:uuid, so the same Bundle can later be
posted as a transaction.

Ids are fixed, so exporting the same check twice gives the same ids and a receiving
system can tell it already has it: the Patient's id is the chatbot's id for the child,
the Encounter's the check's, and every other entry's is derived from the check's id.
Only the Bundle itself gets a new id each time. docs/installation-guide.md explains the
export in plain words.
"""

from __future__ import annotations

import base64
import json
import uuid
from datetime import UTC, datetime
from typing import Any

from shalamar import medicine

# Our own code systems, for things no standard terminology covers. A receiving
# system shows the display text; the system URL says the codes are ours.
SYS = "https://sihs.org.pk/fhir/paediatric-triage"
CS_TIER = f"{SYS}/CodeSystem/triage-tier"
CS_CLASS = f"{SYS}/CodeSystem/imnci-classification"
CS_SIGN = f"{SYS}/CodeSystem/imnci-sign"
CS_SOURCE = f"{SYS}/CodeSystem/answer-source"
TAG_SOURCE = "urn:shalamar:fhir:record-source"  # as Sehat tags where a record came from
MR_SYSTEM = f"{SYS}/NamingSystem/shalamar-mr"  # placeholder until Shalamar names its MR system

TIER = {
    "pink": ("emergency", "Go to Shalamar emergency now"),
    "yellow": ("seen-today", "Should be seen at Shalamar OPD today"),
    "green": ("home-care", "Can be cared for at home"),
}

# Standard codes for the measured signs (LOINC); everything else is coded in CS_SIGN.
LOINC = {
    "breaths_per_minute": ("9279-1", "Respiratory rate", "/min", "/min"),
    "temperature_f": ("8310-5", "Body temperature", "[degF]", "°F"),
}
DAYS = {"cough_duration_days", "diarrhoea_duration_days", "fever_duration_days", "ear_discharge_days"}

SOURCE = {
    "asked_parent": "Parent answered the question",
    "asked_coached": "Parent checked this themselves, following instructions",
    "extracted": "Read from the parent's own words (quoted)",
    "carried": "Carried from an earlier check",
}

MED_STATUS = {"active": "active", "stopped": "stopped", "finished": "completed", "completed": "completed"}

RELATION = {"mother": ("MTH", "mother"), "father": ("FTH", "father"), "guardian": ("GUARD", "guardian")}
V3_ROLE = "http://terminology.hl7.org/CodeSystem/v3-RoleCode"


def _ref(kind: str, rid: str) -> dict:
    return {"reference": f"urn:uuid:{rid}", "type": kind}


_NS = uuid.uuid5(uuid.NAMESPACE_URL, SYS)
CHILD_SYSTEM = f"{SYS}/NamingSystem/child"
CHECK_SYSTEM = f"{SYS}/NamingSystem/check"


def _id(*key: str) -> str:
    """The same id for the same thing every time it is exported."""
    return str(uuid.uuid5(_NS, "/".join(key)))


def _db_id(hex_id: str, *fallback: str) -> str:
    """A database id (32 hex characters) as a uuid: the same value, written the FHIR way."""
    try:
        return str(uuid.UUID(hex=hex_id))
    except ValueError:
        return _id(*fallback, hex_id)


def _when(text: str | None) -> str | None:
    """An ISO time as FHIR wants it (with a zone)."""
    if not text:
        return None
    try:
        t = datetime.fromisoformat(text.replace("Z", "+00:00"))
    except ValueError:
        return None
    return (t if t.tzinfo else t.replace(tzinfo=UTC)).isoformat(timespec="seconds")


def _value(raw: str):
    try:
        return json.loads(raw)
    except (TypeError, ValueError):
        return raw


def _signs_of(engine, cond, out=None) -> set:
    """The signs a rule's condition depends on, through derived signs (fast breathing -> breath count)."""
    out = set() if out is None else out
    if isinstance(cond, str):
        if cond in engine.derived:
            spec = engine.derived[cond]
            if "from" in spec:
                out.add(spec["from"])
            _signs_of(engine, {k: v for k, v in spec.items() if k != "from"}, out)
        else:
            out.add(cond)
    elif isinstance(cond, list):
        for c in cond:
            _signs_of(engine, c, out)
    elif isinstance(cond, dict):
        for k, v in cond.items():
            if k in ("is", "ref") or k in ("any_of", "all_of", "of", "not"):
                _signs_of(engine, v, out)
            elif k in ("gt", "gte", "lt", "lte") and isinstance(v, list):
                out.add(v[0])
    return out


def _rule(engine, name: str):
    for m in engine.modules:
        for c in m["classifications"]:
            if c["name"] == name:
                return m, c
    return None, None


def _tag() -> dict:
    return {"tag": [{"system": TAG_SOURCE, "code": "whatsapp-triage", "display": "WhatsApp paediatric triage"}]}


def bundle(engine, store, assessment_id: str) -> dict | None:
    """The check as a FHIR R4 Bundle (type collection), or None if there is no such check."""
    a = store.db.execute("SELECT * FROM assessment WHERE id=?", (assessment_id,)).fetchone()
    if a is None:
        return None
    child = store.get_child(a["child_id"])
    display = engine.rules.get("display", {})
    sign_words = display.get("signs", {})
    class_words = display.get("classifications", {})
    sender = store.db.execute(
        "SELECT sender_id FROM message WHERE assessment_id=? AND sender_id!='' ORDER BY id LIMIT 1", (assessment_id,)
    ).fetchone()
    relation = store.relation_of(sender["sender_id"]) if sender else ""

    entries: list[dict[str, Any]] = []

    def add(resource: dict, *key: str) -> str:
        rid = resource.setdefault("id", _id(assessment_id, *key))
        entries.append({"fullUrl": f"urn:uuid:{rid}", "resource": resource})
        return rid

    # -- the child ----------------------------------------------------------------
    patient = {
        "resourceType": "Patient",
        "id": _db_id(child.id, "child") if child else _id(assessment_id, "patient"),
        "meta": _tag(),
        "active": True,
        "name": [{"text": child.label if child else "Unknown"}],
    }
    if child:
        mrs = list(dict.fromkeys([m for m in [child.emr_id, *store.child_mrs(child.id)] if m]))
        patient["identifier"] = [
            {"system": CHILD_SYSTEM, "value": child.id, "type": {"text": "Shalamar triage chatbot child id"}},
            *({"system": MR_SYSTEM, "value": mr, "type": {"text": "Shalamar medical record number"}} for mr in mrs),
        ]
    if child and child.dob:
        patient["birthDate"] = child.dob[:10]
    pid = add(patient)

    # -- who answered -------------------------------------------------------------
    rp_id = None
    if relation:
        code, word = RELATION.get(relation.lower(), ("GUARD", relation.lower()))
        rp_id = add(
            {
                "resourceType": "RelatedPerson",
                "meta": _tag(),
                "active": True,
                "patient": _ref("Patient", pid),
                "relationship": [{"coding": [{"system": V3_ROLE, "code": code, "display": word}]}],
            },
            "informant",
        )

    # -- the check ----------------------------------------------------------------
    start, end = _when(a["started_at"]), _when(a["completed_at"])
    encounter: dict[str, Any] = {
        "resourceType": "Encounter",
        "id": _db_id(assessment_id, "check"),
        "meta": _tag(),
        "identifier": [{"system": CHECK_SYSTEM, "value": assessment_id}],
        "status": "finished" if a["completed_at"] else "in-progress",
        "class": {"system": "http://terminology.hl7.org/CodeSystem/v3-ActCode", "code": "VR", "display": "virtual"},
        "type": [{"text": "Paediatric triage on WhatsApp (Pakistan IMNCI chart booklet, 2019)"}],
        "subject": _ref("Patient", pid),
        "period": {"start": start},
    }
    if end:
        encounter["period"]["end"] = end
    if a["parent_words"]:
        encounter["reasonCode"] = [{"text": f'Parent\'s words: "{a["parent_words"]}"'}]
    if rp_id:
        encounter["participant"] = [{"individual": _ref("RelatedPerson", rp_id)}]
    eid = add(encounter)
    effective = end or start
    observations = []
    obs_of = {}  # sign name -> Observation id

    # -- the answers --------------------------------------------------------------
    for f in store.db.execute(
        "SELECT name, value, source, evidence FROM fact WHERE assessment_id=? ORDER BY recorded_at", (assessment_id,)
    ):
        name, value = f["name"], _value(f["value"])
        spec = engine.signs.get(name)
        if spec is None:
            continue
        obs: dict[str, Any] = {
            "resourceType": "Observation",
            "meta": _tag(),
            "status": "final",
            "category": [
                {
                    "coding": [
                        {
                            "system": "http://terminology.hl7.org/CodeSystem/observation-category",
                            "code": "vital-signs" if name in LOINC else "survey",
                        }
                    ]
                }
            ],
            "subject": _ref("Patient", pid),
            "encounter": _ref("Encounter", eid),
            "effectiveDateTime": effective,
        }
        if name in LOINC:
            code, text, _ucum, _unit = LOINC[name]
            obs["code"] = {"coding": [{"system": "http://loinc.org", "code": code, "display": text}], "text": text}
        else:
            words = sign_words.get(name) or spec.get("question", name)
            obs["code"] = {"coding": [{"system": CS_SIGN, "code": name, "display": words}], "text": words}
        if value is None:
            obs["dataAbsentReason"] = {
                "coding": [
                    {
                        "system": "http://terminology.hl7.org/CodeSystem/data-absent-reason",
                        "code": "asked-unknown",
                        "display": "Asked But Unknown",
                    }
                ],
                "text": "The parent was not sure",
            }
        elif spec["type"] == "bool":
            obs["valueBoolean"] = bool(value)
        elif name in LOINC:
            obs["valueQuantity"] = {
                "value": value,
                "unit": LOINC[name][3],
                "system": "http://unitsofmeasure.org",
                "code": LOINC[name][2],
            }
        elif name in DAYS:
            obs["valueQuantity"] = {"value": value, "unit": "days", "system": "http://unitsofmeasure.org", "code": "d"}
        elif name == "age_months":
            obs["valueQuantity"] = {
                "value": value,
                "unit": "months",
                "system": "http://unitsofmeasure.org",
                "code": "mo",
            }
        else:
            obs["valueQuantity"] = {"value": value}
        obs["method"] = {
            "coding": [{"system": CS_SOURCE, "code": f["source"], "display": SOURCE.get(f["source"], f["source"])}]
        }
        if f["evidence"]:
            obs["note"] = [{"text": f'Parent\'s words: "{f["evidence"]}"'}]
        if rp_id and f["source"] != "carried":
            obs["performer"] = [_ref("RelatedPerson", rp_id)]
        obs_of[name] = add(obs, "answer", name)
        observations.append(obs_of[name])

    # -- the classifications ------------------------------------------------------
    conditions = []
    for f in store.db.execute(
        "SELECT name, colour, certain, reason FROM finding WHERE assessment_id=?", (assessment_id,)
    ):
        words = class_words.get(f["name"], f["name"])
        module, rule = _rule(engine, f["name"])
        used = (
            _signs_of(engine, rule["when"]) | ({module["gated_by"]} if module and module.get("gated_by") else set())
            if rule
            else set()
        )
        evidence = [obs_of[s] for s in sorted(used) if s in obs_of]
        cond = {
            "resourceType": "Condition",
            "meta": _tag(),
            "clinicalStatus": {
                "coding": [{"system": "http://terminology.hl7.org/CodeSystem/condition-clinical", "code": "active"}]
            },
            "verificationStatus": {
                "coding": [
                    {"system": "http://terminology.hl7.org/CodeSystem/condition-ver-status", "code": "provisional"}
                ]
            },
            "category": [
                {
                    "coding": [
                        {
                            "system": "http://terminology.hl7.org/CodeSystem/condition-category",
                            "code": "encounter-diagnosis",
                        }
                    ]
                }
            ],
            "code": {"coding": [{"system": CS_CLASS, "code": f["name"], "display": words}], "text": words},
            "subject": _ref("Patient", pid),
            "encounter": _ref("Encounter", eid),
            "recordedDate": effective,
            "evidence": [{"detail": [_ref("Observation", o) for o in evidence]}] if evidence else None,
            "note": [
                {
                    "text": ("Could not be ruled out. " if not f["certain"] else "")
                    + "IMNCI classification by the triage chatbot's rules; not confirmed by a clinician."
                    + (f" ({f['reason']})" if f["reason"] and f["reason"] != "rule matched" else "")
                }
            ],
        }
        if cond["evidence"] is None:
            del cond["evidence"]
        conditions.append(add(cond, "classification", f["name"]))

    # -- the result -----------------------------------------------------------------
    if a["colour"] in TIER:
        code, words = TIER[a["colour"]]
        add(
            {
                "resourceType": "Observation",
                "meta": _tag(),
                "status": "final",
                "category": [
                    {
                        "coding": [
                            {"system": "http://terminology.hl7.org/CodeSystem/observation-category", "code": "survey"}
                        ]
                    }
                ],
                "code": {
                    "coding": [{"system": CS_TIER, "code": "urgency", "display": "Triage urgency"}],
                    "text": "Triage urgency (IMNCI)",
                },
                "subject": _ref("Patient", pid),
                "encounter": _ref("Encounter", eid),
                "effectiveDateTime": effective,
                "valueCodeableConcept": {
                    "coding": [{"system": CS_TIER, "code": code, "display": words}],
                    "text": words,
                },
                "hasMember": [_ref("Observation", o) for o in observations] or None,
                "derivedFrom": [_ref("Condition", c) for c in conditions] or None,
            },
            "result",
        )
        res = entries[-1]["resource"]
        for k in ("hasMember", "derivedFrom"):
            if res[k] is None:
                del res[k]

    # -- what the doctor found ------------------------------------------------------------
    review = store.doctor_review(assessment_id)
    if review and (review["colour"] or review["findings"]):
        doc_obs: dict[str, Any] = {
            "resourceType": "Observation",
            "meta": _tag(),
            "status": "final",
            "category": [
                {"coding": [{"system": "http://terminology.hl7.org/CodeSystem/observation-category", "code": "exam"}]}
            ],
            "code": {
                "coding": [{"system": CS_TIER, "code": "doctor-urgency", "display": "Doctor's triage"}],
                "text": "Doctor's own triage and findings",
            },
            "subject": _ref("Patient", pid),
            "encounter": _ref("Encounter", eid),
            "effectiveDateTime": _when(review["at"]),
            "performer": [{"display": review["by_name"]}],
        }
        if review["colour"] in TIER:
            code, words = TIER[review["colour"]]
            doc_obs["valueCodeableConcept"] = {
                "coding": [{"system": CS_TIER, "code": code, "display": words}],
                "text": words,
            }
        if review["findings"]:
            doc_obs["note"] = [{"text": review["findings"]}]
        add(doc_obs, "doctor")

    # -- the check-ins afterwards -----------------------------------------------------------
    name = child.label if child else "the child"
    for ci in store.checkins_for(assessment_id):
        if ci["status"] not in ("answered", "staff_call") or not ci["outcome"]:
            continue
        components = []
        for q in ci["questions"]:
            if q["key"] not in ci["answers"]:
                continue
            text = q["text"].replace("{name}", name)
            answer = ci["answers"][q["key"]]
            comp: dict[str, Any] = {
                "code": {"coding": [{"system": CS_SIGN, "code": q["key"], "display": text}], "text": text}
            }
            if answer is None:
                comp["dataAbsentReason"] = {"text": "The parent was not sure"}
            else:
                comp["valueBoolean"] = bool(answer)
            components.append(comp)
        code, words = TIER.get(ci["outcome"], (ci["outcome"], ci["outcome"]))
        ci_obs: dict[str, Any] = {
            "resourceType": "Observation",
            "meta": _tag(),
            "status": "final",
            "category": [
                {"coding": [{"system": "http://terminology.hl7.org/CodeSystem/observation-category", "code": "survey"}]}
            ],
            "code": {
                "coding": [{"system": CS_TIER, "code": "check-in", "display": "Check-in after the triage"}],
                "text": "Check-in after the triage",
            },
            "subject": _ref("Patient", pid),
            "encounter": _ref("Encounter", eid),
            "effectiveDateTime": _when(ci["answered_at"] or ci["sent_at"] or ci["due_at"]),
            "valueCodeableConcept": {"coding": [{"system": CS_TIER, "code": code, "display": words}], "text": words},
        }
        if components:
            ci_obs["component"] = components
        notes = (["Staff called the family."] if ci["status"] == "staff_call" else []) + (
            [ci["note"]] if ci["note"] else []
        )
        if notes:
            ci_obs["note"] = [{"text": " ".join(notes)}]
        if rp_id:
            ci_obs["performer"] = [_ref("RelatedPerson", rp_id)]
        add(ci_obs, "check-in", ci["id"])

    # -- the medicines prescribed -----------------------------------------------------------
    medicines = []
    for course in store.medicine_courses(assessment_id):
        how = medicine.describe(engine, course)
        medicines.append(f"{how}, for {course['days']} days from {course['start_date']}")
        req: dict[str, Any] = {
            "resourceType": "MedicationRequest",
            "meta": _tag(),
            "status": MED_STATUS.get(course["status"], "unknown"),
            "intent": "order",
            "medicationCodeableConcept": {"text": " ".join(x for x in (course["medicine"], course["strength"]) if x)},
            "subject": _ref("Patient", pid),
            "encounter": _ref("Encounter", eid),
            "authoredOn": _when(course["created_at"]),
            "dosageInstruction": [
                {
                    "text": medicines[-1],
                    "timing": {
                        "repeat": {
                            "frequency": course["per_day"],
                            "period": 1,
                            "periodUnit": "d",
                            "boundsPeriod": {"start": course["start_date"]},
                            "count": course["per_day"] * course["days"],
                            "timeOfDay": [f"{t}:00" for t in course["times"]],
                        }
                    },
                }
            ],
        }
        if course["prescribed_by"]:
            req["requester"] = {"display": course["prescribed_by"]}
        add(req, "medicine", course["id"])

    # -- a summary a person can read ---------------------------------------------------
    lines = [
        f"Paediatric triage check ({'finished' if a['completed_at'] else 'not finished'})",
        f"Child: {child.label if child else 'Unknown'}",
    ]
    if a["parent_words"]:
        lines.append(f'Parent\'s words: "{a["parent_words"]}"')
    lines.append(f"Result: {TIER[a['colour']][1] if a['colour'] in TIER else 'none yet'}")
    for c in conditions:
        r = next(e["resource"] for e in entries if e["resource"]["id"] == c)
        lines.append(f"Classification: {r['code']['text']}")
    if review and review["colour"] in TIER:
        lines.append(f"Doctor's triage ({review['by_name']}): {TIER[review['colour']][1]}")
    if review and review["findings"]:
        lines.append(f"Doctor's findings: {review['findings']}")
    lines += [f"Medicine: {m}" for m in medicines]
    lines.append("Decided by fixed rules from the Pakistan IMNCI chart booklet (2019). Not a diagnosis.")
    add(
        {
            "resourceType": "DocumentReference",
            "meta": _tag(),
            "status": "current",
            "type": {"text": "Paediatric triage summary"},
            "subject": _ref("Patient", pid),
            "date": effective,
            "description": "Summary of a WhatsApp triage check",
            "content": [
                {
                    "attachment": {
                        "contentType": "text/plain; charset=utf-8",
                        "data": base64.b64encode("\n".join(lines).encode()).decode(),
                        "title": "Triage summary",
                    }
                }
            ],
            "context": {"encounter": [_ref("Encounter", eid)]},
        },
        "summary",
    )

    # -- where it came from -------------------------------------------------------------
    targets = [e["resource"] for e in entries if e["resource"]["resourceType"] not in ("Patient", "RelatedPerson")]
    agents = [
        {
            "type": {
                "coding": [
                    {
                        "system": "http://terminology.hl7.org/CodeSystem/provenance-participant-type",
                        "code": "author",
                        "display": "Author",
                    }
                ]
            },
            "who": {"display": "Shalamar paediatric triage chatbot (IMNCI rules)"},
        }
    ]
    if rp_id:
        agents.append(
            {
                "type": {
                    "coding": [
                        {
                            "system": "http://terminology.hl7.org/CodeSystem/provenance-participant-type",
                            "code": "informant",
                            "display": "Informant",
                        }
                    ]
                },
                "who": _ref("RelatedPerson", rp_id),
            }
        )
    add(
        {
            "resourceType": "Provenance",
            "meta": _tag(),
            "target": [_ref(t["resourceType"], t["id"]) for t in targets],
            "recorded": datetime.now(UTC).isoformat(timespec="seconds"),
            "agent": agents,
        },
        "provenance",
    )

    return {
        "resourceType": "Bundle",
        "id": str(uuid.uuid4()),
        "type": "collection",
        "timestamp": datetime.now(UTC).isoformat(timespec="seconds"),
        "entry": entries,
    }
