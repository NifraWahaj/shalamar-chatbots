# Pictures, clips and voice notes

What the chatbot sends with its questions. Each one is named in the rulebook,
`knowledge/imci_rules.yaml`, on the sign it belongs to; nothing else needs changing.

| Kind | Files | In the rulebook | What the family gets |
|---|---|---|---|
| Picture | `<name>.jpg`, with labelled copies `<name>-en.jpg` and `<name>-ur.jpg` | `picture: <name>.jpg` | A "Show picture" button; the labelled copy in the family's language |
| Clip | `<sign>.mp4`, with spoken copies `<sign>-en.mp4` and `<sign>-ur.mp4` (H.264 and AAC, under 30 seconds and 16 MB) | `video: <sign>.mp4` | A "Watch video" button; the copy in the family's language |
| Voice note | `audio/en-female/<key>.ogg`, `audio/ur-female/<key>.ogg` | none: found by the question's key | The question read aloud, for a family who asked for it |

A file that is missing costs the family nothing: the question goes out without it.

## Changing one

Pictures, clips and voice notes are clinical content: what a parent sees and hears while their
child is ill. Do not replace, relabel or re-record them here. Any change goes through the research
team and is approved by a Shalamar doctor before it goes live.

## Credits: sound recordings

Two clips play a real recording after their spoken question. Both recordings are by James
Heilman, MD, from Wikimedia Commons, licensed CC BY-SA 3.0
(https://creativecommons.org/licenses/by-sa/3.0/). Changes: trimmed to 8 seconds, loudness
evened out, and placed after a spoken question over a picture. The resulting clips
(`stridor-en.mp4`, `stridor-ur.mp4`, `wheeze-en.mp4`, `wheeze-ur.mp4`) are shared under the
same licence.

- Stridor, a 13-month-old child with croup: https://commons.wikimedia.org/wiki/File:Stridor_2OGG.ogg
- Wheeze: https://commons.wikimedia.org/wiki/File:Wheeze2O.ogg
