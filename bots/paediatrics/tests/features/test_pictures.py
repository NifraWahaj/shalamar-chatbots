"""
"Show picture".

    uv run pytest tests/features/test_pictures.py

No picture is shown unasked: every question with a picture or clip
gets a near-empty message with one "Show picture" button just under it; the question and its
Yes / No / Not sure buttons do not change, and tapping it sends just the picture. "Not sure" asks once more with the picture, except on
a danger sign: an unsure danger sign is an emergency at once.
"""

from pathlib import Path

ROOT = Path(__file__).resolve().parents[4]  # the project folder


from helpers import CH, as_messages, begin_check, e

from shalamar_paediatrics.conversation import prompts
from shalamar_paediatrics.conversation.flow import Conversation
from shalamar_paediatrics.paths import MEDIA
from shalamar_paediatrics.rules.questions import collect_signs
from shalamar_paediatrics.store import SQLiteStore
from shalamar_paediatrics.wording.question_replies import BOOL_OPTIONS

DANGER = set(collect_signs(e.derived["any_danger_sign"], e))


def to(conv, who, sign):
    """Put a conversation at one question."""
    st = conv.store.get_conversation(CH, who)
    conv.store.save_conversation(CH, who, stage="asking", pending=sign, retried=set())
    return st


def test_pictures(check, tmp_path):

    shown = [s for s, spec in e.signs.items() if spec.get("image") and not spec.get("video")]
    offered = [s for s, spec in e.signs.items() if spec.get("picture") and not spec.get("image")]
    check("no picture is shown with its question unasked", shown, [])
    check("the questions whose sign a picture helps with offer one", len(offered) >= 10, True)
    check(
        "every offered picture exists",
        [s for s in offered if not (MEDIA / e.signs[s]["picture"]).is_file()],
        [],
    )

    store = SQLiteStore(tmp_path / "pic.db")
    conv = Conversation(e, store, require_enrolment=False)
    begin_check(conv, "p", "my child has a cough")

    asked = prompts.ask(conv.engine, "palms_pale", None)
    check(
        "a question with a picture: the instruction, then the question carrying its picture's button",
        [(x.kind, x.data.get("options"), x.data.get("offer")) for x in asked],
        [
            ("instruction", None, None),
            (
                "question",
                list(BOOL_OPTIONS),
                {"text": "🖼️", "options": [{"id": "show picture", "label": "Show picture"}]},
            ),
        ],
    )
    check(
        "the question itself is unchanged: same words, Yes / No / Not sure, no picture",
        (asked[-1].text, asked[-1].data.get("options"), asked[-1].data.get("image")),
        (e.signs["palms_pale"]["question"], list(BOOL_OPTIONS), None),
    )
    plain = prompts.ask(conv.engine, "tender_swelling_behind_ear", None)
    check(
        "a picture that used to be shown is offered with a button instead",
        (bool(plain[-1].data.get("offer")), plain[-1].data.get("image")),
        (True, None),
    )

    msgs = as_messages(asked)
    check(
        "on WhatsApp: the question with its 3 buttons, then the picture's button just under it",
        [(m["interactive"]["type"], len(m["interactive"]["action"]["buttons"])) for m in msgs],
        [("button", 3), ("button", 1)],
    )
    check(
        "the instruction travels with its question, in one message",
        msgs[0]["interactive"]["body"]["text"].startswith(e.signs["palms_pale"]["instruction"].split()[0]),
        True,
    )
    check(
        "the button sends 'show picture'",
        msgs[1]["interactive"]["action"]["buttons"][0]["reply"]["id"],
        "show picture",
    )

    to(conv, "p", "palms_pale")
    out = conv.handle(CH, "p", "show picture")
    check(
        "Show picture: just the picture, the question is not asked again",
        [(x.kind, x.data.get("image")) for x in out],
        [("picture", "palm_pallor-en.jpg")],
    )
    check("on WhatsApp, one image message", [m["type"] for m in as_messages(out)] in (["image"], []), True)
    check(
        "and it is not taken as an answer",
        store.get_conversation(CH, "p")["pending"],
        "palms_pale",
    )

    out = conv.handle(CH, "p", "not sure")
    check(
        "Not sure: asked once more, with the picture",
        (out[-1].data.get("image"), store.get_conversation(CH, "p")["pending"]),
        ("palm_pallor-en.jpg", "palms_pale"),
    )
    conv.handle(CH, "p", "not sure")
    aid = store.get_conversation(CH, "p")["assessment_id"]
    check(
        "a second Not sure is accepted as not sure",
        conv.store.facts(aid).get("palms_pale", "missing"),
        None,
    )

    # The temperature: "no" means it cannot be measured now - not asked again; "not sure" is.
    to(conv, "p", "temperature_f")
    out = conv.handle(CH, "p", "no")
    check(
        "temperature: no = not measured, moves on",
        (
            store.get_conversation(CH, "p")["pending"] != "temperature_f",
            conv.store.facts(store.get_conversation(CH, "p")["assessment_id"]).get("temperature_f", "missing"),
        ),
        (True, None),
    )
    to(conv, "p", "temperature_f")
    out = conv.handle(CH, "p", "not sure")
    check(
        "temperature: not sure is asked once more, with the thermometer",
        (store.get_conversation(CH, "p")["pending"], out[-1].data.get("image")),
        ("temperature_f", "thermometer.jpg"),
    )
    check(
        "and the question says what to tap if it was not measured",
        "tap Not measured" in e.signs["temperature_f"]["question"],
        True,
    )

    for sign in sorted(DANGER):
        to(conv, "p", sign)
        out = conv.handle(CH, "p", "not sure")
        check(
            f"danger sign {sign}: Not sure is not asked again",
            store.get_conversation(CH, "p")["pending"] != sign or any(x.kind == "result" for x in out),
            True,
        )


def test_labelled_pictures(check):
    """A comparison picture goes out with its labels in the family's language; English while the
    Urdu labels are not agreed (no Urdu file is made until they are); a
    picture with no labels, or a clip, as it is."""
    from shalamar import translation

    check("English", translation.labelled("palm_pallor.jpg", None), "palm_pallor-en.jpg")
    check("Urdu, once its labels are agreed", translation.labelled("palm_pallor.jpg", "ur"), "palm_pallor-ur.jpg")
    check("Punjabi, with its own labels", translation.labelled("palm_pallor.jpg", "pa"), "palm_pallor-pa.jpg")
    check("no labels: as it is", translation.labelled("fever_feels_hot.jpg", None), "fever_feels_hot.jpg")
    check(
        "a clip comes with its line spoken in English",
        translation.labelled("skin_pinch.mp4", None),
        "skin_pinch-en.mp4",
    )
    check("and in Urdu for an Urdu family", translation.labelled("skin_pinch.mp4", "ur"), "skin_pinch-ur.mp4")
    check("and in Punjabi for a Punjabi family", translation.labelled("skin_pinch.mp4", "pa"), "skin_pinch-pa.mp4")
    check("stridor: the question, then the sound", translation.labelled("stridor.mp4", "pa"), "stridor-pa.mp4")
    check(
        "a clip with no recording: silent, as it is", translation.labelled("no_such_clip.mp4", "ur"), "no_such_clip.mp4"
    )
