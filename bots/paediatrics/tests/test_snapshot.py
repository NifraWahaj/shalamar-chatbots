"""Snapshot: no rule outcome changed by accident. About 2,000 machine-made children (every sign
alone, every sign "not sure", every pair of signs, every numeric cut-off) are compared with the
saved snapshot in tests/data/snapshot.json. After an intended rule change, check what changed
with `python3 bots/paediatrics/tools/make_snapshot.py`, then save it with `--update`."""

import json

import make_snapshot


def test_no_outcome_changed_since_the_snapshot():
    saved = json.loads(make_snapshot.SNAPSHOT.read_text(encoding="utf-8"))
    diff = make_snapshot.differences(make_snapshot.answers(), saved)
    assert not diff, (
        f"{len(diff)} children now get a different answer. If the rule change was intended, "
        f"check them and run: python3 bots/paediatrics/tools/make_snapshot.py --update\n  " + "\n  ".join(diff[:25])
    )
