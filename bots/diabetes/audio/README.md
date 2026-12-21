# Urdu voice notes (generated)

Written by `scripts/render_urdu_audio.py`; served by `GET /audio/<id>.ogg|mp3`.

    manifest.json        voice used, every sentence (text, duration) and every note (sentences, duration)
    segments/<id>.ogg    one synthesised sentence (Opus 48 kbps, mono, 48 kHz), the reusable cache
    segments/pause_*.ogg the pauses placed between sentences
    notes/<id>.ogg       a complete voice note: Ogg/Opus mono 24 kbps (WhatsApp voice-message format)
    notes/<id>.mp3       the same note as MP3 for browsers without Ogg/Opus playback

Ids are content hashes of the voice and the words, so files never change once written and a
changed wording or voice produces new files. Notes for combinations not seen before are built at
run time from the cached sentences (ffmpeg only); a sentence never seen before needs the Piper
model. Deleting this folder is safe: it is rebuilt by the render script.
