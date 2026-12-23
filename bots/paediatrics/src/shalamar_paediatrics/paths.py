"""Where the paediatric chatbot's own files are: its rulebook and the IMNCI booklet
(knowledge/), its words and recordings in each language (languages/), and its pictures and clips
(media/), in its folder (bots/paediatrics)."""

from pathlib import Path

HOME = Path(__file__).resolve().parents[2]
KNOWLEDGE = HOME / "knowledge"
LANGUAGES = HOME / "languages"
MEDIA = HOME / "media"
