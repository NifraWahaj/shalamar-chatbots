"""The ten signs the IMNCI booklet puts in a pink box ("Refer URGENTLY to hospital"), each on its own: a
yes, with everything else as well as can be, is always Emergency.

    uv run pytest tests/features/test_ten_urgent_signs.py

Booklet pages: stridor p.5; stiff neck and the six signs of severe dengue p.7; tender swelling behind the
ear p.8; swelling of both feet p.9. (The booklet never says "not sure"; the rulebook takes it as a yes for
these, the careful reading.)
"""

import pytest
from helpers import e, run_to_outcome

from shalamar_paediatrics.conversation.flow import Conversation
from shalamar_paediatrics.store import SQLiteStore

# Each sign, with the main symptom that opens its question.
COUGH, FEVER, EAR = {"cough_or_difficult_breathing": True}, {"fever": True, "temperature_f": 101}, {"ear_problem": True}
SIGNS = {
    "stridor": COUGH,
    "stiff_neck": FEVER,
    "dengue_tummy_pain": FEVER,
    "dengue_keeps_vomiting": FEVER,
    "dengue_bleeding_nose_gums": FEVER,
    "dengue_blood_stool_vomit": FEVER,
    "dengue_black_stool_vomit": FEVER,
    "dengue_skin_spots": FEVER,
    "tender_swelling_behind_ear": EAR,
    "oedema_both_feet": {},
}


@pytest.mark.parametrize("sign", SIGNS)
def test_a_yes_alone_is_an_emergency(tmp_path, sign):
    conv = Conversation(e, SQLiteStore(tmp_path / "ten.db"), require_enrolment=False)
    out = run_to_outcome(conv, "ten", {**SIGNS[sign], sign: True})
    assert next(r for r in out if r.kind == "result").data["colour"] == "pink"


def test_the_same_checks_without_them_are_not(tmp_path):
    for i, symptom in enumerate((COUGH, FEVER, EAR)):
        conv = Conversation(e, SQLiteStore(tmp_path / f"{i}.db"), require_enrolment=False)
        out = run_to_outcome(conv, "ten", symptom)
        assert next(r for r in out if r.kind == "result").data["colour"] != "pink"
