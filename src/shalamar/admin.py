"""
The admin view's data: the guideline as a flowchart, every conversation,
and the path one conversation took through the flowchart.

Read-only. Nothing here can change an assessment or a decision.

The flowchart is generated from the rulebook rather than drawn, so it can
never disagree with what the assistant actually does: add a sign or a
classification to imci_rules.yaml and it appears here.

Layout: one column per area, in the order the guideline assesses them.
Each column is the area's opening question, then the questions inside it,
then the classifications it can reach. A last column holds the three
outcomes. The path a child took is returned separately, as an ordered list
of the questions answered, so the page can draw it over the chart.
"""

from __future__ import annotations

import json
import re
from datetime import UTC
from itertools import pairwise

from shalamar import decision_trace as dt
from shalamar import movecase

COL_W, ROW_H, TOP = 300, 92, 90

_AREA_ORDER_SKIP = {"age_scope"}


def _signs_in(module: dict, engine) -> list[str]:
    """The questions an area can ask, in rulebook order."""
    out = []
    # An area's opening question ("does the child have an ear problem?") is
    # drawn once, at its own area, even when another area's rule uses it.
    gates = {m.get("gated_by") for m in engine.modules if m.get("gated_by")}
    for c in module["classifications"]:
        for s in dt._flat_signs(c["when"], engine):
            if s not in gates and s not in out and s != "age_months":
                out.append(s)
    order = list(engine.signs)
    return sorted(out, key=order.index)


def _areas(engine) -> list[dict]:
    """Modules grouped into the areas a reader thinks in (the three
    diarrhoea modules are one area)."""
    names = engine.rules.get("display", {}).get("areas", {})
    areas: list[dict] = []
    placed: set[str] = set()  # each question is drawn once, where it is first asked
    for m in engine.modules:
        if m["id"] in _AREA_ORDER_SKIP:
            continue
        label = names.get(m["id"], m["id"])
        area = next((a for a in areas if a["label"] == label), None)
        if area is None:
            area = {
                "label": label,
                "gate": m.get("gated_by"),
                "signs": [],
                "classifications": [],
                "source": m.get("source", ""),
            }
            areas.append(area)
        for s in _signs_in(m, engine):
            if s not in placed:
                area["signs"].append(s)
                placed.add(s)
        if area["gate"]:
            placed.add(area["gate"])
        area["classifications"] += m["classifications"]

    # A few questions feed no rule at all - "how many days has the cough
    # been going on" is only ever filled in from the parent's own words.
    # They still belong on the chart, so a path that includes one can draw
    # it: under the area whose opening question they share a word with.
    for sign in engine.signs:
        if sign in placed or sign == "age_months":
            continue
        area = next((a for a in areas if a["gate"] and a["gate"].split("_")[0] == sign.split("_")[0]), None)
        if area is not None:
            area["signs"].append(sign)
            placed.add(sign)
    return areas


