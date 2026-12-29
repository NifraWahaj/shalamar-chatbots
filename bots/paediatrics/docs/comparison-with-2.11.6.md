# English in this chatbot and in the paediatric chatbot 2.11.6

Compared on 28 December 2026:

- **Here:** `shalamar-chatbots`, commit `6719963`, version 2.0.0. The platform with Paediatrics plugged in.
- **2.11.6:** `paediatric-chatbot-v2`, commit `e2e5253` with its uncommitted 2.11.6 edits. One chatbot on its own.

Both come from the same version 1.1 and then changed separately. **The version numbers do not compare:** 2.11.6
is not a later version of this 2.0.0. Neither can replace the other without losing something.

**Changed here since this comparison (28 December 2026, not committed):** the emergency phrases,
misspellings, question wording, Pakistani voice, question about voice notes and Punjabi of 2.11.6 are now here, and
injuries and poisoning are read at every step. The typed-emergency table below shows how it was before.

## In short

- **The medical rules are the same.** Every classification, threshold and question order matches. Two questions
  are worded differently.
- **"Not sure" is treated differently.** For ten serious signs it gives Emergency here and Clinic visit today in
  2.11.6. This is the main clinical difference.
- **2.11.6 recognises many more typed emergencies**, at every step. Here some are missed, and some ordinary
  messages give a false Emergency. (Before 28 December.)
- **2.11.6 has more for families:** Punjabi, a web app, two-part consent, vaccine reminders.
- **This code has the stronger base:** many chatbots on one number, every line in one catalogue, almost every
  message read aloud.

## Clinical differences

### "Not sure" answers

The saved results of 1,737 generated children were compared. 1,677 match. The other 60 are ten signs at six ages,
each answered "not sure": **Clinic visit today in 2.11.6, Emergency here.**

- Stiff neck, stridor, tender swelling behind the ear, swelling of both feet
- The six dengue signs: black stool or vomit, bleeding nose or gums, blood in stool or vomit, constant vomiting,
  skin spots, tummy pain

"Not sure" on the four general danger signs is an Emergency in both.

### Typed emergencies

The same English messages were given to the word-reading code of each. "First" is the answer to "What has brought
you here today?"; "later" is any message during the questions.

| Message | 2.11.6 | Here |
|---|---|---|
| "he fainted", "not waking up", "gasping for air", "floppy and not moving", "his lips turned blue" | Emergency | First: asked again what is wrong. Later: not recognised |
| "she is having fits", "he had a seizure", "struggling to breathe" | Emergency | First: goes on to the questions. Later: not recognised |
| "hit his head", "bleeding a lot", "electrocuted", "hit by a car", "drank floor cleaner", "wrong medicine given" | Emergency | First: asked again what is wrong. Later: not recognised |
| "drank kerosene", "swallowed a battery", "fell off the bed", "dog bite" | Emergency at any step | First: Emergency. Later: not recognised |
| "isn't breathing" | **Not recognised** | Emergency |
| "fell asleep", "fever fell last night", "she fell ill yesterday", "cut her teeth", "mosquito bite", "he has acid reflux" | Not an Emergency | **False Emergency** as the first message |
| "broken sleep and fever", "no injury, just fever" | False Emergency | False Emergency as the first message |

Two things soften the misses here. The danger-sign questions are still asked. When the first message names nothing
the chatbot knows, it asks whether the child swallowed something harmful or was hurt (`harm_check`), which 2.11.6
does not do.

**Before the code is accepted:** 2.11.6 answers emergency words from any number. Here a number that is not
registered, or has not sent its code, gets only the sign-up reply. The same holds while the chatbot is stopped or
paused. This is on purpose (developer guide, "Known limits").

### Typed answers

| Answer | 2.11.6 | Here |
|---|---|---|
| "a little", to the question whether the child can drink "at all, even a little" | Not able to drink: Emergency | Able to drink |
| "no, yes he does", to a danger-sign question | Read as **No** | Asked again |
| "very sleepy", "refuses", "drinking", "normal" | Asked again | Understood, for the question it fits |
| "fevr", "coff", "vomting", "temprature", "bukar" as the first message | Understood | Understood since 28 December |

"No, yes he does" is a fault in 2.11.6: its own sign-off note D10 says such an answer is asked again. On other
questions, such as fever, both read it as No.

### Other clinical content

