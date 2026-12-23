# The platform's own media

Voice notes for what the platform itself says to families (`audio/<language>-<voice>/<key>.ogg`):
the language question (`voice.language`) and, once recorded, the menu (`voice.menu`). Each
chatbot keeps its own pictures, clips and voice notes in its own folder, named in its description
(the paediatric chatbot's: `bots/paediatrics/media/`); a file is found by name in either
(`src/shalamar/media.py`). `tools/make_audio.py` writes each recording to its owner's folder.