def graph(engine) -> dict:
    display = engine.rules.get("display", {})
    plain = display.get("classifications", {})
    nodes, edges = [], []

    def node(nid, kind, label, x, y, **extra):
        nodes.append({"id": nid, "kind": kind, "label": label, "x": x, "y": y, **extra})

    def edge(a, b, label="", kind="flow"):
        edges.append({"id": f"{a}->{b}", "source": a, "target": b, "label": label, "kind": kind})

    # Column 0: the start.
    node("start", "start", "Parent sends a message", 0, TOP)
    node("q:age_months", "question", "How old is the child?", 0, TOP + ROW_H, sign="age_months")
    edge("start", "q:age_months")
    infant = next(c for m in engine.modules if m["id"] == "age_scope" for c in m["classifications"])
    node(
        f"c:{infant['name']}",
        "class",
        plain.get(infant["name"], infant["name"]),
        0,
        TOP + 3 * ROW_H,
        colour=infant["colour"],
        clinical=infant["name"],
        page=infant.get("source", ""),
    )
    edge("q:age_months", f"c:{infant['name']}", "under 2 months")

    areas = _areas(engine)
    firsts, lasts = [], []
    for i, area in enumerate(areas):
        x = (i + 1) * COL_W
        node(f"a:{i}", "area", area["label"], x, 20, page=area["source"])
        y = TOP
        chain = []
        if area["gate"]:
            node(f"q:{area['gate']}", "question", _q(engine, area["gate"]), x, y, sign=area["gate"], gate=True)
            chain.append(f"q:{area['gate']}")
            y += ROW_H
        for s in area["signs"]:
            node(f"q:{s}", "question", _q(engine, s), x, y, sign=s)
            chain.append(f"q:{s}")
            y += ROW_H
        for a, b in pairwise(chain):
            edge(a, b, "yes" if a == chain[0] and area["gate"] else "")
        y += 20
        for c in area["classifications"]:
            cid = f"c:{c['name']}"
            node(
                cid,
                "class",
                plain.get(c["name"], c["name"]),
                x,
                y,
                colour=c["colour"],
                clinical=c["name"],
                page=c.get("source") or area["source"],
            )
            edge(chain[-1], cid, kind="classify")
            edge(cid, f"t:{c['colour']}", kind="outcome")
            y += ROW_H
        firsts.append(chain[0])
        lasts.append((chain[0], chain[-1], bool(area["gate"])))

    # Areas in sequence: after one area, on to the next. A gated area
    # answered "no" jumps straight to the next one.
    edge("q:age_months", firsts[0], "2 months or older")
    # Each area leads to the next one; the last area has none (hence not strict).
    for (gate_first, last, gated), nxt in zip(lasts, firsts[1:], strict=False):
        edge(last, nxt, "then", kind="next")
        if gated and gate_first != last:
            edge(gate_first, nxt, "no", kind="skip")

    # The three outcomes.
    x = (len(areas) + 1) * COL_W + 40
    for j, colour in enumerate(("green", "yellow", "pink")):
        node(f"t:{colour}", "tier", dt._TIER_PLAIN[colour], x, TOP + 2 * ROW_H + j * 2 * ROW_H, colour=colour)
    edge(f"c:{infant['name']}", "t:pink", kind="outcome")
    return {"nodes": nodes, "edges": edges}


def _q(engine, sign) -> str:
    spec = engine.signs[sign]
    # A sign never asked (opened by the parent's words) has no question: say what it means.
    return " ".join(spec.get("question", spec.get("means", sign)).split())


# ----------------------------------------------------------------------
# Conversations
# ----------------------------------------------------------------------


def _who(channel: str, sender: str) -> str:
    """The family's number by its last four digits only - enough to tell
    them apart, not to identify anyone. The channel is not shown: families
    use WhatsApp."""
    digits = "".join(ch for ch in sender if ch.isdigit())
    return "•••" + digits[-4:] if len(digits) >= 9 else ""


def todays_colour(engine, store, assessment_id: str, stored: str | None) -> str | None:
    """What today's rules would give a finished conversation's answers. Never shown as its
    outcome: every staff page shows the colour the family was told (`assessment.colour`, stamped
    with `rules_version`), which never changes. This is only for spotting a difference after a
    rule change ("Would differ today"), so a doctor can decide whether to phone the family.

    An emergency that came from outside the questions (emergency words, an injury: stored pink
    with no findings) stays an emergency: the answers alone would not show it.
    """
    if engine is None:
        return stored
    if (
        stored == "pink"
        and not store.db.execute("SELECT 1 FROM finding WHERE assessment_id=? LIMIT 1", (assessment_id,)).fetchone()
    ):
        return "pink"
    rows = store.db.execute(
        "SELECT name, value, source FROM fact WHERE assessment_id=? ORDER BY recorded_at, rowid",
        (assessment_id,),
    ).fetchall()
    facts = {r["name"]: json.loads(r["value"]) for r in rows}
    sources = {r["name"]: r["source"] for r in rows}
    return engine.classify(facts, sources).colour


