"""Urdu voice notes: an accessibility layer on top of the unchanged chatbot.

  urdu.py       Urdu scripts mirroring responses/templates.py and the question registry
  normalize.py  numbers, units and abbreviations -> Urdu words (pronunciation)
  voice.py      which script is spoken after which message (voice-note grouping)
  audio.py      Piper synthesis, sentence cache, OGG/Opus voice notes (+ MP3 for the web)

Nothing in this package is read by the rule engine, the question selector or
the renderer's decision logic. It only adds audio next to messages that the
chatbot already sends.
"""
