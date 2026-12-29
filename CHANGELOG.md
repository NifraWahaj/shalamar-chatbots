# Change log: the platform

What changed in the platform that every chatbot shares, newest first. Each chatbot has its own change log in
its folder: [Paediatrics](bots/paediatrics/CHANGELOG.md). How versions are numbered, and when to add an entry,
is in the [developer guide](docs/developer-guide.md#versions-and-change-logs).

## 2.0.0 (not released)

Work since the starting copy of 19 December 2026 (commit `c015cab`), up to 29 December 2026. No version has
been tagged yet.

### Chatbots
- Chatbots are packages in `bots/`, listed in `CHATBOTS`. The platform names none and imports none.
- Several chatbots share one WhatsApp number through a menu. Each loads on its own, with its own time limit, so
  one that fails or is slow does not hold up the rest.
- Each chatbot describes itself to the platform: results, consent, study, reminders, who it registers, and its
  own staff pages.
- A chatbot can be stopped or paused on its own.
- The diabetes chatbot was added, then removed until its authors plug it in.

### Families
- Sign-up (code, language, consent) is the platform's. Each programme opens only with one of its own codes.
- Shared emergency words are answered before the menu or any chatbot, once a code has been accepted.
- Messages are read aloud, and results are joined into one voice note.
- Replies are kept until they are sent. Staff are alerted when WhatsApp reports a failure later.
- A family can finish its check before an update.
- What an unregistered number writes is not kept.
- Many more ways of wording an emergency are recognised in English, Roman Urdu, Urdu and Punjabi ("he had a
  seizure", "not waking up") (`languages/danger.yaml`). They come from the paediatric chatbot 2.11.6.
- Families are asked once, after the language, whether they want voice notes. They were on without asking.
- A chatbot can greet a family above the language question (`welcome`), the first time it is asked.
- An answer that is no language gets "Please Select Language", in English alone.

### Staff
- One Patient Registry, case list, case page, Path tab, study file and set of reminders for every chatbot.
- New starting roles: Programme Lead and Registration Officer. Administrators cannot open cases, and patient
  details in the Audit Log are hidden from them.
- Staff can read out a study sheet in each of its languages before registering a family, for a chatbot that has one.
- Staff can change a family's language to any language in the list.
- Fixed: on Windows, opening the guideline booklet could hang.
- System status shows which chatbots are not working.

### Languages
- Every family line has one id in `lines.yaml`, and the languages are listed in `languages/languages.yaml`.
- Added Punjabi. Its words are drafts that families see; a line with none goes in Urdu.
- A language can name a `fallback` and show its drafts (`show_drafts`).
- A line with no words in a family's language is read aloud with the recording of the language it goes out in.

### Removed
- The families' web app, the FHIR export and the terminal chat tool.

### Running it
- The checks run in GitHub Actions, and a version tag builds the release image.
- The staff portal and the webhook are on one address. Backups can be copied to another server.
- Half-set WhatsApp settings are refused.

### For developers
- Any chatbot can read its own list of words with `phrase_with` (`src/shalamar/typed.py`), and set aside ordinary
  phrases that only look like one.
- Recordings made by a person or another voice are added with `tools/make_audio.py --every-message --from`.
- `respelt` (`src/shalamar/typed.py`) puts listed misspellings right before a chatbot reads a message.
- Removed the `after_language` hook, which nothing used any more.
- Each package has a change log, checked against its version (`tests/features/test_changelogs.py`).