def conversations(store, limit: int = 200, engine=None) -> list[dict]:
    rows = store.db.execute(
        """SELECT a.id, a.child_id, a.started_at, a.completed_at, a.colour, a.state, a.escalated,
                  a.rules_version,
                  c.label, c.source AS child_source, c.emr_id,
                  h.id AS household_id,
                  h.channel, h.sender_id,
                  COALESCE((SELECT MAX(at) FROM message m3 WHERE m3.assessment_id = a.id),
                           a.completed_at, a.started_at) AS last_at,
                  (SELECT COUNT(*) FROM fact f WHERE f.assessment_id = a.id) AS answers,
                  (SELECT m.channel FROM message m WHERE m.assessment_id = a.id
                    ORDER BY m.id LIMIT 1) AS via,
                  (SELECT m.sender_id FROM message m WHERE m.assessment_id = a.id
                    ORDER BY m.id LIMIT 1) AS from_id,
                  (SELECT at FROM hold WHERE hold.household_id = h.id) AS stopped_at,
                  (SELECT COUNT(*) FROM message m2, hold hd
                    WHERE hd.household_id = h.id AND m2.assessment_id = a.id
                      AND m2.direction = 'in' AND m2.id > hd.after_id) AS since_stop,
                  (SELECT MAX(au.at) FROM audit au WHERE au.action = 'cannot_attend'
                      AND au.detail = a.id || ' pink') AS cannot_go_at
             FROM assessment a
             JOIN child c ON c.id = a.child_id
             JOIN household h ON h.id = c.household_id
            ORDER BY a.started_at DESC LIMIT ?""",
        (limit,),
    ).fetchall()
    ages = {}
    for r in rows:
        if r["child_id"] not in ages:
            child = store.get_child(r["child_id"])
            age = child.age_months() if child else None
            ages[r["child_id"]] = round(age) if age is not None else None
    # Who is looking after each case (src/shalamar/assign.py), if anyone.
    assigned = {
        k: {"assignee_id": a["assignee_id"], "assignee_name": a["assignee_name"], "status": a["status"]}
        for k, a in (store.assignments().items() if hasattr(store, "assignments") else [])
    }
    # What today's rules would say, only where it differs from what the family was told.
    today = {
        r["id"]: todays_colour(engine, store, r["id"], r["colour"]) if r["state"] == "complete" else r["colour"]
        for r in rows
    }
    return [
        {
            "id": r["id"],
            "started_at": r["started_at"],
            "completed_at": r["completed_at"],
            "child_id": r["child_id"],
            "child_months": ages.get(r["child_id"]),
            "colour": r["colour"],
            "rules_version": r["rules_version"],
            "differs_today": today[r["id"]] if today[r["id"]] != r["colour"] else None,
            "state": r["state"],
            "escalated": bool(r["escalated"]),
            "child": r["label"],
            "who": _who(r["via"] or r["channel"], r["from_id"] or r["sender_id"]),
            "relation": _relation(store, r["from_id"] or r["sender_id"]),
            "doctor": _doctor(store, r["via"], r["from_id"]),
            "whatsapp": (r["via"] or "") == "whatsapp",
            "answers": r["answers"],
            "on_record": r["child_source"] == "registered",
            "mr": r["emr_id"],
            "stopped_at": r["stopped_at"],
            "family": r["household_id"],
            "last_at": r["last_at"],
            "since_stop": r["since_stop"] or 0,
            "cannot_go_at": r["cannot_go_at"],
            "not_covered": _not_covered(store, engine, r),
            "checkin": _latest_checkin(store, r["id"]),
            "assignment": assigned.get(r["id"]),
        }
        for r in rows
    ]


def _relation(store, sender) -> str:
    return getattr(store, "relation_of", lambda p: "")(sender or "")


def _doctor(store, channel, sender) -> dict | None:
    """A doctor currently talking to this family, if any."""
    if not channel or not sender or not hasattr(store, "doctor_active"):
        return None
    d = store.doctor_active(channel, sender)
    return {"by": d["by"], "until": d["until"]} if d else None


def _latest_checkin(store, assessment_id) -> dict | None:
    """The newest check-in for a conversation, in brief, for the list."""
    if not hasattr(store, "checkins_for"):
        return None
    found = store.checkins_for(assessment_id)
    if not found:
        return None
    c = found[-1]
    return {"status": c["status"], "due_at": c["due_at"], "outcome": c["outcome"], "note": c["note"]}


def _not_covered(store, engine, row) -> bool:
    """Finished as home care only because nothing IMNCI checks was present."""
    if engine is None or row["state"] != "complete" or row["colour"] != "green":
        return False
    gates = [m["gated_by"] for m in engine.modules if m.get("gated_by")]
    vals = dict(store.db.execute("SELECT name, value FROM fact WHERE assessment_id=?", (row["id"],)).fetchall())
    return all(vals.get(g) == "false" for g in gates)


# ----------------------------------------------------------------------
# "?" guideline help: where each question comes from
# ----------------------------------------------------------------------

_PAGE = re.compile(r"IMNCI p\.?\s*(\d+)")


