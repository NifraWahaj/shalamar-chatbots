# Code guide

For developers maintaining the platform (the shared WhatsApp number and staff pages) and the
paediatric triage chatbot that runs on it.

## 1. Overview

- **Backend:** Python 3.13, FastAPI, SQLite (one file), Alembic migrations. Package manager: `uv`.
- **Frontend:** React + TypeScript (Vite): the staff portal.
- **A platform and its chatbots.** The platform (`src/shalamar`: sign-up, the menu, the staff
  pages, the shared case actions, the Audit Log) names no chatbot. Each chatbot is a package of its
  own in `bots/<programme>/` and is listed by the app in `CHATBOTS`; the Paediatrics chatbot is
  `bots/paediatrics` (`shalamar_paediatrics`). A check keeps it so
  (`tests/features/test_platform_imports.py`). To add one, follow
  [adding-a-chatbot.md](adding-a-chatbot.md).
- **Two services** from one codebase: WhatsApp (`shalamar.whatsapp`, port 8001) and the staff
  portal (`shalamar.web`, 8000), plus a maintenance job.
- **Clinical logic is data:** the IMNCI booklet as rules in
  `bots/paediatrics/knowledge/imci_rules.yaml`; the code walks those rules and never hard-codes
  clinical decisions.

## 2. Folders

