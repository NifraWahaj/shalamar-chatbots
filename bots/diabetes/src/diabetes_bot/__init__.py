"""The diabetes chatbot as the platform sees it: the adapter (adapter.py) that talks to it, and
what it has recorded (records.py), read for the staff portal. This package is the only code that
imports triage_bot."""

from diabetes_bot.adapter import DiabetesBot, Outgoing
from diabetes_bot.records import DiabetesRecords

__all__ = ["DiabetesBot", "DiabetesRecords", "Outgoing"]