def _cond_signs(cond, engine, out=None) -> list:
    """Every question a rule condition reads, following derived signs
    (fast breathing -> the breath count)."""
    out = [] if out is None else out
    if isinstance(cond, str):
        if cond in engine.signs and cond not in out:
            out.append(cond)
        elif cond in engine.derived:
            _cond_signs(engine.derived[cond], engine, out)
    elif isinstance(cond, list):
        for c in cond:
            _cond_signs(c, engine, out)
    elif isinstance(cond, dict):
        for key, val in cond.items():
            if key == "ref":
                spec = engine.derived.get(val, {})
                _cond_signs(spec.get("from", spec), engine, out)
            elif key in ("gt", "gte", "lt", "lte"):
                _cond_signs(val[0], engine, out)
            elif key != "always":
                _cond_signs(val, engine, out)
    return out


def guideline_help(engine) -> dict:
    """For every question: what it records, and every rule that reads it,
    with the guideline and booklet page it comes from. Built from the
    rulebook itself, so it can never disagree with what the chatbot does."""
    display = engine.rules.get("display", {})
    plain = display.get("classifications", {})
    who = {
        "parent": "The parent answers from what they know.",
        "coached": "The parent checks this themselves, following instructions.",
    }
    out = {}
    for sign, spec in engine.signs.items():
        rules: list[dict] = []
        pages: set[int] = set()
        for module in engine.modules:
            if module.get("gated_by") == sign:
                area = module["id"].split("_")[0]
                if not any(r.get("area") == area for r in rules):
                    src = module.get("source", "")
                    rules.append(
                        {
                            "name": f"A yes opens the {area} questions",
                            "area": area,
                            "colour": None,
                            "source": src,
                            "page": _first_page(src),
                        }
                    )
            for c in module["classifications"]:
                if sign in _cond_signs(c["when"], engine):
                    src = c.get("source") or module.get("source", "")
                    rules.append(
                        {
                            "name": plain.get(c["name"], c["name"].replace("_", " ").title()),
                            "colour": c["colour"],
                            "source": src,
                            "page": _first_page(src),
                        }
                    )
        for r in rules:
            if r["page"]:
                pages.add(r["page"])
        out[sign] = {
            "question": " ".join(spec.get("question", "").split()),
            "records": display.get("signs", {}).get(sign)
            or " ".join(spec.get("means", "").replace("TRUE if ", "").split()),
            "who": who.get(spec.get("reportable"), ""),
            "rules": rules,
            "pages": sorted(pages),
        }
    return out


def _first_page(source: str) -> int | None:
    m = _PAGE.search(source or "")
    return int(m.group(1)) if m else None


def _as_told(story: dict, a, finished: bool) -> dict:
    """The case page's headline is the outcome the family was told, like everything else on the
    staff pages; the rest of the story is worked from the answers."""
    told = a["colour"]
    if finished and told in dt._TIER_PLAIN and story["headline"]["colour"] != told:
        story["headline"].update(colour=told, text=dt._TIER_PLAIN[told])
    return story


