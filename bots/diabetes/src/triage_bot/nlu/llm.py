"""Optional LLM fact extractor (OpenAI chat completions, strict JSON schema).

The model is used as a language interpreter only. Its output schema has no
field for a tier, a rule, a diagnosis or advice: it can only return
{variable, value, evidence} triples for variables in the registry, plus a flag
saying whether the message asks for insulin dosing. Anything outside the
registry is dropped by nlu/schemas.validate_facts and kept in the audit log.

Fail closed: any error (no key, timeout, bad JSON) returns an empty result with
`error` set. The deterministic keyword extractor still runs, so G1 safety cues
never depend on this module.

Configuration (environment):
  OPENAI_API_KEY   enables the extractor; unset = keyword extractor only
  OPENAI_MODEL     default gpt-4o-mini
  NLU_TIMEOUT_S    default 10
"""

import json
import os
from typing import Callable, Optional

import httpx

from ..state.variables import NLU_VARIABLES, VARIABLES
from .schemas import ExtractionResult, validate_facts

OPENAI_URL = "https://api.openai.com/v1/chat/completions"

SYSTEM_PROMPT = (
    "You convert a patient's message in a diabetes triage chat into structured facts.\n"
    "Return ONLY facts about the variables listed below, as true, false or unknown.\n"
    "- true: the message clearly says it is present.\n"
    "- false: the message clearly says it is absent.\n"
    "- unknown: the message mentions it but it is ambiguous, hedged or unclear.\n"
    "- Leave a variable out entirely if the message does not mention it.\n"
    "Never guess. Never output a triage level, urgency, diagnosis, advice or dose.\n"
    "Messages may mix English and Urdu (Roman Urdu) and contain misspellings.\n"
    "Do not report blood glucose numbers; they are read by a separate deterministic parser.\n"
    "Set requests_insulin_dosing to true if the patient asks how much of any diabetes medicine to take, "
    "asks to change, calculate or correct a dose, asks whether to start or stop a medicine, or asks for "
    "an insulin-to-carbohydrate ratio.\n\n"
    "Variables:\n"
    + "\n".join(f"- {n}: {VARIABLES[n].description}" for n in NLU_VARIABLES)
)


def _schema() -> dict:
    return {
        "name": "extracted_facts",
        "strict": True,
        "schema": {
            "type": "object",
            "additionalProperties": False,
            "required": ["facts", "requests_insulin_dosing"],
            "properties": {
                "facts": {
                    "type": "array",
                    "items": {
                        "type": "object",
                        "additionalProperties": False,
                        "required": ["variable", "value", "evidence"],
                        "properties": {
                            "variable": {"type": "string", "enum": sorted(NLU_VARIABLES)},
                            "value": {"type": "string", "enum": ["true", "false", "unknown"]},
                            "evidence": {"type": "string"},
                        },
                    },
                },
                "requests_insulin_dosing": {"type": "boolean"},
            },
        },
    }


# a transport takes the request payload and returns the parsed response json.
# tests inject a fake one; production uses httpx.
Transport = Callable[[dict], dict]


def _httpx_transport(api_key: str, timeout: float) -> Transport:
    def send(payload: dict) -> dict:
        r = httpx.post(OPENAI_URL, json=payload, timeout=timeout,
                       headers={"Authorization": f"Bearer {api_key}"})
        r.raise_for_status()
        return r.json()
    return send


class LLMExtractor:
    name = "llm"

    def __init__(self, model: Optional[str] = None, transport: Optional[Transport] = None,
                 api_key: Optional[str] = None, timeout: Optional[float] = None):
        self.model = model or os.getenv("OPENAI_MODEL", "gpt-4o-mini")
        key = api_key or os.getenv("OPENAI_API_KEY", "")
        t = timeout or float(os.getenv("NLU_TIMEOUT_S", "10"))
        self.transport = transport or (_httpx_transport(key, t) if key else None)

    @property
    def available(self) -> bool:
        return self.transport is not None

    def extract(self, text: Optional[str], question_text: Optional[str] = None) -> ExtractionResult:
        res = ExtractionResult(extractor=f"{self.name}:{self.model}")
        if not text or not self.available:
            return res
        user = text if not question_text else f"The patient was asked: \"{question_text}\"\nPatient reply: {text}"
        payload = {
            "model": self.model,
            "temperature": 0,
            "messages": [{"role": "system", "content": SYSTEM_PROMPT}, {"role": "user", "content": user}],
            "response_format": {"type": "json_schema", "json_schema": _schema()},
        }
        try:
            data = self.transport(payload)
            content = data["choices"][0]["message"]["content"]
            parsed = json.loads(content)
            raw = {}
            for item in parsed.get("facts", []):
                raw[item["variable"]] = item["value"]
                res.evidence.setdefault(item["variable"], []).append(item.get("evidence", ""))
            res.facts, res.rejected = validate_facts(raw)
            res.dose_request = bool(parsed.get("requests_insulin_dosing", False))
        except Exception as e:  # fail closed: no facts from a broken call
            res.facts, res.evidence = {}, {}
            res.error = f"{type(e).__name__}: {e}"[:300]
        return res
