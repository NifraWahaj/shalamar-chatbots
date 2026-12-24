"""The shared WhatsApp number, played through the platform alone with two stand-in chatbots
(standin.py): sign-up and codes, each programme's own consent, the menu and where each message goes,
what happens when a chatbot fails or is slow, and the alerts a chatbot raises.

    uv run pytest tests/features/test_shared_number.py
"""

from __future__ import annotations

from platform_phone import PHONE, Phone
from standin import OTHER, SAMPLE, quick

from shalamar import audit_log, router, signup


def _alerts(store, kind):
    return [(a["programme"], a["title"]) for a in store.alerts() if a["kind"] == kind]


# ---- sign-up ---------------------------------------------------------------------------------------
def test_a_number_nobody_registered_gets_two_lines_and_nothing_else(check, phone):
    said = phone.say("hello")
    english = "\n\n".join(signup.WORDS["not_registered"])
    # In English and then Urdu: the number has no language (Nifra, 23 Dec 2026).
    check("the two lines, in one message", said, [router._say(english, None)])
    check("in both languages", "\n\nیہ چیٹ بوٹ" in said[0], True)
    check("no chatbot is given it", [b.seen for b in phone.bots.values()], [{}, {}])
    check(
        "nothing it wrote is kept", phone.store.db.execute("SELECT text FROM message").fetchall()[0][0] != "hello", True
    )


def test_a_code_lets_the_number_in_then_language_then_that_programmes_consent(check, phone):
    phone.register({"sample"})
    code = phone.code("sample")
    phone.say("hi")
    asked = phone.say(code)
    check("asked the language first, in both languages", "Which language would you like to use?" in asked[0], True)
    consent = phone.say("English")
    check("then the programme's own consent, in its words", consent[-1], SAMPLE.consent)
    check("agreed: its thanks, then it opens", phone.say("I agree"), [SAMPLE.consent_thanks, "Sample: first question"])
    check(
        "kept per programme",
        (phone.store.consent(PHONE, "sample"), phone.store.consent(PHONE, "other")),
        ("agreed", None),
    )


def test_a_wrong_code_is_refused_and_counted(check, phone):
    phone.register({"sample"})
    phone.code("sample")
    check("told it did not work", "didn't work" in phone.say("111111")[0], True)
    check("a wrong try is counted", phone.store.family_signin(PHONE)["failures"], 1)


def test_declining_a_programmes_consent_opens_nothing(check, phone):
    phone.ready({"sample"})
    phone.store.set_consent(PHONE, "sample", "")
    phone.say("hi")
    phone.say("I don't agree")
    check("the chatbot is never given a message", phone.bots["sample"].seen, {})


# ---- the menu and where messages go -------------------------------------------------------------
def test_the_menu_is_built_from_the_chatbots_own_descriptions(check, phone):
    phone.ready({"sample", "other"})
    words = phone.say("hello")
    check("the menu", words[0].startswith(router.MENU), True)
    check("each chatbot's button, in order", phone.buttons(), ["menu:sample", "menu:other"])
    check("numbered, with how to come back", ("1. Sample help" in words[0], router.BACK in words[0]), (True, True))


def test_a_pick_by_number_or_button_then_messages_stay_with_it(check, phone):
    phone.ready({"sample", "other"})
    phone.say("hi")
    check("a tap opens it", phone.say("Other", tap="menu:other"), ["Other: first question"])
    check("then '1' is an answer, not a pick", phone.say("1"), ["Other heard: 1"])
    phone.say("menu")
    check("a number picks", phone.say("1"), ["Sample: first question"])


def test_a_programme_the_number_is_not_registered_for_is_refused(check, phone):
    phone.ready({"sample", "other"})
    phone.store.set_programmes(PHONE, {"sample"})
    phone.say("hi")
    check("told where to register", phone.say("2"), [OTHER.register_line])
    check("not opened", phone.bots["other"].seen, {})


def test_after_its_outcome_or_24_quiet_hours_the_menu_comes_back(check, phone):
    phone.ready({"sample", "other"})
    phone.say("hi")
    phone.say("1")
    phone.say("done")
    check("after an outcome: the menu", phone.say("thanks")[0].startswith(router.MENU), True)
    phone.say("1")
    phone.later(25)
    check("after 24 quiet hours: the menu", phone.say("still there?")[0].startswith(router.MENU), True)


def test_with_one_chatbot_there_is_no_menu(check, tmp_path, monkeypatch):
    one = Phone(tmp_path, monkeypatch, descriptions=(SAMPLE,))
    one.ready({"sample"})
    check("straight to it", one.say("hello"), ["Sample heard: hello"])


def test_the_same_message_twice_is_answered_once(check, tmp_path, monkeypatch):
    from shalamar import whatsapp

    one = Phone(tmp_path, monkeypatch, descriptions=(SAMPLE,))
    one.ready({"sample"})
    message = {"from": PHONE, "id": "wamid.TWICE", "type": "text", "text": {"body": "once"}}
    whatsapp.handle_message(one.router, message)
    whatsapp.handle_message(one.router, message)
    check("handled once", one.bots["sample"].seen, {PHONE: ["once"]})