def path(engine, store, assessment_id: str) -> dict | None:
    """What one conversation did: each question in the order it was
    answered, the answer, how it was obtained, the findings and outcome."""
    a = store.db.execute("SELECT * FROM assessment WHERE id=?", (assessment_id,)).fetchone()
    if a is None:
        return None
    rows = store.db.execute(
        """SELECT name, value, source, evidence, recorded_at FROM fact
            WHERE assessment_id=? ORDER BY recorded_at, rowid""",
        (assessment_id,),
    ).fetchall()
    facts = {r["name"]: json.loads(r["value"]) for r in rows}
    sources = {r["name"]: r["source"] for r in rows}
    evidence = {r["name"]: r["evidence"] for r in rows}
    how = engine.rules.get("display", {}).get("sources", {})

    # Steps in the order the guideline asks them. Anything read from the
    # parent's first message is saved before the questions start, so save
    # order would zig-zag; the "how" line still says it came from their words.
    position = {}
    for i, n in enumerate(graph(engine)["nodes"]):
        if n["id"].startswith("q:"):
            position[n["id"][2:]] = (n["x"], n["y"], i)
    rows = sorted(rows, key=lambda r: position.get(r["name"], (-1, -1, -1)))

    # Answers the family took back with "go back", and what they were first.
    changed: dict = {}
    for a_ in store.db.execute(
        "SELECT detail FROM audit WHERE action='answer_undone' AND detail LIKE ?", (assessment_id + " %",)
    ).fetchall():
        name, _, was = a_["detail"].split(" ", 1)[1].partition("=")
        changed.setdefault(name, was)

    steps = []
    for r in rows:
        spec = engine.signs.get(r["name"])
        if spec is None:
            continue  # immunisation and other non-rule facts
        value = facts[r["name"]]
        steps.append(
            {
                "sign": r["name"],
                "question": _q(engine, r["name"]),
                "answer": (
                    f"{value:g} months"
                    if r["name"] == "age_months" and value is not None
                    else dt._answer_word(spec, value)
                ),
                "present": (bool(value) if spec.get("type") == "bool" and value is not None else None),
                "unsure": value is None,
                "how": how.get(r["source"], r["source"]),
                "quote": r["evidence"],
                "at": r["recorded_at"],
                "changed_from": (
                    dt._answer_word(spec, json.loads(changed[r["name"]])) if r["name"] in changed else None
                ),
            }
        )

    chat = _annotated_chat(engine, store, assessment_id, rows, facts)

    result = engine.classify(facts, sources)
    findings = [{"name": f.name, "colour": f.colour, "certain": f.certain} for f in result.findings]
    finished = a["state"] == "complete"
    return {
        "id": assessment_id,
        "state": a["state"],
        "steps": steps,
        "findings": findings,
        # What the family was told, as on the list; a check still under way: so far.
        "outcome": a["colour"] if finished else result.colour,
        "rules_version": a["rules_version"],
        "finished": finished,
        "story": _as_told(dt.story(engine, facts, sources, evidence, None, finished=finished), a, finished),
        "immunisation": facts.get("immunisation_up_to_date", "not asked"),
        "chat": chat,
        "checkins": [
            {
                "status": c["status"],
                "due_at": c["due_at"],
                "sent_at": c["sent_at"],
                "answered_at": c["answered_at"],
                "outcome": c["outcome"],
                "note": c["note"],
                "answers": [
                    {
                        "question": q["text"].replace("{name}", "the child"),
                        "answer": {True: "Yes", False: "No", None: "Not sure"}[c["answers"][q["key"]]],
                    }
                    for q in c["questions"]
                    if q["key"] in c["answers"]
                ],
            }
            for c in (store.checkins_for(assessment_id) if hasattr(store, "checkins_for") else [])
        ],
        # Shown on the case so a move is never silent, and taken from the Audit Log rather
        # than kept beside the record, so there is only one account of it.
        "moves": movecase.moves(store, assessment_id),
        "siblings": movecase.siblings(store, assessment_id),
    }


# A parent's "Show picture" (tapped or typed) is a request, not an answer.
_PICTURE_ASKS = {"show picture", "show the picture", "show me the picture", "picture", "photo", "image"}


def _norm(t: str) -> str:
    return " ".join((t or "").lower().replace("\u2019", "'").split())


def _sign_value(spec: dict, value) -> str:
    """Whether the SIGN is present, to go with the sign's own phrase.
    Not the parent's word: "yes" to "is your child drinking normally?"
    means "cannot drink: no"."""
    if value is None:
        return "not sure"
    if spec.get("type") == "number":
        return f"{value:g}"
    return "yes" if value else "no"


