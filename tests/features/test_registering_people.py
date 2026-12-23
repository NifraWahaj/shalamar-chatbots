"""What a chatbot declares about who it registers (`Description.registers`), the people the platform
keeps for a chatbot that keeps none of its own, and a number's programmes: adding one never closes
another, and taking one away stops its unused codes at once (Nifra, 23 Dec 2026).

    uv run pytest tests/features/test_registering_people.py
"""

from __future__ import annotations

from dataclasses import replace

import pytest
from platform_phone import PHONE
from standin import SAMPLE

from shalamar import access as acc
from shalamar import codes, plug, programmes
from shalamar.plug import Field, Registers

BY = {"username": "desk", "name": "Desk"}
NAME = Field("name", "Name")


def _problem(**registers) -> str | None:
    return plug.description_problem(replace(SAMPLE, registers=Registers(**registers)))


def test_what_a_chatbot_may_declare(check):
    check("nothing at all", plug.description_problem(SAMPLE), None)
    check("one code for the number, nothing to fill in", _problem(fields=()), None)
    check("a person's details", _problem(one="patient", many="patients", several=True, fields=(
          NAME, Field("mr", "MR number", "mr", required=False), Field("born", "Date of birth", "date"),
          Field("kind", "Type", "choice", options=("Type 1", "Type 2")))), None)  # fmt: skip


@pytest.mark.parametrize(
    ("registers", "says"),
    [
        ({"fields": (Field("mr", "MR number", "mr"),)}, "name"),
        ({"fields": (Field("name", "Name", required=False),)}, "name"),
        ({"fields": (NAME, NAME)}, "twice"),
        ({"fields": (NAME, Field("Bad id", "Label"))}, "lower-case"),
        ({"fields": (NAME, Field("x", ""))}, "label"),
        ({"fields": (NAME, Field("x", "X", "colour"))}, "kind"),
        ({"fields": (NAME, Field("x", "X", "choice"))}, "options"),
        ({"fields": (NAME, Field("x", "X", options=("a",)))}, "options"),
        ({"one": "", "fields": (NAME,)}, "one and many"),
        ({"several": True, "fields": ()}, "several"),
    ],
)
def test_what_is_refused_when_it_loads(registers, says):
    assert says in (_problem(**registers) or "")


def test_the_people_the_platform_keeps(check, phone):
    store = phone.store
    phone.register({"sample"})
    one = store.add_person("sample", PHONE, {"name": "Zara Testname", "mr": "MR-7"}, by="Desk")
    store.add_person("other", PHONE, {"name": "Bilal Testname"}, by="Desk")
    check("each programme has its own", [p["values"]["name"] for p in store.people("sample", PHONE)], ["Zara Testname"])
    check("found by a detail, whatever its case", [p["id"] for p in store.people_with("sample", "mr", "mr-7")], [one])
    check("in its own programme only", store.people_with("other", "mr", "MR-7"), [])
    store.edit_person("sample", one, {"name": "Zara Corrected"})
    check("corrected", store.person("sample", one)["values"], {"name": "Zara Corrected"})
    check("not reached through another programme", store.person("other", one), None)


def test_they_follow_the_family(check, phone):
    store, new = phone.store, "923000007955"
    phone.register({"sample"})
    one = store.add_person("sample", PHONE, {"name": "Zara Testname"}, by="Desk")
    codes.issue(store, "sample", one, PHONE, by="Desk")
    store.change_phone(PHONE, new)
    check("to a corrected number", [p["id"] for p in store.people("sample", new)], [one])
    store.forget_phone(new)
    check("and go when the family is removed", store.db.execute("SELECT COUNT(*) FROM person").fetchone()[0], 0)
    check("with their codes", store.code("sample", one), None)


def test_adding_a_programme_never_closes_the_first(check, phone):
    phone.ready({"sample"})
    store = phone.store
    programmes.add_programmes(store, PHONE, {"other"}, by="Desk")
    check("both", store.programmes(PHONE), {"sample", "other"})
    check("still let in", acc.state_of(store.enrolment(PHONE)), acc.ACTIVE)
    phone.say("hi")
    check("and still answered", phone.say("1"), ["Sample: first question"])
    new = "923000007956"
    programmes.add_programmes(store, new, {"other"}, by="Desk")
    check("a new number waits for its code", acc.state_of(store.enrolment(new)), acc.AWAITING_OTP)


def test_taking_a_programme_away_stops_its_unused_codes_at_once(check, phone):
    phone.ready({"sample", "other"})
    store = phone.store
    spare = codes.issue(store, "other", "s-spare", PHONE, by="Desk")
    kept = codes.issue(store, "sample", "s-more", PHONE, by="Desk")
    programmes.set_programmes(store, BY, PHONE, ["sample"])
    check("its unused code no longer works", codes.matching(store, PHONE, spare), [])
    check("and shows as expired", codes.state(store, "other", "s-spare"), codes.EXPIRED)
    check("nor is it remembered as once open", store.code_once_accepted(PHONE, "other"), False)
    check("a code already used stays on record", store.code_accepted("other", "s-other"), True)
    check("the other programme's codes still work", len(codes.matching(store, PHONE, kept)), 1)
    check("and it is still open", (store.programme_unlocked(PHONE, "sample"), store.code_once_accepted(PHONE, "sample")),
          (True, True))  # fmt: skip
