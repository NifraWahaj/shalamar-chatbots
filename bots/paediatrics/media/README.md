# Pictures and clips

What the chatbot sends with its questions. Each one is named in the rulebook,
`knowledge/imci_rules.yaml`, on the sign it belongs to; nothing else needs changing.

| Kind | Files | In the rulebook | What the family gets |
|---|---|---|---|
| Picture | `<name>.jpg`, with labelled copies `<name>-en.jpg` and `<name>-ur.jpg` | `picture: <name>.jpg` | A "Show picture" button; the labelled copy in the family's language (Punjabi: the Urdu one) |
| Clip | `<sign>.mp4`, with spoken copies `<sign>-en.mp4` and `<sign>-ur.mp4` (H.264 and AAC, under 30 seconds and 16 MB) | `video: <sign>.mp4` | A "Watch video" button; the clip with no words, in every language (the question is read aloud by its voice note); for stridor and wheeze, the copy with the recorded sound alone, `<sign>-sound.mp4` |
| Voice note | `../languages/en/audio/<line id>.ogg`, `../languages/ur/audio/<line id>.ogg`, `../languages/pa/audio/<line id>.ogg` | none: found by the line's id in `../languages/lines.yaml` | The message read aloud |

If a file is missing, the question is sent without it.

## Changing one

Pictures, clips and voice notes are what a parent sees and hears while their child is ill, so
look at or listen to every one that changes before it goes live. Voice notes are made by
`tools/make_audio.py` from the words in `../languages/lines.yaml`. The spoken copies of each clip
(`<clip>-en.mp4`, `<clip>-ur.mp4`) are made by `../tools/make_clips.py` from the silent loop, the
question's voice note and, for stridor and wheeze, the recording in `sounds/`; run it after the
voice notes change.

## Credits: sound recordings

Two clips play a real recording after their spoken question. Both recordings are by James
Heilman, MD, from Wikimedia Commons, licensed CC BY-SA 3.0
(https://creativecommons.org/licenses/by-sa/3.0/). Changes: trimmed to 8 seconds, loudness
evened out, and placed over a picture, alone or after a spoken question. The resulting clips
(`stridor-en.mp4`, `stridor-ur.mp4`, `stridor-sound.mp4`, `wheeze-en.mp4`, `wheeze-ur.mp4`,
`wheeze-sound.mp4`) are shared under the same licence.

- Stridor, a 13-month-old child with croup: https://commons.wikimedia.org/wiki/File:Stridor_2OGG.ogg
- Wheeze: https://commons.wikimedia.org/wiki/File:Wheeze2O.ogg