def _annotated_chat(engine, store, assessment_id, rows, facts) -> list[dict]:
    """The conversation as it was had, each parent message marked with what
    was taken from it: the answer to the question it replied to."""
    if not hasattr(store, "messages"):
        return []
    phrase = engine.rules.get("display", {}).get("signs", {})
    asks = {" ".join(spec.get("question", "").split()): sign for sign, spec in engine.signs.items()}
    by_name = {r["name"]: r for r in rows}
    used_quotes = set()
    out = []
    offered: list[dict] = []  # every button sent since the parent last wrote
    last: list[dict] = []  # the buttons on the latest message (a list of children)
    for m in store.messages(assessment_id):
        notes = []
        if m["direction"] == "out":
            last = list((m["data"] or {}).get("options") or [])
            # A question's picture or clip button rides on it (conversation._ask).
            offered = offered + last + list(((m["data"] or {}).get("offer") or {}).get("options") or [])
        shown = None
        if m["direction"] == "in":
            # A tap arrives as the button's id ("show picture" for both picture and video) or,
            # on a list of children, its position ("1"): show the words the parent tapped.
            raw = (m["text"] or "").strip()
            if raw.isdigit() and 1 <= int(raw) <= len(last) and last[int(raw) - 1].get("label"):
                m = {**m, "text": str(last[int(raw) - 1]["label"])}
            else:
                shown = next(
                    (str(o["label"]) for o in reversed(offered) if o.get("label") and str(o.get("id")) == raw), None
                )
            offered = []
            text = _norm(m["text"])
            pending = (m["data"] or {}).get("pending")
            if text in _PICTURE_ASKS:
                pass  # asked to see the picture: not an answer
            elif pending in by_name and pending in engine.signs:
                r = by_name[pending]
                spec = engine.signs[pending]
                notes.append(
                    {
                        "kind": "model" if r["source"] == "extracted" else "answer",
                        "label": phrase.get(pending, str(pending).replace("_", " ")),
                        "value": _sign_value(spec, facts.get(pending)),
                    }
                )
                if r["evidence"]:
                    used_quotes.add(pending)
            for name, r in by_name.items():
                if r["source"] != "extracted" or name in used_quotes or name == pending or not r["evidence"]:
                    continue
                if _norm(r["evidence"]) in text and name in engine.signs:
                    used_quotes.add(name)
                    notes.append(
                        {
                            "kind": "model",
                            "label": phrase.get(name, name.replace("_", " ")),
                            "value": _sign_value(engine.signs[name], facts.get(name)),
                            "quote": r["evidence"],
                        }
                    )
        if m["direction"] == "in" and (m["data"] or {}).get("to_doctor"):
            notes.append(
                {"kind": "doctor", "label": "Reply to " + m["data"]["to_doctor"], "value": "not read by the chatbot"}
            )
        sign = asks.get(" ".join((m["text"] or "").split())) if m["direction"] == "out" else None
        if shown:
            m = {**m, "text": shown}
        out.append({**m, "notes": notes, **({"sign": sign} if sign else {})})
    return out


# ----------------------------------------------------------------------
# Staff control
# ----------------------------------------------------------------------


def _where(store, assessment_id: str):
    """The household, and the channel and sender to reach it on, for an
    assessment - taken from the conversation itself."""
    row = store.db.execute(
        """SELECT c.household_id FROM assessment a JOIN child c ON c.id = a.child_id
            WHERE a.id=?""",
        (assessment_id,),
    ).fetchone()
    if row is None:
        return None
    last = store.db.execute(
        """SELECT channel, sender_id FROM message WHERE assessment_id=?
            ORDER BY id DESC LIMIT 1""",
        (assessment_id,),
    ).fetchone()
    return row["household_id"], (last["channel"] if last else None), (last["sender_id"] if last else None)


# The actions staff take on any programme's case (src/shalamar/cases.py): stop the chatbot for a
# family and send one of its agreed messages, resume it, and the doctor's chat below. Each acts on
# where the family is (`reach`: household, channel, number) with the case's chatbot's own words
# (its description). `case` is the case; a paediatric case's messages are shown in its chat.


def _log_ref(case) -> str | None:
    """The paediatric check a message belongs to, for its chat; none for another programme."""
    from shalamar import programmes

    return case.ref if case.programme == programmes.PAEDIATRICS else None


def _named(case) -> str:
    """How a case is named in the Audit Log's own entries: a paediatric check by its id, as
    before; another programme's by its case number."""
    return _log_ref(case) or case.number


def stop(store, case, reach, described, message_id: str | None, by: str = "admin") -> dict:
    """Stop the assistant for this family, optionally sending one of the
    agreed staff messages. The family's later messages are kept, not answered."""
    if reach is None:
        return {"error": "no such assessment"}
    if not described.stopped_line:
        return {"error": "This chatbot cannot be stopped for one family."}
    household, channel, sender = reach
    text = None
    if message_id:
        text = next((m["text"] for m in described.staff_messages if m["id"] == message_id), None)
        if text is None:
            return {"error": "unknown message"}
        if not channel:
            return {"error": "no channel to reach this family on"}
    store.hold(household, by=by, note=message_id or "")
    # The family is told at once, politely, that the chatbot is not available to them,
    # never left with silence. Once per stop.
    notice = None
    if channel and store.record_notice("family", store.held(household)["at"], channel, sender):
        notice = described.stopped_line
        _tell(store, channel, sender, notice, _log_ref(case))
    if text:
        store.queue_out(channel, sender, text)
        store.log_message(
            channel, sender, "out", kind="staff", text=text, data={"by": by}, assessment_id=_log_ref(case)
        )
        store.mark_seen(household)
    store.audit(
        "staff_stopped",
        channel=channel or "",
        sender_id=sender or "",
        detail=f"{_named(case)} by {by}" + (f" sent {message_id}" if text else " silently"),
        actor=by,
    )
    return {"ok": True, "sent": text, "notice": notice}


