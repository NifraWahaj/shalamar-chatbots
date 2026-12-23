"""Where the paediatric chatbot's own files are: its rulebook, its Urdu and the IMNCI booklet
(knowledge/), and its pictures, clips and voice notes (media/), in its folder (bots/paediatrics)."""

from pathlib import Path

HOME = Path(__file__).resolve().parents[2]
KNOWLEDGE = HOME / "knowledge"
MEDIA = HOME / "media"
