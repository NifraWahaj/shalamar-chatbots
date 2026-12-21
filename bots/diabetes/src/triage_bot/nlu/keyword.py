"""Deterministic keyword extractor (offline, no network).

It always runs, even when an LLM extractor is configured, so that the safety
cues (unconscious, seizure, can't wake up, not responding, can't swallow, very
drowsy, in English, Roman Urdu and Urdu script) are
never dependent on a model being available.

How a message is read:
  1. split into sentences, then into clauses ("and", "but", commas ...)
  2. match cue patterns clause by clause; a matched span is consumed so a
     later, more general cue cannot re-use it
  3. negation ("no", "not", "never", "nahi" ...) shortly before a negatable
     cue flips TRUE <-> FALSE ("I'm not vomiting" -> vomiting FALSE)
  4. hedging ("might", "maybe", "scared I might") before a cue gives UNKNOWN
     ("I'm scared I might choke" -> unable_to_swallow UNKNOWN)
  5. if one message gives a variable more than one value:
       - G1 variables keep the emergency value if it appears at all
         (approved G4: default to the higher-urgency tier)
       - an uncertain mention plus a clear TRUE gives TRUE
       - an uncertain mention plus FALSE gives UNKNOWN
         ("I can swallow but I'm scared I might choke")
       - TRUE and FALSE: the later statement wins, as it does across turns
         ("not vomiting ... actually I vomited twice"); recorded as a conflict

It returns facts only. It cannot return a tier.
"""

import re
from dataclasses import dataclass
from typing import Dict, List, Optional

from ..state.models import Tri
from ..state.variables import VARIABLES
from .schemas import ExtractionResult

_FOOT = r"\b(foot|feet|toes?|heels?|soles?|ankles?|paon|paaon|pairon)\b"
_NEGATORS = re.compile(r"\b(no|not|never|don'?t|doesn'?t|didn'?t|haven'?t|hasn'?t|isn'?t|aren'?t|wasn'?t|"
                       r"weren'?t|without|nahi|nahin|nope|neither|nor|none|denies)\b")
_HEDGES = re.compile(r"\b(might|may|maybe|perhaps|possibly|not sure|unsure|wonder\w*|afraid|scared|"
                     r"do i|am i|could i|think i)\b")


@dataclass(frozen=True)
class Cue:
    var: str
    value: str  # "true" | "false" | "unknown"
    pattern: re.Pattern
    negatable: bool = True
    requires_foot: bool = False  # the sentence must mention the foot
    excludes_foot: bool = False  # the sentence must NOT mention the foot


def _c(var, value, pattern, negatable=True, requires_foot=False, excludes_foot=False) -> Cue:
    if var not in VARIABLES or not VARIABLES[var].nlu_settable:
        raise ValueError(f"cue for unknown or parser-only variable {var}")
    return Cue(var, value, re.compile(pattern), negatable, requires_foot, excludes_foot)