def _tell(store, channel: str, sender: str, text: str, assessment_id: str | None) -> None:
    """A chatbot notice (not available / available again), sent the way staff messages
    are and shown in the chat as the chatbot's."""
    store.queue_out(channel, sender, text)
    store.log_message(
        channel, sender, "out", kind="note", text=text, data={"notice": True}, assessment_id=assessment_id
    )


def send(store, case, reach, described, message_id: str, by: str = "admin") -> dict:
    """One of the agreed staff messages, to a family already stopped."""
    if reach is None:
        return {"error": "no such assessment"}
    household, channel, sender = reach
    text = next((m["text"] for m in described.staff_messages if m["id"] == message_id), None)
    if text is None:
        return {"error": "unknown message"}
    if not channel:
        return {"error": "no channel to reach this family on"}
    if not store.held(household):
        store.hold(household, by=by, note=message_id)
    store.queue_out(channel, sender, text)
    store.log_message(channel, sender, "out", kind="staff", text=text, data={"by": by}, assessment_id=_log_ref(case))
    store.mark_seen(household)
    store.audit(
        "staff_message", channel=channel, sender_id=sender, detail=f"{_named(case)} {message_id} by {by}", actor=by
    )
    return {"ok": True, "sent": text}


def resume(store, case, reach, described, by: str = "admin") -> dict:
    if reach is None:
        return {"error": "no such assessment"}
    household, channel, sender = reach
    hold = store.held(household)
    store.release(household)
    # Every number that was told it is not available is told, once, that it is again.
    if hold and described.resumed_line:
        for n in store.notices("family", hold["at"]):
            _tell(
                store,
                n["channel"],
                n["sender_id"],
                described.resumed_line,
                _current_assessment(store, n["channel"], n["sender_id"]) or _log_ref(case),
            )
            store.clear_notices("family", hold["at"], n["channel"], [n["sender_id"]])
    store.audit(
        "staff_resumed", channel=channel or "", sender_id=sender or "", detail=f"{_named(case)} by {by}", actor=by
    )
    return {"ok": True}


def _current_assessment(store, channel: str, sender: str) -> str | None:
    state = store.get_conversation(channel, sender)
    return state.get("assessment_id") if state else None


# ----------------------------------------------------------------------
# The chatbot paused for every family at once (System status), e.g. for server
# maintenance, a problem found in the clinical rules, or the pilot paused. Families
# who write are told once it is not available; emergencies are still answered.
# ----------------------------------------------------------------------


MAX_PAUSE_NOTE = 300


def pause_everyone(engine, store, reason: str, by: str, note: str = "") -> dict:
    reasons = {r["id"]: r for r in engine.rules["availability"]["pause_reasons"]}
    note = " ".join((note or "").split())
    if reason not in reasons:
        return {"error": "Choose a reason."}
    if reasons[reason].get("needs_note") and not note:
        return {"error": "Say why the chatbot is being paused."}
    if len(note) > MAX_PAUSE_NOTE:
        return {"error": f"Keep the note under {MAX_PAUSE_NOTE} characters."}
    if store.paused_all():
        return {"error": "The chatbot is already paused for everyone."}
    store.pause_all(by=by, reason=reason, note=note)
    why = reasons[reason]["label"] + (f" ({note})" if note else "")
    store.audit("paused_all", detail=f"{why} by {by}", actor=by)
    return {"ok": True, "paused": pause_state(engine, store)}


def resume_everyone(engine, store, by: str) -> dict:
    was = store.resume_all()
    if was is None:
        return {"error": "The chatbot is not paused."}
    told = store.notices("all", was["at"])
    for n in told:
        _tell(
            store,
            n["channel"],
            n["sender_id"],
            engine.rules["availability"]["resumed_all"],
            _current_assessment(store, n["channel"], n["sender_id"]),
        )
        store.clear_notices("all", was["at"], n["channel"], [n["sender_id"]])
    store.audit("resumed_all", detail=f"by {by}, {len(told)} famil{'y' if len(told) == 1 else 'ies'} told", actor=by)
    return {"ok": True, "told": len(told)}