| | 2.11.6 | Here |
|---|---|---|
| Vaccines | IMNCI page 11 | National Immunization Policy 2022: adds typhoid, a second polio injection, and measles with rubella |
| "I can't get there" | A button after Emergency and Clinic visit today, with care advice until seen | No button. Typed after an Emergency: told to call 1122, and staff are alerted |
| Breastfeeding advice under 6 months with diarrhoea | The general line | Its own line, which allows ORS or water |

## What families read in English

| | 2.11.6 | Here |
|---|---|---|
| Very sleepy | "Is your child so sleepy that they are hard to wake, or do they not respond to you when awake?" | The same since 28 December |
| Eye | "Is there pus coming from your child's eye?" | The same since 28 December |
| Reasons for the result | Told ("Why:") | Not told. Staff see them |
| Last line of a result | "This is triage, not a diagnosis. If you are worried, always come to Shalamar." | The same since 28 December |
| Hospital number in short emergency lines | Yes | Left out of the check-in, medicine reaction and staff messages |
| Consent | Two questions: the study, then the chatbot. No to the study still allows a check | One question. No means no check |
| Welcome | A greeting, and a video with the consent | One line: "I work out how urgently your child needs to be seen. I do not diagnose." |
| Medicine message | Names the prescribing doctor | "Shalamar has prescribed" |
| Stopping medicine reminders | No button | "Stop reminders" |

## Voice, pictures and videos

| | 2.11.6 | Here |
|---|---|---|
| Languages | English, Urdu, Punjabi | The same since 28 December. Punjabi lines that are missing go in Urdu |
| Voice notes | Asked: yes or no | The same since 28 December |
| What is read aloud | Questions, instructions, a short general result | Almost every message, the full result included |
| English recordings | 89 | 221 for Paediatrics, 21 for the platform |
| English voice | Recorded for the project in one Pakistani woman's voice | The questions and buttons in that voice since 28 December. The rest in a computer voice, British accent (Piper `en_GB-cori-high`) |
| "Show picture" on common signs | Yes, for example cough, fever, ear pain | Removed |
| Danger-sign videos | Drinking, vomiting, fits, very sleepy | Very sleepy only |
| Wheeze | Picture | Video with a real recording |

## Where each 2.11.6 feature would go

To bring a feature here, its working goes in the platform (`src/shalamar/`), where any chatbot can use it. A chatbot
declares what it needs (`src/shalamar/plug.py`) and supplies only its content. The danger-word patterns, the misspellings, Punjabi and the emergencies at every step were built on 28 December.

| Feature of 2.11.6 | The platform would hold, for every chatbot | Paediatrics would supply |
|---|---|---|
| Injuries and emergencies at every step | Reading words at every step, and phrases to set aside ("fell asleep") | Its word lists |
| Danger-word patterns, denials ("no fits"), the past ("last year") | The pattern reader | Its patterns |
| Misspelled everyday words | The spelling reader | Its words |
| Punjabi | The language, its voice and buttons (`languages/languages.yaml`) | Its lines in Punjabi |
| Two-part consent | A separate answer for the study | Its two texts |
| Vaccine reminders | Reminders due on a date | The vaccine schedule |
| Late messages (over 30 minutes) | Asking whether to carry on | Nothing |
| Welcome video | A video with the consent | The video |
| Sign-in codes for staff, encrypted backups | All of it | Nothing |
| Families' web app, simulator, training course, FHIR export | All of it. The web app and FHIR export were removed here on purpose | Its lessons and its FHIR content |
| "I can't get there" button | Nothing: a chatbot can already send buttons | The button and the advice |
| "Not sure" rule, reasons shown | Nothing | All of it |

## Decisions for Shalamar's doctors

1. Is "not sure" on the ten signs an Emergency or a clinic visit today?
2. Which emergency and injury words should be used? The longer list in 2.11.6 is still waiting for sign-off.
3. Should a registered family that has not sent its code get an emergency reply?
4. Should families be told the reasons for a result?

## How this was checked

- The two rulebooks were compared entry by entry, with this one's line ids replaced by their English.
- The saved results (`tests/data/snapshot.json`) of both were compared.
- 81 English messages, and 26 answers to each of 8 questions, went through each one's own reading code. Only the
  word reading was run, not whole conversations.
- The conversation, sign-up, router, settings and roles were read. The staff pages were compared by their features,
  not line by line.
- Not checked: Urdu and Punjabi wording, how recordings sound, or either chatbot on a real WhatsApp number.
