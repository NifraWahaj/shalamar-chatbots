"""The review screen's plain-language story.

    uv run pytest tests/features/test_story.py

Plays the four examples the review page offers through a real
conversation, and checks the story told about each: that it names the
right outcome, says why in plain words, flags the cautious case, and never
shows a raw rule or field name.
"""

import re

from helpers import e, run_to_outcome

from shalamar_paediatrics.conversation.flow import Conversation
from shalamar_paediatrics.rules.story import story
from shalamar_paediatrics.store import SQLiteStore

CH = "web"
RAW = re.compile(r"[a-z]+_[a-z_]+|[A-Z]{3,}_[A-Z_]+")  # chest_indrawing, SOME_DEHYDRATION


def story_for(conv, who):
    state = conv.store.get_conversation(CH, who)
    aid = state["assessment_id"]
    rows = conv.store.db.execute("SELECT name, source FROM fact WHERE assessment_id=?", (aid,)).fetchall()
    return story(
        e,
        conv.store.facts(aid),
        {r["name"]: r["source"] for r in rows},
    )


def plain_text(s):
    parts = [s["text"]]
    for r in s["reasons"] + s["cautious"]:
        parts += [r["title"], r["text"]]
    return " ".join(parts)


def test_story(check, tmp_path):

    tmp = tmp_path / "story.db"
    conv = Conversation(e, SQLiteStore(tmp), require_enrolment=False)

    run_to_outcome(conv, "home", {})
    s = story_for(conv, "home")
    check("healthy: home", s["colour"], "green")
    check("healthy: nothing cautious", s["cautious"], [])

    run_to_outcome(
        conv, "today", {"cough_or_difficult_breathing": True, "cough_duration_days": 3, "chest_indrawing": True}
    )
    s = story_for(conv, "today")
    check("today: seen today", s["colour"], "yellow")
    check("today: says why in the parent's terms", "the skin below the ribs pulls in" in s["reasons"][0]["text"], True)
    check("today: cites the guideline", s["reasons"][0]["page"].startswith("IMNCI p."), True)

    run_to_outcome(
        conv,
        "unsure",
        {
            "cough_or_difficult_breathing": True,
            "cough_duration_days": 2,
            "chest_indrawing": None,
            "breaths_per_minute": None,
        },
    )
    s = story_for(conv, "unsure")
    check("unsure: escalated", s["colour"], "yellow")
    check("unsure: explains playing safe", "not sure" in (s["cautious"][0]["text"] if s["cautious"] else ""), True)

    run_to_outcome(conv, "sick", {"unable_to_drink": True})
    s = story_for(conv, "sick")
    check("emergency: emergency", s["colour"], "pink")
    check("emergency: nothing listed as played safe", s["cautious"], [])

    for who in ("home", "today", "unsure", "sick"):
        leaked = RAW.findall(plain_text(story_for(conv, who)))
        check(f"{who}: no raw rule or field names", leaked, [])
