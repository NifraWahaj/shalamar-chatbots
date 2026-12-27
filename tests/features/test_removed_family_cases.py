"""Who took a case goes with the family it was about, whichever name it was kept under, and another
chatbot's case with the same id stays (review K3, 23 Dec 2026).

    uv run pytest tests/features/test_removed_family_cases.py
"""

from __future__ import annotations

import pytest
from platform_phone import PHONE, Phone

from shalamar import cases


@pytest.mark.parametrize("says", ["its programme", "its codes"])
def test_the_case_and_no_other(check, tmp_path, monkeypatch, says):
    phone = Phone(tmp_path, monkeypatch)
    phone.ready({"sample", "other"})
    store = phone.store
    cases.number_of(store, "other", "an earlier case")  # so the two numbers differ
    mine, theirs = (cases.number_of(store, p, "case-1") for p in ("sample", "other"))
    for ref in (mine, theirs, "case-1"):
        store.set_assignment(ref, assignee_id="d1", assignee_name="Dr A", status="assigned")
    whose = {"programme": "sample"} if says == "its programme" else {"codes": [("sample", "s-sample")]}
    store.on_forget(lambda homes, numbers: {"cases": ["case-1"], **whose})
    store.forget_phone(PHONE)
    check("only the other chatbot's is left", [r for r in (mine, theirs, "case-1") if store.assignment(r)], [theirs])
