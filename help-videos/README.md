# Help videos

Short videos for the staff portal's Help page, one per task. Only signed-in staff who may open Help
can play them (`/help-videos/<name>`, `src/shalamar/web.py`); they are never sent to families.

A lesson with `video: true` (`frontend/src/features/help/content.ts`, or a chatbot's
`frontend/src/bots/<programme>/help.ts`) shows a Watch button once its file is here. Name each file
by the lesson's id:

| File | Lesson | Seen by |
| --- | --- | --- |
| `register-family.mp4` | Register a family | Registration Officers |
| `codes.mp4` | Give each person their code | Registration Officers |
| `act.mp4` | Act on a case | Doctors, Programme Leads |
| `pause.mp4` | Pause the chatbot for everyone | Programme Leads |
| `announce.mp4` | Hospital announcements | Programme Leads |
| `staff.mp4` | Staff accounts and roles | System Administrators |
| `paediatrics-case.mp4` | Read a child's case | Paediatrics staff who see cases |

Captions go beside each video with the same name: `register-family.vtt` (WebVTT).

- MP4 (H.264 video, AAC audio), 1280×720, under 5 MB.
- Demo data only: no real patient, family or staff details.
- When a page shown in a video changes, record the video again.