| Path | Contents |
|---|---|
| `src/shalamar/` | The platform (one module per area, described below) |
| `src/shalamar/store/` | The platform's database access, one file per area (households, sign-up, messages, staff, audit…) |
| `knowledge/platform.yaml` | What the platform itself says to families, in English |
| `languages/<code>/` | A folder for each language: the platform's agreed words (`lines.yaml`), what is read aloud in place of a line with a name in it (`spoken.yaml`), and its voice notes (`audio/`) |
| `bots/paediatrics/src/shalamar_paediatrics/` | The Paediatrics chatbot (described below), with its store (`store/`, on the platform's connection) and its own migrations (`store/migrations/`) |
| `bots/paediatrics/knowledge/imci_rules.yaml` | The rulebook: signs (questions), modules, classifications, results, check-ins, every text families see |
| `bots/paediatrics/languages/<code>/` | The same for the chatbot's own lines; `agreed: false` lines are sent in English |
| `bots/paediatrics/media/` | Its pictures and clips |
| `bots/paediatrics/tests/` | Its tests: clinical, safety, snapshot and feature tests, played through the platform |
| `config/access.yaml` | Roles, the permissions each grants, job titles |
| `migrations/versions/` | The platform's database schema history (Alembic); each chatbot's is its own |
| `frontend/src/` | Staff portal (`features/<page>/`), each chatbot's own panes and pages (`bots/<programme>/`), shared UI (`components/`) |
| `frontend/openapi.json` | The API contract the frontend types are generated from |
| `tests/` | The platform's own tests, with no chatbot listed |
| `tools/` | Command-line tools: staff accounts, API keys, removing a family, WhatsApp checks, test chat |
| `deploy/caddy/`, `compose*.yaml`, `Dockerfile` | Running on a server |

## 3. How a message becomes a result

| Steps | Whose | Files |
|---|---|---|
| 1, 2, 8, 9 | **The platform's**, the same for every chatbot | `src/shalamar/` |
| 3 to 7 | **The Paediatrics chatbot's own**; another chatbot decides in its own way | `bots/paediatrics/src/shalamar_paediatrics/` |

```
WhatsApp (Meta webhook) ─▶ whatsapp.py ─┬─▶ conversation.py ─▶ engine.py ─▶ results.py ─▶ reply
                                        │        │                 ▲
                                        │        └─ answers.py     └─ knowledge/imci_rules.yaml
                                        └─▶ store/ (every step saved)
```

1. **Channel in** (`whatsapp.py`): verifies the caller, turns the message into
   text or a button id. Which message arrived, from whom, is written down before Meta is told
   (`arrived`), so that one cut off by a stop is known at the next start. Then the shared emergency
   words (`emergencies.py`) are looked for, before anything below.
2. **Sign-up** (`signup.py`, `codes.py`): the platform's, for every chatbot. The number must be
   registered and a code accepted; until then it gets only the sign-up reply, whatever it sends.
   One exception: a family let in before, now waiting on a replacement code, is still answered in an
   emergency (the chatbot's `emergency` hook).
   Then the language, and each chatbot's own consent the first time it is used
   (`plug.Description`). The router (`router.py`) sends the rest to the chatbot, every chatbot the
   same way through its hooks (`router.Bot`); the Paediatrics chatbot is one of them
   (`shalamar_paediatrics.bot`). One that fails or is slow gets the family the platform's "not
   available" line (`knowledge/platform.yaml`) and its staff an alert. The conversation log is
   the platform's (`chatlog.py`): it keeps every exchange with every chatbot, and what the
   platform itself said (the menu, "please register", "not available"), by its own rules (a number
   nobody registered, no typed words before consent). A chatbot that keeps its exchanges in its
   own words hands each to the platform (`plug.Exchange`); the Paediatrics chatbot does, as it
   happens, since it reads the log back while it answers.
3. **Conversation** (Paediatrics; `conversation.py`): the state machine: language, voice notes, which child,
   age, the opening words, then question by question. Emergency words and injuries are checked on
   every message first.
4. **Reading the answer** (Paediatrics; `answers.py`, `ages.py`): yes / no / not sure / a number, in English,
   Roman Urdu or Urdu.
5. **Next question** (Paediatrics; `questions.py`): only what the rules still need; a danger sign ends it.
6. **Decision** (Paediatrics; `engine.py`): evaluates every classification's `when` against the facts; the
   most urgent wins. `decision_trace.py` records why, for the staff "Path" view.
7. **Result** (Paediatrics; `results.py`, `replies.py`): the family's message, in the agreed order, in their
   language (`urdu.py`), with voice (`voice.py`) and pictures (`media.py`).
8. **Channel out** (`items.py`): every chatbot answers with plug items (text, voice note, clip,
   picture, buttons or list, map pin); the router sends them, keeping WhatsApp's limits without
   cutting words (a choice that fits no buttons or list goes as numbered text). Any message whose
   words are recorded gets one voice note first (below). The paediatric
   chatbot makes its replies into items itself (its `items.py`, with `reply_items.py`).
9. **After:** each chatbot's scheduled round (`Bot.due`, run by the router every 30 seconds): for
   the Paediatrics chatbot, check-ins (`checkins.py`) and the quiet-family alert. The platform sends
   every chatbot's medicine reminders itself (`medicine.py`), in a round of their own.

### Voice notes and languages

- **Finding a recording.** `voice.py` finds one by the words of the message, in the platform's and every
  chatbot's `languages/<code>/audio/`. A line with a name or number in it is read in its spoken version
  ("your child"). A line with no recording goes as words only.
- **One note for each message.** Several recordings are joined into one (`oggjoin.py`) and kept in
  `voice-notes/` beside the database. With `VOICE_JOIN` off, or if joining fails, only the first is sent.
- **Before a language is chosen,** a message goes in English and then Urdu, and its note reads both.
- **"voice off" and "voice on"** stop and start them. A number nobody registered gets one a day at most.
- **Urdu** goes out only for lines marked `agreed: true`; the rest go in English.

### Withdrawing from a study

Staff withdraw a family on a case (`staff_actions.withdraw`). Every number of theirs gets the consent
`withdrawn` for that programme, and `router.Outbox` sends them nothing more for it. The chatbot's
`withdrawn(numbers)` hook, if it has one, does its own part: the Paediatrics one cancels check-ins. The platform
cancels the medicine reminders. The study's case data leaves the family out. Nothing is deleted.

## 4. Backend modules

The platform (`src/shalamar/`):

| Module | Purpose |
|---|---|
| `whatsapp.py` | Meta Cloud API adapter (webhook, signature check, sending, uploads) |
| `router.py`, `plug.py`, `signup.py` | The shared number: which chatbot a message goes to, the menu, each chatbot's hooks and scheduled round; loading the chatbots CHATBOTS lists and their descriptions; sign-up |
| `emergencies.py` | The emergency words every chatbot shares, a list for each language |
| `replies.py`, `reply_items.py`, `items.py`, `typed.py` | What a chatbot says (`Reply`, plug items) and how it is sent within WhatsApp's limits; reading what families type |
| `languages.py`, `urdu.py`, `voice.py`, `media.py` | Urdu, voice notes and pictures, the platform's and each chatbot's own |
| `sources.py`, `chart.py` | Where a chatbot's rules and questions come from; everything it can ask and conclude, drawn on a case's Path tab |
| `cases.py`, `staff_actions.py`, `assign.py` | Every programme's cases on the staff pages, through each chatbot's hooks; the shared actions (stop, message, resume, doctor chat, pause for everyone, alerts, taking a case) |
| `web.py`, `api_v2.py`, `api_models.py` | Staff portal server and its typed API (`/api/v2`); each chatbot adds its own routes (`staff_api`) |
| `auth.py`, `accounts.py`, `permissions.py`, `roles.py`, `access_admin.py` | Staff sign-in, accounts, permissions |
| `access.py`, `codes.py`, `chatlog.py`, `numbers.py`, `programmes.py` | Who may use the number, sign-in codes, the message log, a registered number, the programmes |
| `registering.py`, `store/people.py` | The Patient Registry for every chatbot: its form, a number and its people, search, codes; the people of a chatbot that keeps none of its own |
| `medicine.py`, `store/medicine.py` | Medicine reminders for any chatbot, in that chatbot's own words (`plug.Reminders`) |
| `study.py`, `store/study.py` | A chatbot's study: the doctor's own triage and findings on a case, and its de-identified case data (`plug.Study`) |
| `announcements.py`, `audit_log.py`, `store/audit.py` | Hospital notices; the tamper-evident audit trail |
| `health.py`, `restore.py`, `logs.py`, `settings.py`, `migrate.py`, `clock.py` | Health, backups, logging, settings, migrations, time |

The Paediatrics chatbot (`bots/paediatrics/src/shalamar_paediatrics/`):

| Module | Purpose |
|---|---|
| `bot.py`, `description.py` | The chatbot as the platform sees it (`make`, its hooks on the shared number and the staff pages), and what the platform says about it |
| `engine.py`, `questions.py`, `decision_trace.py` | The IMNCI rules: evaluation, next question, explanation |
| `conversation.py`, `answers.py`, `ages.py`, `speaker.py`, `results.py`, `items.py`, `question_replies.py` | The conversation, reading answers, results, its layout |
| `api.py`, `models.py`, `audit.py`, `admin.py` | Its own staff routes and shapes (case tools, its children's records, the IMNCI booklet, Shalamar's codes API), its Audit Log entries, its case list |
| `registration.py`, `child_codes.py`, `integration_api.py` | Registering families and children, the children's codes, the codes API |
| `checkins.py`, `movecase.py`, `study_export.py` | Follow-up, moving a check, what each check gives its case data |

## 5. Data

- One SQLite file (`TRIAGE_DB`, `/data/triage.db` in Docker), two owners. The platform's tables
  (`store.PlatformStore`): `household`, `household_phone`, `enrolment`, `consent`, `access_code`,
  `route`, `message`, `reminder_course`, `reminder_message`, `doctor_finding`, `study_code`, `alert`, `staff`, `audit` and the rest of sign-up and staff. The paediatric
  chatbot's (`shalamar_paediatrics.store.PaediatricStore`): `child`, `assessment`, `fact` (each answer),
  `finding` (each classification), `conversation`, `checkin`. Both
  use one connection per thread, so a message's changes save together; the chatbot reads the
  platform's data only through the platform's methods, and removing a family or correcting its
  number takes its records too (`on_forget`, `on_renumber`). `tests/features/test_store_split.py`
  checks neither touches the other's tables.
- Schema changes: `make migration m="what changes"`, fill in the file, run `make check`. The
  services back up the database and migrate it on start; older code refuses a newer database.

## 6. APIs

| Prefix | Used by | Notes |
|---|---|---|
| `/api/v2` | Staff portal | Session cookie; permission per endpoint; contract in `frontend/openapi.json` |
| `/api/integration/v1` | Shalamar's systems | Issue a child's code by MR number (API key) |
| `/` on the WhatsApp service | Meta | Webhook (signed) |

After changing an endpoint: `uv run python tools/export_openapi.py`, then
`cd frontend && npm run api:types`.

## 7. Frontend

- Staff portal: `frontend/src/features/<page>/` (cases, registry, audit, staff, access, announcements,
  availability, alerts, system, help, auth); each has `api.ts` (queries) and components. Built
  into `frontend/dist`, served by `web.py`.
- Each chatbot's own panes and pages: `frontend/src/bots/<programme>/` (the Paediatrics chatbot's
  case page and its children on a number), each folder named after its programme, its `index.ts`
  saying what it adds (`BotPages`, `features/parts/pages.ts`). The folders are found, not listed (`features/parts/own.tsx`), and each one's code
  loads and fails on its own. Nothing in `features/` imports a chatbot's folder; a programme
  with none of its own gets the shared view, drawn from what it declares.
- `npm run build`, `npm test`, `npx tsc -b`, `npx eslint .`.

## 8. Tests

```bash
make check                         # everything: lint, types, API contract, both suites
uv run pytest                      # the platform's tests
uv run pytest bots/paediatrics/tests/test_safety.py -q
```

| Test | Guards |
|---|---|
| `bots/paediatrics/tests/test_safety.py` | Every danger sign → Emergency; no condition name or medicine reaches a family |
| `bots/paediatrics/tests/test_clinical_cases.py` | Cases written from the booklet give the expected result |
| `bots/paediatrics/tests/test_rules.py`, `tests/data/vignettes.yaml` | Every rule at its cut-offs |
| `bots/paediatrics/tests/test_snapshot.py` | Results for ~1,700 generated children; any change shows for review |
| `bots/paediatrics/tests/test_family_messages.py` | Every message families can receive |
| `bots/paediatrics/tests/features/` | One file per feature (consent, codes, check-ins, staff pages…) |
| `tests/features/` | The platform on its own: settings, dependencies, media names, Urdu numbers, that it imports no chatbot |

## 9. Making changes

**Adding a chatbot:** no platform code changes. [Adding a chatbot](adding-a-chatbot.md) goes through it
step by step, with a small working example.

- **What families see and hear** (the rules, every message and question, the Urdu, pictures,
  clips and voice notes) is clinical content. Do not change it here: any change goes through the
  research team and is approved by a Shalamar doctor first. The tests guard it: a changed result
  shows in the snapshot test (`bots/paediatrics/tests/test_snapshot.py`), and a changed message in
  `bots/paediatrics/tests/test_family_messages.py`.
- **Permission:** add it in `permissions.py`, grant it in `config/access.yaml`.
- **Try it locally:** `cp .env.example .env` (leave WhatsApp blank), `make install`,
  `make build`, `uv run python -m shalamar.web`, then `uv run tools/fake_whatsapp.py` to chat as
  a parent in the terminal.
