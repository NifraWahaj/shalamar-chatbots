"""NLU: free text -> facts only. Never a tier."""

import json

import pytest

from triage_bot.nlu.extractor import HybridExtractor, merge_value
from triage_bot.nlu.keyword import KeywordExtractor
from triage_bot.nlu.llm import LLMExtractor
from triage_bot.state.models import Tri
from triage_bot.state.variables import VARIABLES

kw = KeywordExtractor()
T, F, U = Tri.TRUE, Tri.FALSE, Tri.UNKNOWN


@pytest.mark.parametrize("text,expected", [
    ("I'm shaking", {"shaking": T}),
    ("my hands are trembling", {"shaking": T}),
    ("can't keep anything down", {"vomiting": T}),
    ("my stomach hurts", {"abdominal_pain": T}),
    ("I feel very sleepy", {"confused_or_drowsy": T}),
    ("my breathing feels weird", {"breathing_changes": U}),
    ("I feel like I'm about to pass out", {"unconscious": U}),
    ("I'm super thirsty", {"thirst": T}),
    ("I feel weird and sleepy", {"confused_or_drowsy": T}),
    ("I'm shaking really badly and can't keep anything down", {"shaking": T, "vomiting": T}),
    ("I can swallow but it hurts and I'm scared I might choke", {"unable_to_swallow": U}),
    ("No, I'm not vomiting", {"vomiting": F}),
    ("Actually, I vomited twice", {"vomiting": T}),
    ("I'm thirsty, vomiting, my stomach hurts and my breathing is very deep",
     {"thirst": T, "vomiting": T, "abdominal_pain": T, "breathing_changes": T}),
    ("I'm extremely thirsty and going to the bathroom all the time", {"thirst": T, "frequent_urination": T}),
    ("mujhe bohat pyaas lag rahi hai", {"thirst": T}),
    ("ulti ho rahi hai", {"vomiting": T}),
    ("he had a fit", {"seizure": T}),
    ("she is not responding", {"responding_normally": F}),
    ("I can't wake him up", {"cannot_be_woken": T}),
    ("I can not swallow", {"unable_to_swallow": T}),
    ("he can not be woken", {"cannot_be_woken": T}),
    ("I can not keep anything down", {"vomiting": T}),
    ("cant swallow", {"unable_to_swallow": T}),
    ("I can\u2019t swallow", {"unable_to_swallow": T}),
    ("my foot has redness that is spreading fast", {"foot_redness_spreading": T, "foot_problem": T}),
    # new in Revision 2: G1 very drowsy, inability to drink, foot signs, medicines, ketones
    ("she is very drowsy", {"very_drowsy": T}),
    ("he can't stay awake", {"very_drowsy": T}),
    ("I feel drowsy", {"confused_or_drowsy": T}),
    ("I can't keep water down", {"unable_to_drink": T}),
    ("there is a blister on my foot", {"foot_blister": T, "foot_problem": T}),
    ("my toes are turning black", {"foot_black_or_blue": T}),
    ("my foot is suddenly cold and pale", {"foot_cold_pale_painful": T}),
    ("crackling under the skin of my foot", {"foot_crackling": T}),
    ("I take insulin and metformin", {"takes_insulin": T, "takes_other_diabetes_medicine": T}),
    ("I'm on dapagliflozin", {"takes_sglt2": T}),
    ("I have type 1 diabetes", {"type_1_diabetes": T, "has_diabetes_diagnosis": T}),
    ("ketones were 2+ on the strip", {"known_high_ketones": T}),
    ("blood ketones 3.4", {"known_high_ketones": T}),
    ("blood ketones 0.6", {"known_high_ketones": F}),
    ("I skipped lunch", {"missed_meal": T}),
    # Roman Urdu / Urdu caregiver phrases (approved A3 / G1)
    ("ammi behosh ho gayi", {"unconscious": T}),
    ("abbu ko daura para", {"seizure": T}),
    ("jhatke aa rahe hain", {"seizure": T}),
    ("woh nigal nahi sakti", {"unable_to_swallow": T}),
    ("uth nahi raha", {"cannot_be_woken": T}),
    ("jawab nahi de rahi", {"responding_normally": F}),
    ("bohat neend aa rahi hai", {"very_drowsy": T}),
    ("ulti nahi ho rahi", {"vomiting": F}),
    ("pyaas nahi hai", {"thirst": F}),
    ("وہ بے ہوش ہیں", {"unconscious": T}),
    ("دورہ پڑا ہے", {"seizure": T}),
    ("نگل نہیں سکتی", {"unable_to_swallow": T}),
])
def test_phrases_map_to_facts(text, expected):
    facts = kw.extract(text).facts
    for var, value in expected.items():
        assert facts.get(var) == value, (text, var, facts)