# order matters: specific and already-negative phrases come first so that their
# span is consumed before a more general cue can match it
CUES: List[Cue] = [
    # --- global safety (G1 / A3), English, Roman Urdu and Urdu script ---
    _c("cannot_be_woken", "true", r"\b(can'?t|cannot|won'?t|unable to|not able to)\s+(wake|be woken|be awakened|"
                                   r"get (him|her|them) up)\b|\bnot waking( up)?\b|\bhard to wake\b|"
                                   r"\b(uth|utha|uthh|jaag|jag)\w*\s+(\w+\s+)?(nahi|nahin|nai)\s+(raha|rahi|rahe|sak\w*|pa\w*)\b|"
                                   r"(جاگ|اٹھ)\s*(نہیں|نھیں)", negatable=False),
    _c("responding_normally", "false", r"\b(not|isn'?t|is not|aren'?t|stopped|no longer)\s+respond\w*|"
                                       r"\bunresponsive\b|\bno response\b|"
                                       r"\b(jawab|jwab|response)\s+(nahi|nahin|nai)\s+(de|da|di)\w*|"
                                       r"جواب\s*(نہیں|نھیں)", negatable=False),
    _c("very_drowsy", "true", r"\b(very|extremely|really|so|too)\s+drowsy\b|\bcan'?t stay awake\b|"
                              r"\bcannot stay awake\b|\bkeeps? (falling|dozing) (asleep|off)\b|\bbarely awake\b|"
                              r"\b(bohat|bahut|bht|boht)\s+neend\b|\bghun+o+d\w*|\bghanood\w*|\bghunud\w*|"
                              r"غنودگی|بہت نیند", negatable=False),
    _c("responding_normally", "true", r"\b(responding normally|responding fine|awake and alert|fully awake)\b"),
    _c("unconscious", "unknown", r"\b(about to|going to|gonna|almost|might)\s+(pass out|faint)\b|"
                                  r"\bfeel(ing)?\s+(faint|like i'?m going to faint|like i'?m about to pass out)\b|"
                                  r"\bfeel(ing)? like i'?m (about to|going to) (pass out|faint)\b", negatable=False),
    _c("unconscious", "true", r"\b(unconscious|passed out|pass(es|ed)? out|fainted|blacked out|collapsed|"
                              r"lost consciousness|behosh\w*|be hosh)\b|\bhosh\s+(mein|main|me|mai)?\s*(nahi|nahin|nai)\b|"
                              r"\bhosh\s+kho\w*|بے\s*ہوش|ہوش\s*(میں)?\s*نہیں"),
    _c("seizure", "true", r"\b(seizures?|seizing|convuls\w*|fitting|had a fit|having a fit|has a fit|fits)\b|"
                          r"\b(daura|dora|dourah?|mirgi|jhatk\w*|jhatak\w*)\b|دورہ|دورے|جھٹک|مرگی"),
    _c("unable_to_swallow", "true", r"\b(can'?t|cannot|unable to|not able to|could not|couldn'?t)\s+swallow\w*|"
                                    r"\b(difficulty|trouble|problems?|hard)\s+(to\s+)?swallow\w*|\bchok(e|es|ing|ed)\b|"
                                    r"\b(nigal|nigl|nighal|nigla|nigli)\w*\s+(\w+\s+)?(nahi|nahin|nai|mushkil)\b|"
                                    r"نگل\w*\s*(نہیں|نھیں)|نگلنے میں",
       negatable=False),
    _c("unable_to_swallow", "false", r"\b(can|able to|could)\s+swallow\b"),

    # --- scenario A ---
    _c("hypo_treated_3x_still_low", "true", r"\b(3|three|teen)\s+(times|baar|bar)\b.*\b(still|abhi bhi|phir bhi)\s+"
                                            r"(low|lo|kam)\b|\bstill (low|lo)\b.*\b(3|three)\s+times\b", negatable=False),
    _c("missed_meal", "true", r"\b(miss(ed)?|skip(ped)?|delay(ed)?)\s+(a\s+|my\s+|his\s+|her\s+|the\s+)?(meal|breakfast|"
                              r"lunch|dinner|food|khana)\b|\b(didn'?t|did not|haven'?t|have not)\s+eat(en)?\b|"
                              r"\bkhana\s+(nahi|nahin)\s+khaya\b", negatable=False),
    _c("does_not_notice_hypos", "true", r"\b(don'?t|do not|can'?t|cannot|never|doesn'?t|does not)\s+"
                                        r"(notice|feel|recogni[sz]e|tell)\b.*\b(hypos?|lows?|going low|getting low|"
                                        r"dropping)\b|\bhypo unaware\w*", negatable=False),
    _c("does_not_notice_hypos", "false", r"\b(usually |always )?(notice|feel|can tell)\b.*\b(hypos?|going low|"
                                         r"getting low|dropping)\b"),
    _c("night_hypos", "true", r"\b(hypos?|lows?|low sugars?|low blood sugars?|episodes?)\b.*\b(at night|night-?time|"
                              r"overnight|while sleeping|in my sleep|raat)\b|\b(night|nocturnal)\s+(hypos?|lows?)\b"),
    _c("severe_past_hypo", "true", r"\b(severe|bad|serious|major)\s+(hypos?|lows?|low blood sugars?|episodes?)\b"),
    _c("recurrent_hypos", "true", r"\b(frequent|often|lots of|many|several|regular|recurring|keep having)\b.*"
                                 r"\b(hypos?|lows?|low sugars?|low blood sugars?|episodes)\b|"
                                 r"\bhypos?\b.*\b(often|frequently|all the time|a lot)\b"),
    _c("shaking", "true", r"\b(shak(y|ing|es|e|en)|trembl\w*|tremor\w*|shiver\w*|jittery|kaanp\w*|kanp\w*)\b"),
    _c("sweating", "true", r"\b(sweat\w*|clammy|pasin[ae]|paseen[ae])\b"),
    _c("hunger", "true", r"\b(hungry|hunger|starving|bhook\w*)\b"),
    _c("confused_or_drowsy", "true", r"\b(confus\w*|disorient\w*|sleepy|drowsy|drowsiness|groggy|"
                                     r"can'?t think (straight|clearly)|not thinking (straight|clearly))\b"),

    # --- scenario B ---
    _c("known_high_ketones", "false", r"\bketones?\b.*\b(normal|negative|fine|ok|okay|low|not high)\b", negatable=False),
    _c("known_high_ketones", "true", r"\bketones?\b.*\b(high|raised|elevated|positive)\b|"
                                     r"\b(high|raised|elevated|positive)\s+ketones?\b|\bketones?\b\D{0,20}[234]\s*\+",
       negatable=False),
    _c("fruity_breath", "true", r"\b(fruity|sweet|acetone|nail[- ]polish|pear drops?)\b.*\b(breath|smell\w*)\b|"
                                r"\bbreath\b.*\b(fruity|sweet|acetone|nail[- ]polish|pear drops?)\b"),
    _c("breathing_changes", "unknown", r"\bbreath\w*\b.*\b(weird|strange|funny|odd|off|different|not right|wrong)\b|"
                                       r"\bshort(ness)? of breath\b|\bbreathless\w*|\bcan'?t breathe\b",
       negatable=False),
    _c("breathing_changes", "true", r"\bbreath\w*\b.*\b(fast|faster|rapid\w*|quick\w*|deep\w*|heav\w*|hard)\b|"
                                    r"\b(fast|faster|rapid|quick|deep|deeper|heavy|heavier)\s+breath\w*|"
                                    r"\bpanting\b|\bgasping\b"),
    _c("unable_to_drink", "true", r"\b(can'?t|cannot|unable to|not able to)\s+(drink|keep\s+(water|fluids?|drinks?)\s+down)\b|"
                                  r"\b(pi|pee)\s+(nahi|nahin|nai)\s+(sak|pa)\w*|\bpani\s+(nahi|nahin)\s+pi\w*", negatable=False),
    _c("vomiting", "true", r"\b(can'?t|cannot)\s+keep\s+(anything|food|it)\s+down\b",
       negatable=False),
    _c("vomiting", "true", r"\b(vomit\w*|throw\w* up|threw up|puk(e|ed|es|ing)|being sick|ult[iy]\w*)\b"),
    _c("abdominal_pain", "true", r"\b(stomach|tummy|belly|abdomen|abdominal|pait)\b.*\b(pain\w*|hurt\w*|ache\w*|"
                                 r"aching|cramp\w*|dard|sore)\b|\b(pain\w*|hurt\w*|ache\w*|aching|cramp\w*|dard)\b.*"
                                 r"\b(stomach|tummy|belly|abdomen|abdominal)\b|\b(stomach|tummy|belly)ache\b"),
    _c("thirst", "true", r"\b(thirst\w*|pyaas\w*|pyas\w*)\b"),
    _c("frequent_urination", "true", r"\b(frequent\w*|constant\w*|always|keep|lots of)\b.*\b(urinat\w*|pee|peeing|"
                                     r"toilet|bathroom|washroom|loo|pishab|peshab)\b|\b(urinat\w*|pee|peeing|toilet|"
                                     r"bathroom|washroom|loo|pishab|peshab)\b.*\b(a lot|lots|often|frequent\w*|"
                                     r"all the time|constantly|more than usual|so much|again and again|many times|"
                                     r"every hour)\b|\bpolyuria\b"),
    _c("fatigue", "true", r"\b(tired\w*|fatigue\w*|exhaust\w*|no energy|low energy|worn out|thakan|thaka\w*|kamzori|weakness)\b"),
    _c("blurred_vision", "true", r"\bcan'?t see (clearly|properly|well)\b", negatable=False),
    _c("blurred_vision", "true", r"\b(blurr?\w*|fuzzy|hazy)\b.*\b(vision|eyes?|sight|see\w*)\b|"
                                 r"\b(vision|eyesight|sight)\b.*\b(blurr?\w*|fuzzy|hazy)\b"),

    # --- scenario C ---
    _c("has_diabetes_diagnosis", "false", r"\b(don'?t|do not|doesn'?t|does not)\s+have\s+(type\s*[12]\s+)?diabetes\b|"
                                          r"\bnot\s+(a\s+)?diabetic\b|\bnever (been )?diagnosed\b|\bno diabetes\b|"
                                          r"\bnot diagnosed\b|\bundiagnosed\b", negatable=False),
    _c("has_diabetes_diagnosis", "true", r"\b(have|has|got)\s+(type\s*[12]\s+)?diabetes\b|"
                                         r"\b(i'?m|i am|am|he'?s|she'?s|he is|she is)\s+(a\s+)?(type\s*[12]\s+)?"
                                         r"diabetic\b|\bdiagnosed with (type\s*[12]\s+)?diabetes\b|"
                                         r"\btype\s*[12]\s+diabet\w*|\bt[12]d\b"),
    _c("weight_loss", "true", r"\b(los(t|ing|e)|dropp\w*|drop)\s+(a lot of\s+|some\s+|so much\s+)?weight\b|"
                              r"\bweight loss\b|\bweight (is )?(dropping|going down)\b"),
    _c("foot_wound_not_healing_2wk", "true", r"\b(sores?|cuts?|wounds?|ulcers?|zakhm)\b.*\b(not heal\w*|won'?t heal|"
                                             r"isn'?t healing|aren'?t healing)\b.*\b(2|two|3|three|several|many)\s+weeks?\b|"
                                             r"\b(2|two|3|three)\s+weeks?\b.*\b(not heal\w*|isn'?t healing)\b",
       negatable=False, requires_foot=True),
    _c("foot_wound", "true", r"\b(sores?|cuts?|wounds?|ulcers?|zakhm|ghao|gash)\b", requires_foot=True),
    _c("slow_healing_sores", "true", r"\b(sores?|cuts?|wounds?|ulcers?|zakhm)\b.*\b(not heal\w*|slow\w* to heal|"
                                     r"won'?t heal|aren'?t healing|isn'?t healing|healing slowly|don'?t heal|"
                                     r"doesn'?t heal)\b", negatable=False, excludes_foot=True),
    _c("diarrhoea", "true", r"\b(diarrh?o?ea|diarrhea|loose (motions?|stools?)|runny (tummy|stomach)|dast\w*)\b"),
    _c("rapid_worsening", "true", r"\b(getting|got|becoming|going)\s+worse\s+(very\s+)?(quickly|fast|rapidly)\b|"
                                  r"\b(rapidly|quickly|fast)\s+(getting\s+)?worse\w*\b|\bworsening (quickly|fast|rapidly)\b"),
    _c("rapid_worsening", "unknown", r"\b(getting|got|becoming)\s+worse\b|\bworsening\b", negatable=False),

    # --- scenario D ---
    _c("foot_redness_spreading", "true", r"\bred\w*\b.*\bspread\w*|\bspread\w*\b.*\bred\w*", requires_foot=True),
    _c("foot_cold_pale_painful", "true", r"\bsuddenly\s+(gone\s+|become\s+|turned\s+)?(cold|freezing|thanda)\b|"
                                         r"\b(cold|freezing|thanda)\b.{0,20}\b(pale|white|blue)\b|"
                                         r"\b(pale|white|blue)\b.{0,20}\b(cold|freezing|thanda)\b", requires_foot=True),
    _c("foot_black_or_blue", "true", r"\b(black|blue|kala|neela)\w*\b|\bgangrene\b", requires_foot=True),
    _c("foot_new_severe_pain_numb", "true", r"\bnumb\w*\b.*\b(severe|bad|terrible|sharp)\s+pain\b|"
                                            r"\b(severe|bad|terrible|sharp)\s+pain\b.*\bnumb\w*\b", requires_foot=True),
    _c("foot_crackling", "true", r"\b(crackl\w*|crunch\w*|crepitus)\b", requires_foot=True),
    _c("foot_generally_unwell", "true", r"\b(generally unwell|feel(ing)? (unwell|ill|sick)|tabiyat\s+(kharab|theek nahi))\b",
       requires_foot=True),
    _c("foot_colour_change", "true", r"\b(turn\w*|gone|going|looks?|is)\s+(purple|pale|white|dark|grey|gray)\b|"
                                     r"\bcolou?r\b.*\b(different|chang\w*)\b", requires_foot=True),
    _c("foot_blister", "true", r"\b(blister\w*|chhala|chaala|chala)\b", requires_foot=True),
    _c("foot_bleeding_callus", "true", r"\b(callus\w*|corns?|hard skin)\b.*\bbleed\w*|\bbleed\w*\b.*\b(callus\w*|corns?|hard skin)\b",
       requires_foot=True),
    _c("foot_temperature_difference", "true", r"\b(hotter|colder|warmer|cooler)\s+than\s+the\s+other\b|"
                                              r"\bdifferent temperature\b", requires_foot=True),
    _c("foot_redness", "true", r"\bred(ness|dened)?\b", requires_foot=True),
    _c("foot_swelling", "true", r"\b(swell\w*|swollen|soojan)\b", requires_foot=True),
    _c("foot_warmth", "true", r"\b(warm|hot)\b", requires_foot=True),
    _c("foot_discharge", "true", r"\b(pus|discharge|oozing|ooze|leaking|weeping)\b", requires_foot=True),
    _c("foot_odour", "true", r"\b(smell\w*|odou?r|stink\w*)\b", requires_foot=True),
    _c("takes_insulin", "true", r"\b(insulin|insuline|lantus|novorapid|humalog|mixtard|humulin|levemir|tresiba)\b"),
    _c("takes_sulfonylurea", "true", r"\b(glibenclamide|daonil|glimepiride|amaryl|gliclazide|diamicron)\b"),
    _c("takes_sglt2", "true", r"\b(dapagliflozin|forxiga|empagliflozin|jardiance|sglt2)\b"),
    _c("takes_other_diabetes_medicine", "true", r"\b(metformin|glucophage|sitagliptin|januvia|vildagliptin|galvus|pioglitazone)\b"),
    _c("foot_problem", "false", r"\b(foot|feet)\s+(are|is)\s+(fine|ok|okay|normal)\b|\bno foot (problems?|issues?)\b",
       negatable=False),
    _c("foot_problem", "true", _FOOT),
    _c("glucose_suddenly_very_high", "true", r"\b(sugar|glucose)\b.{0,30}\b(suddenly|all of a sudden)\s+(gone\s+|went\s+|become\s+)?"
                                             r"(very\s+|much\s+)?(high|higher|up)\b|\b(sugar|glucose)\s+(has\s+)?(shot|jumped|spiked)\s+up\b",
       negatable=False),
    _c("fever", "true", r"\b(fever\w*|feverish|high temperature|chills?|shiver\w*|bukhar|bukhaar|kapkapi)\b"),
]