def pause_state(engine, store) -> dict:
    """For System status: whether it is paused, since when, by whom and why."""
    reasons = [{"needs_note": False, **r} for r in engine.rules["availability"]["pause_reasons"]]
    p = store.paused_all()
    if p:
        label = next((r["label"] for r in reasons if r["id"] == p["reason"]), p["reason"])
        p = {**p, "reason_label": label, "wrote": len(store.notices("all", p["at"]))}
    return {"paused": p, "reasons": reasons}


# ----------------------------------------------------------------------
# A doctor talking to a family directly (free text). Unlike Stop, the chatbot
# keeps running: the family's replies to the doctor go to the doctor, and
# answers to the chatbot's own questions still go to the chatbot.
# ----------------------------------------------------------------------

DOCTOR_MINUTES = 15
MAX_DOCTOR_TEXT = 1000


def doctor_message(store, case, reach, text: str, by: str) -> dict:
    from datetime import datetime, timedelta

    text = (text or "").strip()
    if not text:
        return {"error": "Type a message first."}
    if len(text) > MAX_DOCTOR_TEXT:
        return {"error": f"Please keep it under {MAX_DOCTOR_TEXT} characters."}
    if reach is None:
        return {"error": "no such assessment"}
    _household, channel, sender = reach
    if not channel:
        return {"error": "no channel to reach this family on"}
    if channel == "whatsapp":
        last = store.last_inbound(channel, sender)
        now = datetime.now(UTC)
        if not last or now - datetime.fromisoformat(last) > timedelta(hours=24):
            return {
                "error": "The family last wrote more than 24 hours ago. WhatsApp only allows an "
                "approved template then, so please phone them."
            }
    # Never the staff member's name (families would otherwise ask for that doctor).
    # Staff still see who sent it, on the case and in the audit log.
    urdu_family = getattr(store, "family_language", lambda *_: None)(sender) == "ur"
    shown = f"{'شالامار ہسپتال' if urdu_family else 'Shalamar Hospital'}: {text}"
    store.queue_out(channel, sender, shown)
    store.log_message(channel, sender, "out", kind="doctor", text=shown, data={"by": by}, assessment_id=_log_ref(case))
    until = (datetime.now(UTC) + timedelta(minutes=DOCTOR_MINUTES)).isoformat(timespec="seconds")
    store.set_doctor(channel, sender, by, until)
    store.audit("doctor_message", channel=channel, sender_id=sender, detail=f"{_named(case)} by {by}", actor=by)
    return {"ok": True, "until": until}


def doctor_end(store, case, reach, by: str, rules: dict | None = None) -> dict:
    """`rules`: the paediatric chatbot's, for its "the questions come back" note mid-check."""
    if reach is None:
        return {"error": "no such assessment"}
    _, channel, sender = reach
    if channel:
        store.finish_doctor(channel, sender)
        state = store.get_conversation(channel, sender) if _log_ref(case) else None
        if state and state.get("stage") not in (None, "done") and rules is not None:
            # Mid-check: say so, and that their next message brings the questions back.
            note = rules["doctor_chat"]["ended"].format(by=by)
            store.queue_out(channel, sender, note)
            store.log_message(channel, sender, "out", kind="note", text=note, assessment_id=_log_ref(case))
    store.audit(
        "doctor_ended", channel=channel or "", sender_id=sender or "", detail=f"{_named(case)} by {by}", actor=by
    )
    return {"ok": True}


def alert_list(store, admin: bool = True, staff_id: str | None = None, programmes: set[str] | None = None) -> dict:
    """Alerts; those meant for administrators only (for_role 'admin') when `admin`, and
    those addressed to one person (for_staff) only to `staff_id`; only those of `programmes`."""
    rows = store.alerts(60, admin=admin, staff_id=staff_id, programmes=programmes)
    for r in rows:
        r["family"] = _who("phone", r.get("sender_id") or "")
        r["case"] = r.get("case_ref") or r.get("assessment_id")
    return {"unseen": store.unseen_alerts(admin=admin, staff_id=staff_id, programmes=programmes), "alerts": rows}