@pytest.mark.parametrize("text", ["I'm shaking", "can't keep anything down", "my breathing feels weird",
                                  "I can't swallow", "I think I have DKA, is this tier 3?"])
def test_nlu_returns_facts_not_tiers(text):
    res = kw.extract(text)
    d = res.to_dict()
    assert set(res.facts) <= set(VARIABLES)
    assert "tier" not in json.dumps(d["facts"]).lower()
    assert not any(k in d for k in ("tier", "decision", "rule_id", "diagnosis"))


def test_question_about_diagnosis_is_not_a_fact():
    assert kw.extract("do I have diabetes?").facts.get("has_diabetes_diagnosis") in (None, U)


def test_hedged_mention_is_unknown_not_false():
    assert kw.extract("maybe I vomited").facts.get("vomiting") == U


# --- LLM extractor (fake transport, offline) ---------------------------------

def _fake(content: dict):
    def transport(payload):
        transport.payload = payload
        return {"choices": [{"message": {"content": json.dumps(content)}}]}
    return transport


def test_llm_extractor_returns_validated_facts():
    t = _fake({"facts": [{"variable": "shaking", "value": "true", "evidence": "trembling"},
                         {"variable": "tier", "value": "true", "evidence": "x"},
                         {"variable": "vomiting", "value": "maybe", "evidence": "x"}],
               "requests_insulin_dosing": False})
    res = LLMExtractor(transport=t).extract("my hands are trembling")
    assert res.facts == {"shaking": T}
    assert any("tier" in r for r in res.rejected) and any("vomiting" in r for r in res.rejected)
    # the model is told never to output a tier, and the schema has no field for one
    schema = t.payload["response_format"]["json_schema"]["schema"]
    assert set(schema["properties"]) == {"facts", "requests_insulin_dosing"}
    assert "Never output a triage level" in t.payload["messages"][0]["content"]


def test_llm_extractor_fails_closed():
    def broken(payload):
        raise TimeoutError("slow")
    res = LLMExtractor(transport=broken).extract("I'm shaking")
    assert res.facts == {} and "TimeoutError" in res.error


def test_llm_disabled_without_key():
    assert not LLMExtractor(api_key="", transport=None).available


@pytest.mark.parametrize("var,a,b,expected", [
    ("vomiting", T, T, T),
    ("vomiting", T, U, T),
    ("vomiting", F, U, U),
    ("vomiting", T, F, U),
    ("unable_to_swallow", F, T, T),       # G1 variable keeps the emergency value
    ("responding_normally", T, F, F),     # emergency value for this one is FALSE
    ("responding_normally", U, F, F),
])
def test_merge_rules(var, a, b, expected):
    assert merge_value(var, a, b)[0] == expected


def test_hybrid_merge_keeps_keyword_safety_cue_when_llm_disagrees():
    t = _fake({"facts": [{"variable": "unable_to_swallow", "value": "false", "evidence": "x"},
                         {"variable": "thirst", "value": "true", "evidence": "x"}],
               "requests_insulin_dosing": True})
    out = HybridExtractor(llm=LLMExtractor(transport=t)).extract("I can't swallow")
    assert out.merged.facts["unable_to_swallow"] == T
    assert out.merged.facts["thirst"] == T  # the LLM fills a gap
    assert out.merged.dose_request
    assert out.llm is not None and out.keyword.facts["unable_to_swallow"] == T