# ---- failing, slow, holding up nothing ------------------------------------------------------------
def test_a_failing_chatbot_gets_the_family_the_platforms_line_and_its_staff_an_alert(check, phone):
    phone.ready({"sample", "other"})
    phone.say("hi")
    phone.say("1")
    phone.bots["sample"].crash = True
    check("the agreed line", phone.say("hello"), [router.NOT_AVAILABLE])
    check("its own staff are alerted", _alerts(phone.store, "error"), [("sample", router.COULD_NOT_ANSWER)])


def test_a_slow_chatbot_is_cut_off_and_holds_up_no_other(check, tmp_path, monkeypatch):
    slow = Phone(tmp_path, monkeypatch, descriptions=(quick(SAMPLE, 0.2), OTHER))
    slow.ready({"sample", "other"})
    slow.say("hi")
    slow.say("1")
    slow.bots["sample"].slow = 2
    check("told it is not available", slow.say("are you there"), [router.NOT_AVAILABLE])
    check("alerted, by its name", _alerts(slow.store, "bot_slow"),
          [("sample", "The Sample chatbot took too long to answer a family: please phone them")])  # fmt: skip
    slow.say("menu")
    check("the other answers at once", slow.say("2"), ["Other: first question"])
    slow.bots["sample"].release.set()


# ---- a chatbot's alerts -------------------------------------------------------------------------------
def test_a_chatbots_alert_is_filed_under_its_programme_and_case(check, phone):
    phone.ready({"sample", "other"})
    phone.say("hi")
    phone.say("1")
    phone.say("chest pain")
    alerts = [(a["programme"], a["case_ref"], a["title"]) for a in phone.store.alerts() if a["kind"] == "bot_alert"]
    check("by programme and case number", alerts, [("sample", "S-0001", "Red outcome: phone the family")])
    phone.say("still chest pain")
    check("raised once", len([a for a in phone.store.alerts() if a["kind"] == "bot_alert"]), 1)
    from shalamar import plug

    rows = audit_log.rows(phone.store, plug.Calls(phone.loaded))
    check("in the Audit Log by case number", [r["detail"] for r in rows if r["action"] == "bot_alert"],
          ["Chatbot raised an alert on case S-0001 (Sample)"])  # fmt: skip
    # The number uses both programmes: someone who works in one of them sees its number only on that one's cases.
    for works_in, seen in (("sample", {"case"}), ("other", set()), ("sample other", {"case", "family"})):
        rows = audit_log.rows(phone.store, plug.Calls(phone.loaded), patients_of=set(works_in.split()))
        named = {"case" if r["action"] == "bot_alert" else "family" for r in rows if r["family"].startswith("•")}
        check(f"working in {works_in}, the number is shown on", named, seen)


# ---- each programme its own code ------------------------------------------------------------------
def test_a_programme_opens_only_once_its_own_code_is_accepted(check, phone):
    from shalamar import access as acc

    phone.register({"sample", "other"})
    phone.say(phone.code("sample", "s1"))  # in, by Sample's code
    phone.say("English")
    phone.say("I agree")
    phone.say("menu")
    check("Other, whose code it has not sent: asked for it", phone.say("2"), [acc.SEND_CODE])
    check("and Other is not opened", phone.bots["other"].seen, {})
    acts = [r[0] for r in phone.store.db.execute("SELECT action FROM audit")]
    check("in the Audit Log", "programme_code_needed" in acts, True)
    asked = phone.say(phone.code("other", "o1"))
    check("Other's code accepted: its consent is asked", asked[-1], OTHER.consent)
    check("agreed: it opens", phone.say("I agree"), [OTHER.consent_thanks, "Other: first question"])
    phone.say("menu")
    check("Sample still opens as before", phone.say("1"), ["Sample: first question"])


def test_an_emergency_while_new_codes_wait_in_two_programmes(check, phone):
    """Nifra, 23 Dec 2026 ("Yes, emergencies only"): a family whose codes for a programme were all
    replaced still has an emergency answered, by the chatbot the message goes to, through its
    `emergency` hook. With two such programmes, only that one is asked; the other is never told.
    (At the menu no chatbot is asked, as for a family whose codes are all accepted.)"""
    from shalamar import access as acc
    from shalamar import codes
    from shalamar.replies import Reply

    phone.ready({"sample", "other"})
    asked = {"sample": 0, "other": 0}

    def urgent(programme):
        def emergency(channel, number, text):
            asked[programme] += 1
            return [Reply("note", f"{programme}: emergency")] if "not breathing" in text else None

        return emergency

    phone.say("hi")
    phone.say("1")  # talking to Sample
    for p in ("sample", "other"):
        phone.bots[p].emergency = urgent(p)
        codes.issue(phone.store, p, f"s-{p}", PHONE, by="desk")  # staff replaced each code
    said = phone.say("she is not breathing")
    check("the chatbot the message went to answers", said[-1], "sample: emergency")
    check("the other is not asked", asked["other"], 0)
    check("anything else: the code reply", phone.say("she has a cough")[-1], acc.SEND_CODE)


def test_a_switched_off_number_keeps_only_that_it_wrote(check, phone):
    """Nifra, 23 Dec 2026 (review H3a): as for a number nobody registered, never its words."""
    from shalamar import chatlog

    phone.ready({"sample"})
    phone.store.set_enabled(PHONE, False)
    phone.say("my child has a rash on her arm")
    kept = [r[0] for r in phone.store.db.execute("SELECT text FROM message WHERE direction='in'")]
    check("not its words", any("rash" in (t or "") for t in kept), False)
    check("only that it wrote", kept[-1], chatlog.NOT_KEPT)
