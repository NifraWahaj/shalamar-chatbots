"""
The Maaboli dataset: phrases families use for a child's symptoms (knowledge/maaboli_phrases.yaml).

    uv run pytest bots/paediatrics/tests/features/test_maaboli_dataset.py

A first message that holds one of its phrases is understood as being about the child's health, so the family
is not asked again. A phrase of its danger group is an Emergency at any step, unless it is denied, long past or
listed as not yet one. The dataset never answers a question.
"""

import ast
from pathlib import Path

import yaml
from helpers import e

from shalamar_paediatrics.paths import KNOWLEDGE
from shalamar_paediatrics.reading import dataset
from shalamar_paediatrics.reading.symptoms import about_health

PACKAGE = Path(dataset.__file__).resolve().parents[1]


def test_a_phrase_of_the_dataset_is_about_health(check):
    for text in ["Saa charheya hoya", "عام زکام ہے", "he has a throat infection", "andar dhasi hui ankhein hain"]:
        check(f"{text!r} is about health", about_health(e, text), True)
    for text in ["its raining today", "hello how are you", "kal match hai", "آج موسم اچھا ہے", "ok thanks"]:
        check(f"{text!r} is not", about_health(e, text), False)


def test_a_phrase_is_found_as_whole_words_only(check):
    check("inside a sentence", dataset.in_dataset("since morning he has a common cold and is tired"), True)
    check("not inside a longer word", dataset.in_dataset("he has an uncommon coldness"), False)


def test_every_phrase_keeps_its_review_status(check):
    listed = yaml.safe_load((KNOWLEDGE / "maaboli_phrases.yaml").read_text(encoding="utf-8"))
    check("the label", listed["label"], "Maaboli dataset")
    missing = [p["id"] for p in listed["phrases"] if not (p.get("native_review") and p.get("clinical_review"))]
    check("phrases with no review status", missing, [])


def test_a_danger_phrase_is_an_emergency(check):
    for text in [
        "he has breathing difficulties",
        "Saa charheya hoya",
        "سانس میں دشواری ہے",
        "chest indrawing since morning",
    ]:
        check(f"{text!r} is an emergency", dataset.emergency(text) is not None, True)
    for text in ["breathing difficulties nahi hain", "سانس میں دشواری نہیں", "he had epileptic seizures last year"]:
        check(f"{text!r} is denied or long past", dataset.emergency(text), None)
    for text in ["he has a common cold", "عام زکام ہے", "he refuses to drink", "سستی", "he cannot feed himself yet"]:
        check(f"{text!r} is not one", dataset.emergency(text), None)


def test_only_the_reading_of_health_and_the_emergency_step_use_it(check):
    """No other file uses the dataset: above all not the answers to questions."""
    users = sorted(
        str(p.relative_to(PACKAGE)).replace("\\", "/")
        for p in PACKAGE.rglob("*.py")
        if p.name != "dataset.py"
        and any(
            isinstance(n, ast.ImportFrom)
            and ((n.module or "").endswith("reading.dataset") or any(a.name == "dataset" for a in n.names))
            for n in ast.walk(ast.parse(p.read_text(encoding="utf-8")))
        )
    )
    check("files that use the dataset", users, ["conversation/steps/emergency.py", "reading/symptoms.py"])