_FOOT_RE = re.compile(_FOOT)
# Roman Urdu / Urdu put the negation after the word: "ulti nahi" = no vomiting
_POST_NEGATOR = re.compile(r"^\s*(nahi|nahin|nai|نہیں|نھیں)\b")
_TYPE1 = re.compile(r"\btype\s*(1|one|i)\b|\bt1d\b")
_TYPE2 = re.compile(r"\btype\s*(2|two|ii)\b|\bt2d\b")
_BLOOD_KETONE = re.compile(r"\bketones?\b\D{0,20}?(\d+(?:\.\d+)?)\s*(mmol)?(?!\s*\+)")
_SENTENCE_SPLIT = re.compile(r"[.!?\n]+")
_CLAUSE_SPLIT = re.compile(r"[,;:]|\bbut\b|\band\b|\balso\b|\bthough\b|\bhowever\b|\bplus\b|\bactually\b")


def _flip(value: str) -> str:
    return {"true": "false", "false": "true"}.get(value, value)


def _preceding_words(clause: str, start: int, n: int = 5) -> str:
    return " ".join(clause[:start].split()[-n:])


class KeywordExtractor:
    name = "keyword"

    def extract(self, text: Optional[str]) -> ExtractionResult:
        res = ExtractionResult(extractor=self.name)
        if not text:
            return res
        t = text.lower().replace("\u2019", "'").replace("\u2018", "'")
        # "can not" is a common spelling of "cannot"; the negative cues
        # (can't swallow, can't wake ...) must not depend on how it is typed
        t = re.sub(r"\bcan\s+not\b", "cannot", t)
        found: Dict[str, List[tuple]] = {}
        clause_no = 0
        for sentence in _SENTENCE_SPLIT.split(t):
            has_foot = bool(_FOOT_RE.search(sentence))
            for clause in _CLAUSE_SPLIT.split(sentence):
                if not clause.strip():
                    continue
                clause_no += 1
                consumed: List[range] = []
                for cue in CUES:
                    if cue.requires_foot and not has_foot:
                        continue
                    if cue.excludes_foot and has_foot:
                        continue
                    for m in cue.pattern.finditer(clause):
                        span = range(m.start(), m.end())
                        if any(set(span) & set(c) for c in consumed):
                            continue
                        consumed.append(span)
                        before = _preceding_words(clause, m.start())
                        value = cue.value
                        if _HEDGES.search(before):
                            value = "unknown"
                        elif cue.negatable and (_NEGATORS.search(before) or _POST_NEGATOR.search(clause[m.end():])):
                            value = _flip(value)
                        found.setdefault(cue.var, []).append(((clause_no, m.start()), value))
                        res.evidence.setdefault(cue.var, []).append(m.group(0).strip())
        for var, values in found.items():
            res.facts[var] = _resolve(var, values, res)
        # a positive foot sign implies a foot problem, even when the word
        # "foot" was consumed by the more specific cue
        # diabetes type (B2 ketone question gate)
        if _TYPE1.search(t) and not _TYPE2.search(t):
            res.facts["type_1_diabetes"] = Tri.TRUE
            res.evidence["type_1_diabetes"] = [_TYPE1.search(t).group(0)]
        elif _TYPE2.search(t) and not _TYPE1.search(t):
            res.facts["type_1_diabetes"] = Tri.FALSE
            res.evidence["type_1_diabetes"] = [_TYPE2.search(t).group(0)]
        # a blood ketone number: high = 3.0 mmol/L or more (approved B2 definition)
        if "known_high_ketones" not in res.facts:
            m = _BLOOD_KETONE.search(t)
            if m and float(m.group(1)) < 20:
                res.facts["known_high_ketones"] = Tri.TRUE if float(m.group(1)) >= 3.0 else Tri.FALSE
                res.evidence["known_high_ketones"] = [m.group(0)]
        foot_signs = {c.var for c in CUES if c.requires_foot}
        if "foot_problem" not in res.facts and any(res.facts.get(v) == Tri.TRUE for v in foot_signs):
            res.facts["foot_problem"] = Tri.TRUE
            res.evidence["foot_problem"] = ["implied by a foot sign"]
        return res


def _resolve(var: str, hits, res: ExtractionResult) -> Tri:
    ordered = [v for _, v in sorted(hits, key=lambda h: h[0])]
    values = set(ordered)
    if len(values) == 1:
        return Tri.parse(ordered[0])
    res.conflicts.append(var)
    emergency = VARIABLES[var].emergency_value
    if emergency is not None and emergency in values:
        return Tri.parse(emergency)
    if "unknown" in values:
        return Tri.TRUE if "true" in values else Tri.UNKNOWN
    return Tri.parse(ordered[-1])
