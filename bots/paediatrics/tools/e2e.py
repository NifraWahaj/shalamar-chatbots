"""
Pretend families for this chatbot's tests, and for the browser tests' throwaway server
(tools/e2e_server.py, which calls `seed`), never for a real database. Numbers are fictional and use a
range no real Pakistani mobile number has (0300 0000 1xx).
"""

from __future__ import annotations

from datetime import timedelta

from shalamar import access as acc
from shalamar import clock

# phone, family MR, [(child, age in months, child MR)]
FAMILIES = [
    ("923000000101", "MR-TEST-101", [("Sara", 38, "MR-TEST-102")]),
    ("923000000111", "MR-TEST-111", [("Ahmed", 8, "MR-TEST-112")]),
    ("923000000121", "MR-TEST-121", [("Zainab", 26, "MR-TEST-122")]),
    ("923000000131", "MR-TEST-131", [("Usman", 18, "MR-TEST-132")]),
    ("923000000141", "MR-TEST-141", [("Musa", 50, "MR-TEST-142")]),
    ("923000000151", "MR-TEST-151", [("Hassan", 40, "MR-TEST-152"), ("Noor", 10, "MR-TEST-153")]),
]


def ensure(store) -> None:
    """Register every test family and its children, with access open."""
    for phone, mr, kids in FAMILIES:
        if store.enrolment(phone) is None:
            store.enrol(phone, mr, "", acc.otp_expiry(), by="test", programmes={"paediatrics"})
        store.grant_access(phone)
        if store.consent(phone, "paediatrics") != "agreed":
            store.set_consent(phone, "paediatrics", "agreed")  # test families: consent taken as given
        if store.study(phone, "paediatrics") is None:
            store.set_study(phone, "paediatrics", True)  # and yes to the study
        home = store.household_for("phone", phone)
        for name, months, child_mr in kids:
            dob = clock.today() - timedelta(days=round(months * 30.4375))
            kid = store.register_child(home, name, dob=dob.isoformat(), emr_id=child_mr)
            if not store.child_usable(kid.id):
                store.set_child_code(kid.id, "", "", by="test", phone=phone)
                store.accept_child_code(kid.id)  # test children: unlocked, as if their code was sent


def seed(bot, store) -> None:
    """The test families, and for each a conversation under way: the child picked, then the problem, so
    each browser test has its own case."""
    ensure(bot.conv.store)
    for phone, _, _ in FAMILIES:
        bot.conv.greeting("web", phone)
        bot.conv.handle("web", phone, "1")
        bot.conv.handle("web", phone, "he has a cough")
