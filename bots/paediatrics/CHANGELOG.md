# Change log: Paediatrics

What changed in the Paediatrics chatbot, newest first. Changes to what every chatbot shares are in the
[platform's change log](../../CHANGELOG.md).

Changes marked **clinical** alter what families are told, or when the result is an emergency.

## 2.0.0 (not released)

Work since the starting copy of 19 December 2026 (commit `c015cab`), up to 29 December 2026. No version has
been tagged yet.

### For families
- The language question opens with "Assalam O Alaikum. Welcome to Shalamar Paediatrics Chatbot!".
- The language prompt now reads "Please select the language".
- **Clinical.** "Not sure" is now an Emergency for ten serious signs that gave Clinic visit today: stiff neck,
  stridor, tender swelling behind the ear, swelling of both feet, and the six dengue signs.
- **Clinical.** Five more ways of typing "not breathing" are recognised, and the agreed emergency words are used
  everywhere.
- **Clinical.** An injury, burn, bite, poisoning or swallowed object is an Emergency at every step, not only in the
  first message. Ordinary phrases such as "she fell asleep" are set aside after the first message.
- **Clinical.** A blow to the head is an Emergency, and so are the emergencies the platform now reads by pattern
  (fainting, gasping, fits and others).
- **Clinical.** "No, he had a seizure", in answer to a question, is an Emergency at once. It was asked again.
- **Clinical.** The "very sleepy" question also asks whether the child does not respond when awake, in English and
  Urdu. The check-in asks the same.
- The eye question reads "Is there pus coming from your child's eye?".
- Every result ends "If you are worried, always come to Shalamar."
- Everyday misspellings are understood in the first message ("fevr", "coff", "bukar").
- **Clinical.** The Maaboli dataset - Bimal was added: a first message that holds one of its phrases is understood
  as being about the child's health, and most of its danger phrases are an Emergency at every step. The dataset
  still needs to be reviewed by a clinician.
- Punjabi, in draft.
- The questions, their retries and the answer buttons have the Pakistani voice of 2.11.6, in English, Urdu and
  Punjabi. No video was changed, and Punjabi families get the silent clips.
- Every English line that is read aloud has a recorded voice note.
- New voice recordings were created: 183 for English, 83 for Punjabi, 5 for Urdu, and 1 welcome message in all three
  languages.
- Punjabi families hear the Urdu recording on a line that has no Punjabi.
- **Clinical.** "ni" is read as "no", and five ordinary sentences no longer give Emergency.
- **Clinical.** "Breathing problems" and "uth nahi raha" (not waking) are an Emergency.
- A check restarts when an update changes its questions.
- The consent tells families how to stop taking part.
- The name and age questions are removed: only registered children are checked.

### For staff
- **Clinical.** A child outside 2 to 59 months cannot be registered.
- The study's consent sheet (version 4) is on the registration form in English, Urdu and Punjabi.
- The chatbot is called Paediatrics.

### For developers
- The chatbot is its own package, with its own tables, migrations and tests, divided into layers and steps.
- Every line is in `languages/lines.yaml` by its id.
- Whole conversations are recorded in English and Urdu, to compare changes.
- Added a [comparison with the separate paediatric chatbot 2.11.6](docs/comparison-with-2.11.6.md).
