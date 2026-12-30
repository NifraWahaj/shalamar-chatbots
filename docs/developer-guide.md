# Developer guide

Shalamar Triage shares one WhatsApp number and staff portal across chatbots. The platform handles registration, consent, routing and staff work. Each chatbot owns its conversation, rules and results. Paediatrics is the only one so far.

## Contents

- [How it fits together](#how-it-fits-together)
  - [Overview](#overview)
  - [Folders](#folders)
  - [How a message becomes a result](#how-a-message-becomes-a-result)
  - [Backend modules](#backend-modules)
  - [Data](#data)
  - [APIs](#apis)
  - [Frontend](#frontend)
- [Development](#development)
  - [Setting up](#setting-up)
  - [Tests](#tests)
  - [Making changes](#making-changes)
- [Adding a chatbot](#adding-a-chatbot)
  - [1. Choose the names](#1-choose-the-names)
  - [2. The package file](#2-the-package-file)
  - [3. The description](#3-the-description)
  - [4. Its tables](#4-its-tables)
  - [5. The conversation](#5-the-conversation)
  - [6. Emergencies](#6-emergencies)
  - [7. Its lines and their Urdu](#7-its-lines-and-their-urdu)
  - [8. Its voice notes](#8-its-voice-notes)
  - [9. Install it and list it](#9-install-it-and-list-it)
  - [10. Test it](#10-test-it)
  - [11. The Docker image](#11-the-docker-image)
  - [12. Known problems](#12-known-problems)
  - [13. Before families use it](#13-before-families-use-it)
  - [14. Stable, or about to change](#14-stable-or-about-to-change)
- [Adding a language](#adding-a-language)
- [Known limits](#known-limits)
  - [Before families use it](#before-families-use-it)
  - [Emergencies](#emergencies)
  - [Messages and voice](#messages-and-voice)
  - [Chatbots side by side](#chatbots-side-by-side)
  - [Roles](#roles)
  - [Registering](#registering)
  - [Cases](#cases)
  - [Check-ins and medicine reminders](#check-ins-and-medicine-reminders)
  - [Study and case data](#study-and-case-data)
  - [Running it](#running-it)

Hospital staff use the [user manual](user-manual.md), and the server is described in the
[installation guide](installation-guide.md). Some folders have a README of their own, with the details needed
to work there:

- [Staff portal](../frontend/README.md): commands, the API contract, adding a page, browser tests
- [Database migrations](../migrations/README.md): changing a table
- [Paediatrics](../bots/paediatrics/README.md) and its [pictures and clips](../bots/paediatrics/media/README.md)

## How it fits together

```mermaid
flowchart LR
  family([Family on WhatsApp]) <--> meta[Meta]
  meta <--> wa
  subgraph server [One server]
    wa[WhatsApp service] --> platform
    web[Staff portal] --> platform
    platform[Platform: codes, consent, menu,<br/>voice, reminders, Audit Log] <--> bots
    subgraph bots [Chatbots]
      child[Paediatrics]
      next[The next chatbot]
    end
    platform <--> db[(Database)]
    child <--> db
    next <--> db
    daily[Daily maintenance] --> db
  end
  staff([Hospital staff]) <--> web
```

### Overview

- **Backend:** Python 3.13, FastAPI, SQLite (one file), Alembic migrations. Package manager: `uv`.
- **Frontend:** React + TypeScript (Vite): the staff portal.
- **A platform and its chatbots.** The platform (`src/shalamar`: sign-up, the menu, the staff
  pages, the shared case actions, the Audit Log) names no chatbot. Each chatbot is a package of its
  own in `bots/<programme>/` and is listed by the app in `CHATBOTS`; the Paediatrics chatbot is
  `bots/paediatrics` (`shalamar_paediatrics`). A check keeps it so
  (`tests/features/test_platform_imports.py`). To add one, follow
  [Adding a chatbot](#adding-a-chatbot).
- **Two services** use the same codebase. The WhatsApp service runs as `shalamar.whatsapp` on
  port 8001. The staff portal runs as `shalamar.web` on port 8000. A maintenance job also runs.
- **Clinical logic is data:** the IMNCI booklet as rules in
  `bots/paediatrics/knowledge/imci_rules.yaml`; the code walks those rules and never hard-codes
  clinical decisions.

### Folders

| Path | Contents |
|---|---|
| `src/shalamar/` | The platform (one module per area, described below) |
| `src/shalamar/store/` | The platform's database access, one file per area (households, sign-up, messages, staff, audit…) |
| `knowledge/platform.yaml` | What the platform itself says to families, in English |
| `languages/lines.yaml` | The platform's catalogue of lines: each line by its id, in English and Urdu, with what its voice note says |
| `languages/languages.yaml` | The list of languages: each one's name, voice, digits, the words that pick it, and its spoken respellings |
| `languages/lines.yaml` | The platform's own lines, one id each, in every language |
| `languages/<code>/` | A folder for each language: the shared emergency words (`emergencies.yaml`) and the voice notes (`audio/`) |
| `bots/paediatrics/src/shalamar_paediatrics/` | The Paediatrics chatbot (described below), with its store (`store/`, on the platform's connection) and its own migrations (`store/migrations/`) |
| `bots/paediatrics/knowledge/imci_rules.yaml` | The rulebook: signs (questions), modules, classifications, results, check-ins, every text families see |
| `bots/paediatrics/knowledge/maaboli_phrases.yaml` | The Maaboli dataset: phrases families use for a child's symptoms. It tells that a first message is about the child's health, and most of its danger phrases are an Emergency (`reading/dataset.py`). It still needs to be reviewed by a clinician |
| `bots/paediatrics/languages/` | The same for the chatbot's own lines (`lines.yaml`); a line not agreed in a language is sent in English |
| `bots/paediatrics/media/` | Its pictures and clips |
| `bots/paediatrics/tests/` | Its tests: clinical, safety, snapshot and feature tests, played through the platform |
| `config/access.yaml` | Roles, the permissions each grants, job titles |
| `migrations/versions/` | The platform's database schema history (Alembic); each chatbot's is its own |
| `frontend/src/` | Staff portal (`features/<page>/`), each chatbot's own panes and pages (`bots/<programme>/`), shared UI (`components/`) |
| `frontend/openapi.json` | The API contract the frontend types are generated from |
| `tests/` | The platform's own tests, with no chatbot listed |
| `tools/` | Command-line tools: staff accounts, API keys, removing a family, WhatsApp checks |
| `deploy/caddy/`, `compose*.yaml`, `Dockerfile` | Running on a server |

### How a message becomes a result

| Steps | Whose | Files |
|---|---|---|
| 1, 2, 8, 9 | **The platform's**, the same for every chatbot | `src/shalamar/` |
| 3 to 7 | **The Paediatrics chatbot's own**; another chatbot decides in its own way | `bots/paediatrics/src/shalamar_paediatrics/` |

```
WhatsApp (Meta webhook) ─▶ whatsapp.py ─┬─▶ conversation/ ─▶ rules/ ─▶ wording/ ─▶ reply
                                        │        │             ▲
                                        │        └─ reading/   └─ knowledge/imci_rules.yaml
                                        └─▶ store/ (one save for each message)
```

1. **Channel in** (`whatsapp.py`): verifies the caller, turns the message into
   text or a button id. Which message arrived, from whom, is written down before Meta is told
   (`arrived`), so that one cut off by a stop is known at the next start. A reply left from before a
   stop is sent first (`Router.send_waiting`). Then the shared emergency
   words (`emergencies.py`) are looked for, before anything below.
2. **Sign-up** (`signup.py`, `codes.py`). The platform handles sign-up for every chatbot. The
   number must be registered and a code accepted. Until then, every message receives only the
   sign-up reply. The same applies to a chatbot whose code was replaced, until the family sends the
   new code. The family then chooses a language and gives each chatbot's consent the first time it
   is used (`plug.Description`). A chatbot with a study question (`study_question`) asks it next:
   either answer carries on, and only a yes puts the family in the study export (`study.py`). The router (`router.py`) passes every later message to the chatbot
   through its hooks (`router.Bot`), in the same way for every chatbot, including Paediatrics
   (`shalamar_paediatrics.bot`). If a chatbot fails or exceeds its time limit, the family receives
   the platform's "not available" line (`knowledge/platform.yaml`) and the chatbot's staff receive an
   alert. The platform keeps the conversation log (`chatlog.py`). The log holds every exchange with
   every chatbot and every platform reply, such as the menu, "please register" and "not available",
   under the platform's own rules: nothing for an unregistered number and no typed words before
   consent. A chatbot that records exchanges in its own words passes each one to the platform
   (`plug.Exchange`). Paediatrics does so as each exchange happens, because it reads the log back
   while it answers.
3. **Conversation** (Paediatrics; `conversation/`): `dispatch.py` decides which step answers. Emergency
   words are checked on every message first; then what must be settled (an update, a doctor's chat that has
   ended, a check left hours ago) and what a family may ask for at any point (the other language, to start
   again, to go back); then the step the family is at (`steps/`), one file each. Injuries are read on every
   message in the same place (`steps/emergency.py`), except while a doctor is talking with the family.
4. **Reading the answer** (Paediatrics; `reading/`): yes / no / not sure / a number, in English,
   Roman Urdu or Urdu.
5. **Next question** (Paediatrics; `rules/questions.py`): only what the rules still need; a danger sign ends it.
6. **Decision** (Paediatrics; `rules/engine.py`): evaluates every classification's `when` against the facts; the
   most urgent wins. `rules/story.py` tells why, for the staff "Path" view.
7. **Result** (Paediatrics; `wording/results.py`): the family's message, in the agreed order, in their
   language (`translation.py`), with voice (`voice.py`) and pictures (`media.py`).
8. **Channel out** (`items.py`). Every chatbot replies with plug items. The items can contain text,
   a voice note, a clip, a picture, buttons, a list or a map pin. The router sends the items within
   WhatsApp's limits without cutting words. A choice that fits neither buttons nor a list is sent as
   numbered text. A message with recorded words receives one voice note first, as described below.
   Paediatrics creates its reply items in `wording/items.py` with `reply_items.py`.
   The service saves the changes from a message, its log entry and the reply together before sending
   anything (`Router._saved`, `store/one_save.py`). The reply remains in the `reply` table until it
   is sent. If a stop prevents delivery, the service sends the reply at the next start and alerts
   staff.
9. **After:** each chatbot's scheduled round (`Bot.due`, run by the router every 30 seconds): for
   the Paediatrics chatbot, check-ins (`follow_up/checkins.py`) and the quiet-family alert. The platform sends
   every chatbot's medicine reminders itself (`medicine.py`), in a round of their own.

#### Voice notes and languages

- **Recording lookup.** `voice.py` searches the platform and chatbot
  `languages/<code>/audio/` folders for the message words. A line containing a name or number uses
  its spoken version, such as "your child". The service sends a line without a recording as text only.
- **One note for each message.** `oggjoin.py` joins recordings into one note and stores it in
  `voice-notes/` beside the database. If `VOICE_JOIN` is off or joining fails, the service sends
  only the first recording.
- **Before a language is chosen,** a message goes in every listed language, English first, and its note reads them all.
- **On by default.** Sign-up does not ask. A family that has not chosen hears voice notes in a language with
  recordings, the consent included. Once signed up, `signup.py` keeps the choice as on and says
  `read_aloud.turned_on` once, below the consent's thanks (audit `read_aloud_default`). A family that wrote
  "voice off" stays off.
- **"voice off" and "voice on"** stop and start voice notes for every chatbot when sent on their
  own. The platform answers these messages before a chatbot receives them. An unregistered number
  receives at most one note a day.
- **A language other than English** goes out only for lines whose `agreed` list names it; the rest go in English.

#### Withdrawing from a study

Staff withdraw a family on a case (`staff_actions.withdraw`). Every number of theirs gets the consent
`withdrawn` for that programme, and `router.Outbox` sends them nothing more for it. The chatbot's
`withdrawn(numbers)` hook, if it has one, does its own part: the Paediatrics one cancels check-ins. The platform
cancels the medicine reminders. The study's case data leaves the family out. Nothing is deleted.

### Backend modules

The platform (`src/shalamar/`):

| Module | Purpose |
|---|---|
| `whatsapp.py` | Meta Cloud API adapter (webhook, signature check, sending, uploads) |
| `router.py`, `plug.py`, `signup.py` | The shared number: which chatbot a message goes to, the menu, each chatbot's hooks and scheduled round; loading the chatbots CHATBOTS lists and their descriptions; sign-up |
| `emergencies.py` | The emergency words every chatbot shares, a list for each language |
| `replies.py`, `reply_items.py`, `items.py`, `typed.py` | What a chatbot says (`Reply`, plug items) and how it is sent within WhatsApp's limits; reading what families type |
| `languages.py`, `translation.py`, `voice.py`, `media.py` | The list of languages, translation, voice notes and pictures, the platform's and each chatbot's own |
| `sources.py`, `chart.py` | Where a chatbot's rules and questions come from; everything it can ask and conclude, drawn on a case's Path tab |
| `cases.py`, `staff_actions.py`, `assign.py` | Every programme's cases on the staff pages, through each chatbot's hooks; the shared actions (stop one chatbot or all of a family's, message, resume, doctor chat, pause one or all for everyone, alerts, taking a case) |
| `web.py`, `api_v2.py`, `api_models.py` | Staff portal server and its typed API (`/api/v2`); each chatbot adds its own routes (`staff_api`) |
| `auth.py`, `accounts.py`, `permissions.py`, `roles.py`, `access_admin.py` | Staff sign-in, accounts, permissions |
| `access.py`, `codes.py`, `chatlog.py`, `numbers.py`, `programmes.py` | Who may use the number, sign-in codes, the message log, a registered number, the programmes |
| `registering.py`, `store/people.py` | The Patient Registry for every chatbot: its form, a number and its people, search, codes; the people of a chatbot that keeps none of its own |
| `medicine.py`, `store/medicine.py` | Medicine reminders for any chatbot, in that chatbot's own words (`plug.Reminders`) |
| `study.py`, `store/study.py` | A chatbot's study: the doctor's own triage and findings on a case, and its de-identified case data (`plug.Study`) |
| `announcements.py`, `audit_log.py`, `store/audit.py` | Hospital notices; the tamper-evident audit trail |
| `bot_states.py` | Which chatbots are working, for System status: written by the WhatsApp service to `chatbots.json` beside the database, read by the staff pages |
| `health.py`, `restore.py`, `logs.py`, `settings.py`, `migrate.py`, `clock.py` | Health, backups, logging, settings, migrations, time |

The Paediatrics chatbot (`bots/paediatrics/src/shalamar_paediatrics/`):

| Module | Purpose |
|---|---|
| `bot.py`, `description.py` | The chatbot as the platform sees it (`make`, its hooks on the shared number and the staff pages), and what the platform says about it |
| `conversation/` | The conversation with a family: the way in for the platform (`flow.py`), which step answers a message (`dispatch.py`), the steps (`steps/`), the questions as families see them (`prompts.py`), and what every step is given: the family, its place, the rules and the store (`turn.py`) |
| `reading/` | Reading what a family writes: one reply to one question (`answers.py`), an age or a number of days (`ages.py`), what may be written at any point (`commands.py`), the symptoms named in their own words (`symptoms.py`) |
| `rules/` | The IMNCI rules: evaluation (`engine.py`), how far the answers can be relied on (`confidence.py`), the next question (`questions.py`), the explanation for staff (`story.py`), the guideline as a chart and what each question is for (`guideline.py`), when to check back and what to ask (`checkin_plan.py`) |
| `wording/` | What families read: the results (`results.py`), the question buttons (`question_replies.py`), the layout of a reply (`items.py`) |
| `follow_up/` | Sending the check-ins that are due |
| `staff/` | The staff routes and their shapes (`api.py`, `models.py`), the cases (`cases.py`, `case_chat.py`), moving a check (`movecase.py`), the Patient Registry (`registration.py`, `child_records.py`, `duplicates.py`), Shalamar's codes API (`integration_api.py`), the Audit Log entries (`audit.py`), the case data (`study_export.py`) |
| `child_codes.py` | The children's sign-in codes, used by the conversation and the staff pages |
| `store/` | Its tables and their queries |

A folder uses only those below it in this order: `bot.py`; `conversation/` and `staff/`, which do not use
each other; `follow_up/` and `child_codes.py`; `wording/`; `store/`; `description.py`; `reading/`;
`rules/`. Only `store/` queries the database; `rules/`, `reading/` and `wording/` do not use the store at
all. `bots/paediatrics/tests/test_folders.py` enforces this, with import-linter for the order, which is
set in `bots/paediatrics/pyproject.toml`. A family's place in the conversation has a fixed structure,
`Place` in `store/base.py`, which mypy checks.

Every function in the package states the types it takes and returns (mypy, set in the root
`pyproject.toml`). A function with more than 15 branches fails Ruff, and a file over 400 lines fails
`test_folders.py`.

### Data

- One SQLite file (`TRIAGE_DB`, `/data/triage.db` in Docker) with two owners. The platform's tables
  (`store.PlatformStore`): `household`, `household_phone`, `enrolment`, `consent`, `access_code`,
  `route`, `message`, `reply` (each reply until it is sent, and for 30 days after), `reminder_course`, `reminder_message`, `doctor_finding`, `study_code`, `hold` (a
  chatbot stopped for a family), `pause` (one chatbot, or all, paused for everyone), `alert`, `staff`, `audit` and the rest of sign-up and staff. The Paediatrics
  chatbot's (`shalamar_paediatrics.store.PaediatricStore`): `child`, `assessment`, `fact` (each answer),
  `finding` (each classification), `conversation`, `checkin`. Both use one connection per thread,
  and the changes from one message are saved together (`Connection.saving`). The chatbot reads
  platform data only through the platform's methods. Removing a family or correcting its number
  also removes or moves the chatbot's records (`on_forget`, `on_renumber`).
  `bots/paediatrics/tests/features/test_store_split.py` checks that neither owner touches the
  other's tables. `tests/features/test_chatbot_boundary.py` checks that no chatbot's SQL names a
  platform table.
- For a schema change, run `make migration m="what changes"`. Complete the migration file, then
  run `make check`. On start, the services back up and migrate the database. Older code refuses
  a newer database.

### APIs

| Prefix | Used by | Notes |
|---|---|---|
| `/api/v2` | Staff portal | Session cookie; permission per endpoint; contract in `frontend/openapi.json` |
| `/api/integration/v1` | Shalamar's systems | Issue a child's code by MR number (API key) |
| `/` on the WhatsApp service | Meta | Webhook (signed) |

After changing an endpoint, run `uv run python tools/export_openapi.py`. Then run
`cd frontend && npm run api:types`.

### Frontend

- Staff portal: `frontend/src/features/<page>/` (cases, registry, audit, staff, access, announcements,
  availability, alerts, system, help, auth). Each page has `api.ts` for its queries, and its
  components. The build goes to `frontend/dist`, which `web.py` serves.
- Each chatbot can provide panes and pages in `frontend/src/bots/<programme>/`. Paediatrics adds
  its action for moving a check to another child, and the children on a number. Each folder uses its programme name. Its `index.ts`
  declares the additions (`BotPages`, `features/parts/pages.ts`).
  `features/parts/own.tsx` discovers the folders. Each folder's code loads and fails independently.
  Nothing in `features/` imports a chatbot's folder. A programme without its own view uses the
  shared view drawn from its declarations.
- `npm run build`, `npm test`, `npx tsc -b`, `npx eslint .`.

## Development

### Setting up

Development requires Python 3.13, `uv` and Node. Run the following commands from the project folder.

```bash
make install                          # Python and staff page packages, and the commit hooks
cp .env.example .env                  # leave the WhatsApp settings blank
make build                            # the staff pages
uv run python -m shalamar.web         # the staff portal, port 8000
```

The command `uv run python -m shalamar.whatsapp` runs the WhatsApp service on port 8001. The service
requires Meta's settings. Follow the [installation guide](installation-guide.md) for server
installation.

### Tests

```bash
make check                         # everything: lint, types, API contract, both suites
uv run pytest                      # the platform's tests
uv run pytest bots/paediatrics/tests/test_safety.py -q
```

| Test | Guards |
|---|---|
| `bots/paediatrics/tests/test_safety.py` | Every danger sign → Emergency; no condition name or medicine reaches a family |
| `bots/paediatrics/tests/test_clinical_cases.py` | Cases written from the booklet give the expected result |
| `bots/paediatrics/tests/test_rules.py`, `bots/paediatrics/tests/data/vignettes.yaml` | Every rule at its cut-offs |
| `bots/paediatrics/tests/test_snapshot.py` | Results for ~1,700 generated children; any change shows for review |
| `bots/paediatrics/tests/test_family_messages.py` | Every message families can receive |
| `bots/paediatrics/tests/test_recorded_conversations.py` | 20 whole conversations, in English and Urdu, word for word, with what is saved afterwards. After an intended change, save them again: `bots/paediatrics/tools/record_conversations.py --update` |
| `bots/paediatrics/tests/features/` | One file per feature (consent, codes, check-ins, staff pages…) |
| `tests/features/` | The platform on its own: settings, dependencies, media names, Urdu numbers, that it imports no chatbot |

### Making changes

A developer can add a chatbot without changing platform code. [Adding a chatbot](#adding-a-chatbot)
provides the steps and a small working example.

- **What families see and hear** (the rules, every message and question, the Urdu, pictures,
  clips and voice notes) is clinical content. The tests show a changed result
  in the snapshot test (`bots/paediatrics/tests/test_snapshot.py`), and a changed message in
  `bots/paediatrics/tests/test_family_messages.py`.
- **Permissions.** Define a new permission in `permissions.py` and grant it in `config/access.yaml`.
  The code checks for a permission, never for a role.

## Adding a chatbot

```mermaid
flowchart TB
  subgraph yours [You write, in bots/your-chatbot]
    description[Its description: name, results,<br/>consent, study, reminders]
    conversation[Its conversation and rules]
    words[Its words, Urdu, recordings, tables]
    own[Optional: its own staff pages and tabs]
  end
  subgraph platform [The platform does, for every chatbot]
    signup[Registration, codes, consent, menu]
    sending[Sending, voice notes, language]
    staff[Case list, case page, alerts, roles]
    scheduled[Medicine reminders, study file]
  end
  description --> signup
  description --> staff
  description --> scheduled
  conversation --> sending
  conversation --> staff
  words --> sending
  own --> staff
```

The sections in Adding a chatbot are numbered. A reference to "section 6" means section 6 of this
part.


A chatbot is a Python package in `bots/`. The platform (`src/shalamar`) registers families, asks for
consent, sends messages and shows cases to staff. The chatbot asks its questions and determines
its replies. The `CHATBOTS` setting lists the chatbots. The platform does not name them.

This guide builds a small one called **appointments** (questions about an appointment, no medical advice). Copy it and change the names. The blocks below provide the example files.

- Run every command from the project folder.
- Each step describes the expected result.
- [Known limits](#known-limits) lists what a chatbot **cannot** do yet. Consult it before setting a
  date.
- [Section 14](#14-stable-or-about-to-change) identifies stable parts of the platform and those
  due to change.

### 1. Choose the names

| Name | Example | Rule |
|---|---|---|
| Programme (its id) | `appointments` | Lower-case letters, digits, `_`. Never change it once families use it. It must not appear in the platform's own text (a test checks) |
| Folder | `bots/appointments` | The same as the programme |
| Package | `shalamar_appointments` | The project name with `_` for `-` |
| Module to list | `shalamar_appointments.bot` | Must be called `bot` (a test looks for it) |
| Case prefix | `A` | 1 to 3 capital letters, not used by another chatbot. Cases are A-0001, A-0002 |

The layout:

```
bots/appointments/
  pyproject.toml
  languages/lines.yaml                  its lines, by id, in English and Urdu
  languages/en, ur/audio/               its recordings, once made
  src/shalamar_appointments/
    __init__.py                         empty
    description.py                      what the platform says about it
    bot.py                              the conversation, DESCRIPTION and make()
    store/__init__.py                   its tables
    store/migrations/                   how its tables are made
  tests/
```

### 2. The package file

File: `bots/appointments/pyproject.toml`

```toml
[project]
name = "shalamar-appointments"
version = "0.1.0"
description = "Example chatbot: questions about an appointment."
requires-python = ">=3.13,<3.14"
license = { text = "Proprietary" }
dependencies = ["shalamar-triage>=2.0,<3"]

[build-system]
requires = ["hatchling>=1.27,<2"]
build-backend = "hatchling.build"

[tool.hatch.build.targets.wheel]
packages = ["src/shalamar_appointments"]

[tool.uv.sources]
shalamar-triage = { workspace = true }

[tool.pytest.ini_options]
testpaths = ["tests"]
addopts = ["-q", "--strict-markers", "--strict-config", "-p", "no:cacheprovider"]
filterwarnings = ["ignore:Using `httpx` with `starlette.testclient`"]
```

Specify a version range for every other dependency. A test checks each range.

File: `bots/appointments/src/shalamar_appointments/__init__.py`

```python
```

### 3. The description

Everything the platform says or shows about the chatbot. **Every line a family sees is a draft until the project lead agrees it.**

File: `bots/appointments/src/shalamar_appointments/description.py`

```python
"""What the platform says and shows about the appointments chatbot (src/shalamar/plug.py)."""

from pathlib import Path

from shalamar.plug import Description, Outcome, Registers

HOME = Path(__file__).resolve().parents[2]  # bots/appointments
PROGRAMME = "appointments"

DESCRIPTION = Description(
    programme=PROGRAMME,
    name="Appointments",  # what staff read
    menu_line="Questions about an appointment",  # at most 72 characters
    # welcome="Welcome to ...",  # optional: above the language question, at most 200 characters
    button="Appointments",  # at most 20 characters
    pick_words=frozenset({"appointment"}),  # words that pick it while the menu waits
    register_line="Please register at Shalamar's appointments desk first.",
    case_prefix="A",
    consent="This chatbot takes questions about appointments at Shalamar. Staff read what you write. Do you agree?",
    consent_agree="I agree",  # at most 20 characters
    consent_decline="I don't agree",
    consent_thanks="Thank you.",
    consent_declined="No problem. You can write again at any time.",
    # Optional: a study question after the consent; either answer carries on, and only a yes is in
    # the study export. study_yes and study_no are buttons, at most 20 characters.
    # study_question="May we use your answers in a study, without your name?",
    # study_yes="Yes", study_no="No", study_declined="No problem, they will not be used.",
    # For the staff pages: every result a case can come to, most urgent first.
    outcomes=(
        Outcome("emergency", "Emergency", "red"),
        Outcome("phone_them", "Phone the family", "yellow"),
        Outcome("noted", "Request noted", "green"),
    ),
    attention_reasons={"asked_for_call": "The family asked for a phone call"},  # no digits
    # Without these two, staff cannot stop the chatbot for a family.
    stopped_line="The appointments chatbot is not available to you just now. In an emergency, call 1122.",
    resumed_line="The appointments chatbot is available to you again.",
    staff_messages=({"id": "will_call", "label": "We will call", "text": "Shalamar staff will phone you."},),
    # Who staff register for it in the Patient Registry: one person per number, by name.
    registers=Registers(),
    languages=HOME / "languages",  # its Urdu, spoken versions and recordings
)
```

The limits are WhatsApp's. A line that is too long, in English or in agreed Urdu, stops the chatbot loading. So does a `name`, `button` or
pick word (in any language) that a chatbot listed before it in `CHATBOTS` already uses.

Other fields: `time_limit` (seconds for one message, 20 unless you change it), `steps_word`, and `paused_line`, your words while staff have your chatbot paused for everyone (the platform's "not available" line unless you give one; it must say to call 1122). `plug.Description` explains each.

#### Its results

A chatbot can define any number of results. Each `Outcome` contains an id, the words staff read
and a colour. The case list, filter, home page and case page use these results. The Help page
also lists them. The example defines four results.

```python
DESCRIPTION = Description(
    ...,
    outcomes=(
        Outcome("emergency", "Go to emergency", "red"),
        Outcome("two_days", "Seen within two days", "orange"),
        Outcome("this_week", "Seen this week", "yellow"),
        Outcome("home", "Manage at home", "green"),
    ),
)
```

- Supply the **id**, never the words or colour, as the `outcome` of a case, reason or rule.
  `None` means that the case has no result yet.
- The colours in order of urgency are **red, orange, yellow, green, blue**. List results in that
  order. Two results may share a colour.
- **`told`**, optional: what the family is told, in one line for the Help page: `Outcome("home", "Manage at home", "green", told="The family ...")`.
- **Red means an emergency, and only that.** The staff pages count red cases as emergencies and keep them under "Needs attention" for six hours.
- The platform refuses an undeclared id. The list shows "Details withheld" and the case page does
  not open. Keep an old id declared while cases still use it.

To add a colour, change only `Colour` in `src/shalamar/plug.py` and `LOOK` in
`frontend/src/features/cases/colours.ts`. Keep both in order of urgency. Run
`tools/export_openapi.py` and `npm run api:types`. A test fails if the two do not match.

#### Who it registers

The Patient Registry is a single page for every chatbot. The chatbot declares whom it registers.
The platform provides the form, the number's page, the search and the codes.
**Never build your own registration page.**

```python
from shalamar.plug import Description, Field, Registers

    registers=Registers(
        one="patient",  # what staff call one of them, and many
        many="patients",
        several=False,  # True: more than one person on a number
        fields=(
            Field("name", "Name"),  # always there, as text and required
            Field("mr", "MR number", "mr", required=False),
            Field("visit", "Type of visit", "choice", options=("New", "Follow-up")),
        ),
        ask_first=("What staff read to the family before ticking that they agree.", "", ""),  # English, agreed Urdu, Punjabi
        sheet=(),  # a longer study sheet, if there is one: (heading, words) for each point, as catalogue lines
        slip_line=("Appointments on WhatsApp", "", ""),  # under the hospital's name on the printed slip: English, Urdu, Punjabi
    ),
```

- The kinds are `text`, `date`, `mr` and `choice`. No two of your people can share an `mr` number.
- The `sheet` is shown to staff in every language that has all of its points, one tab each. A language with a
  point missing is left out.
- Without `registers`, staff give one code for the number and there is nothing to fill in.
- The platform keeps your people. Read them with `platform.people(PROGRAMME, phone)`.
- **Only if you must keep them in your own tables**, as the Paediatrics chatbot does, write all four:
  `register_subject`, `subjects`, `edit_subject`, `find_subjects` (`src/shalamar/registering.py`).
  One without the others stops the chatbot loading.
- Staff see only the people registered for the chatbots of their own programmes. A family can use
  several chatbots, and each chatbot has its own consent tick and its own code.

### 4. Its tables

A chatbot keeps its tables in the platform's database and uses the platform's connection. The
chatbot requires a migration chain and a small store.

Rules:

- Start table names with the programme to avoid clashes.
- Never read or write a platform table in SQL (a test checks). Use the platform's methods.
- End each write with `with self.db:`. A write left open locks the database for every family.
- Handle family removal with `on_forget`, using the programme and its case ids. Handle number
  corrections with `on_renumber`. Otherwise the chatbot's records remain.

File: `bots/appointments/src/shalamar_appointments/store/__init__.py`

```python
"""The appointments chatbot's own table, in the platform's database on the platform's connection."""

from __future__ import annotations

import sqlite3
import uuid
from datetime import UTC, datetime
from pathlib import Path

from shalamar import cases, migrate
from shalamar.store import PlatformStore
from shalamar_appointments.description import PROGRAMME

CHAIN = migrate.register(migrate.Chain(PROGRAMME, Path(__file__).parent / "migrations", "alembic_version_appointments"))


def _now() -> str:
    return datetime.now(UTC).isoformat(timespec="seconds")


class Store:
    def __init__(self, platform: PlatformStore) -> None:
        self.platform = platform
        migrate.upgrade(platform.path, CHAIN)  # its table, created or brought up to date
        platform.on_forget(self._forget)
        platform.on_renumber(self._renumber)

    @property
    def db(self) -> sqlite3.Connection:
        return self.platform.db

    def start(self, phone: str) -> dict:
        ref = f"{PROGRAMME}-{uuid.uuid4().hex}"  # unique across every chatbot
        with self.db:
            self.db.execute(
                "INSERT INTO appointments_request (ref, phone, step, started_at) VALUES (?,?,'topic',?)",
                (ref, phone, _now()),
            )
        cases.number_of(self.platform, PROGRAMME, ref)  # its case number, given now
        row = self.get(ref)
        assert row is not None  # noqa: S101 - just written
        return row

    def get(self, ref: str) -> dict | None:
        r = self.db.execute("SELECT * FROM appointments_request WHERE ref=?", (ref,)).fetchone()
        return dict(r) if r else None

    def latest(self, phone: str) -> dict | None:
        r = self.db.execute(
            "SELECT * FROM appointments_request WHERE phone=? ORDER BY rowid DESC LIMIT 1", (phone,)
        ).fetchone()
        return dict(r) if r else None

    def every(self) -> list[dict]:
        return [dict(r) for r in self.db.execute("SELECT * FROM appointments_request ORDER BY rowid")]

    def topic(self, ref: str, topic: str) -> None:
        with self.db:
            self.db.execute("UPDATE appointments_request SET topic=?, step='day' WHERE ref=?", (topic, ref))

    def finish(self, ref: str, outcome: str, day: str = "") -> None:
        with self.db:
            self.db.execute(
                "UPDATE appointments_request SET outcome=?, day=?, step='done', finished_at=? WHERE ref=?",
                (outcome, day, _now(), ref),
            )

    # The check-in: `checkin` is '' (none), 'due', 'asked', then 'yes', 'no', 'unanswered' or 'cancelled'.
    def check_in_at(self, ref: str, when: datetime) -> None:
        with self.db:
            self.db.execute(
                "UPDATE appointments_request SET checkin='due', checkin_at=? WHERE ref=?",
                (when.astimezone(UTC).isoformat(timespec="seconds"), ref),
            )

    def check_ins_due(self, now: datetime) -> list[dict]:
        return [
            dict(r)
            for r in self.db.execute(
                "SELECT * FROM appointments_request WHERE checkin='due' AND checkin_at<=? ORDER BY checkin_at",
                (now.astimezone(UTC).isoformat(timespec="seconds"),),
            )
        ]

    def set_check_in(self, ref: str, state: str) -> None:
        with self.db:
            self.db.execute("UPDATE appointments_request SET checkin=? WHERE ref=?", (state, ref))

    def cancel_check_ins(self, phones: list[str]) -> None:
        with self.db:
            self.db.executemany(
                "UPDATE appointments_request SET checkin='cancelled' WHERE phone=? AND checkin IN ('due', 'asked')",
                [(p,) for p in phones],
            )

    # A family removed, or its number corrected. The platform commits: do not commit here.
    def _forget(self, households: list[str], phones: list[str]) -> dict:
        refs = [r["ref"] for r in self.every() if r["phone"] in phones]
        self.db.executemany("DELETE FROM appointments_request WHERE ref=?", [(ref,) for ref in refs])
        n = len(refs)
        return {
            "counts": {"appointment_requests": n},
            "counted": [(n, "appointment request", "appointment requests")],  # for the Audit Log
            "cases": refs,  # its own ids; the platform finds their case numbers
            "programme": PROGRAMME,
        }

    def _renumber(self, old: str, new: str) -> None:
        self.db.execute("UPDATE appointments_request SET phone=? WHERE phone=?", (new, old))
```

The following files create the table. Copy the template unchanged for later migrations.

```bash
mkdir -p bots/appointments/src/shalamar_appointments/store/migrations/versions
cp bots/paediatrics/src/shalamar_paediatrics/store/migrations/script.py.mako \
   bots/appointments/src/shalamar_appointments/store/migrations/
```

File: `bots/appointments/src/shalamar_appointments/store/migrations/__init__.py`

```python
```

File: `bots/appointments/src/shalamar_appointments/store/migrations/versions/__init__.py`

```python
```

File: `bots/appointments/src/shalamar_appointments/store/migrations/env.py`

```python
"""How Alembic reaches the database for the appointments chatbot's migrations (src/shalamar/migrate.py)."""

from __future__ import annotations

from alembic import context

from shalamar import migrate

migrate.run_env(context)
```

Write the first migration manually. The number consists of the first two letters of the programme
followed by `0001`.

File: `bots/appointments/src/shalamar_appointments/store/migrations/versions/ap0001_requests.py`

```python
"""The appointments chatbot's one table: each request, and how far it has got.

Revision: ap0001
Follows:  (the first)
Created:  2026-12-23"""

from alembic import op

revision = "ap0001"
down_revision = None
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute(
        """
        CREATE TABLE appointments_request (
          ref TEXT PRIMARY KEY,
          phone TEXT NOT NULL,
          step TEXT NOT NULL,
          topic TEXT NOT NULL DEFAULT '',
          day TEXT NOT NULL DEFAULT '',
          outcome TEXT,
          started_at TEXT NOT NULL,
          finished_at TEXT,
          checkin TEXT NOT NULL DEFAULT '',
          checkin_at TEXT
        )
        """
    )


def downgrade() -> None:
    op.execute("DROP TABLE appointments_request")
```

**Later changes.** Never edit a merged migration. Once the chatbot is listed, add the next migration
as described in section 9.

```bash
CHATBOTS=shalamar_appointments.bot make migration m="add a note" chain=appointments
```

Complete the generated file before loading the chatbot. Until the file is complete, the chatbot
does not load and every family receives "not available". The example shows the change.

```python
op.execute("ALTER TABLE appointments_request ADD COLUMN note TEXT NOT NULL DEFAULT ''")
```

To undo a migration that no one else has used, delete the file. The services then refuse a
database already moved to that migration. Test migrations on a disposable database.

The command writes `ap0002_add_a_note.py`. Complete the generated file.

A chatbot that retains no family information may use `make(data_dir)` without a store. Anything it
writes in `data_dir` is **not** removed with the family.

**When an update changes your questions.** Save with each check which version of the questions it was
started with. When a message arrives for a check started with another version, close that check, reply
with the platform's agreed words (`signup.WORDS["updated"]`, which have their Urdu and voice notes) and
begin again at the next message. Leave a finished check, and a result already given, as they are.
Paediatrics does this in `Conversation._questions_changed`, with a fingerprint of its rulebook
(`Engine.questions_version`). Without it, a family can be left on a question that is no longer there.

### 5. The conversation

#### What happens to one message

```mermaid
flowchart TD
  m([A message arrives]) --> code{A code accepted<br/>from this number?}
  code -- "no" --> ask[Asks for the code, or says<br/>the number is not registered]
  code -- "yes" --> em{A shared emergency word,<br/>and a chatbot not stopped or paused?}
  em -- "yes" --> help[Emergency reply, and an alert to staff]
  em -- "no" --> setup{Language and<br/>chatbot chosen?}
  setup -- "no" --> menu[Asks the language, or shows the menu]
  setup -- "yes" --> consent{Consent given<br/>for this chatbot?}
  consent -- "no" --> askc[Asks this chatbot's consent]
  consent -- "yes" --> stop{With a doctor, stopped<br/>or paused?}
  stop -- "yes" --> kept[Kept for staff. Your chatbot is not asked]
  stop -- "no" --> handle[["Your handle()"]]
  handle -- "answers in time" --> send[Changed to the family's language,<br/>voice note added, sent, kept in the case]
  handle -- "fails or is too slow" --> na[Says it is not available,<br/>and staff get an alert]
```

The platform requires three methods.

| Method | When | Gives |
|---|---|---|
| `open(patient)` | Picked from the menu, or consent just agreed | The waiting question, or a new one |
| `handle(patient, text, message_id=...)` | Every message after that | The answer |
| `finished(patient)` | After each answer | `True` once there is an outcome |

`patient` is the family's number. Each answer is a list of items (`src/shalamar/items.py`):

| Kind | Example |
|---|---|
| Words | `Item("text", "Thank you.")` |
| A question with buttons | `Item("choice", "Which?", options=[{"id": "a", "label": "First"}])` |
| Picture, clip, voice note | `Item("image", "words under it", file=Path(...))`, also `"video"`, `"voice"` |
| Map pin | `Item("location", place={"latitude": ..., "longitude": ..., "name": ..., "address": ...})` |

Up to 3 options of 20 characters each appear as buttons. Up to 10 options of 24 characters each
appear as a list. The service sends additional options as numbered text and alerts staff.

The following behaviour affects message handling.

- A tapped button reaches `handle` as the option's **id** in `text`. Families also type messages, so
  the chatbot must accept words.
- **Write in English.** The platform changes it to agreed Urdu as it sends.
- With one chatbot, the platform does not display a menu. Every message goes to `handle`,
  including "thanks" after a result.
- With several chatbots, the menu returns after a result unless `follows_outcome` indicates that the
  message still belongs to the chatbot.
- The platform tells families that they can type "urdu" or "english" to change the language.
  **After sign-up, the chatbot must handle these words.**
- If a method raises or exceeds the time limit, the family receives the "not available" line and
  staff receive an alert. Do not catch every exception in the chatbot.
- **Everything one message changes is saved together** with the answer when the method returns. If
  the method raises or exceeds the time limit, the service keeps only alerts at level `bad`. This
  applies only to tables in the shared database on the platform's connection.
- **Complete slow work, such as a call to another service, before the first database change.** From
  that change until the method returns, no other chatbot or staff page can save.
- **A hook that only answers a question must not change anything** (`case`, `cases`, `awaits_reply`,
  `follows_outcome`, `yes_or_no`, `tap_state`). The platform may call it while another message is being
  saved. A change would make the hook wait for that save.

File: `bots/appointments/src/shalamar_appointments/bot.py`

```python
"""The appointments chatbot: one question or two, then an outcome. An example, with no medical advice."""

from __future__ import annotations

import hashlib
from datetime import UTC, datetime, timedelta
from pathlib import Path

from shalamar import emergencies
from shalamar.items import Item
from shalamar.plug import Exchange
from shalamar.replies import Reply
from shalamar.router import Outbox
from shalamar.signup import UNREADABLE_MID_CHECK, WORDS
from shalamar.store import PlatformStore
from shalamar.typed import _tidy, _wants_language
from shalamar_appointments.description import DESCRIPTION, PROGRAMME
from shalamar_appointments.store import Store

__all__ = ["DESCRIPTION", "make"]

TOPIC = "What would you like to do?"
TOPICS = {"book": "Book a visit", "change": "Change a visit", "call": "Ask for a call"}
DAY = "Which day would suit you? For example: Monday morning."
NOTED = "Thank you. We have noted: {quote}. The appointments desk will reply."
CALL = "Thank you. The appointments desk will phone you."
EMERGENCY = "If this is an emergency, go to Shalamar emergency now or call 1122."
WELCOME = "You are welcome."
OLD_BUTTON = "That button is from an earlier question."
CHECK_IN = "Did the appointments desk reply to you?"
HEARD = {"heard": "Yes", "not_heard": "No, not yet"}
GLAD = "Good. Thank you for telling us."
CHASED = "Sorry about that. We have told the appointments desk to phone you."
# Within 24 hours of the family's last message, so that WhatsApp lets it through.
CHECK_IN_AFTER = timedelta(hours=20)
CHECK_IN_WITHIN = timedelta(hours=3)  # not sent by then (the server was off): not sent at all
# A placeholder: the real list is the shared one, once it is built (section 6 of the guide).
EMERGENCY_WORDS = {"emergency", "1122", "ایمرجنسی"}
THANKS = {"thanks", "thank you", "shukriya", "شکریہ"}


def _emergency(text: str | None) -> bool:
    return bool(EMERGENCY_WORDS & set(_tidy(text or "").split()))


class AppointmentsBot:
    def __init__(self, store: Store) -> None:
        self.store = store

    # ---- the three methods every chatbot has -------------------------------------------------
    def open(self, patient: str) -> list[Item]:
        return [self._question(self._unfinished(patient) or self.store.start(patient))]

    def handle(self, patient: str, text: str | None = None, *, message_id: str | None = None) -> list[Item]:
        said = _tidy(text or "")
        row = self._unfinished(patient)
        if _emergency(text):  # first, on every message
            self.store.finish((row or self.store.start(patient))["ref"], "emergency")
            return [Item("text", EMERGENCY)]
        if language := _wants_language(text or ""):
            self.store.platform.set_family_language(patient, language)
            name = next(o["in_this"] for o in WORDS["language"]["options"] if o["id"] == language)
            switched = Item("text", WORDS["language"]["switched"].format(language=name))
            return [switched, self._question(row)] if row else [switched]
        if self.awaits_reply(patient) and (answered := self._checked_in(patient, said)):
            return answered
        if row is None:
            return [Item("text", WELCOME)] if said in THANKS else self.open(patient)
        if row["step"] == "topic":
            topic = next((t for t, label in TOPICS.items() if said in (t, _tidy(label))), None)
            if topic is None:
                return [self._question(row)]
            if topic == "call":
                self.store.finish(row["ref"], "phone_them")
                return [Item("text", CALL)]
            self.store.topic(row["ref"], topic)
            return [Item("text", DAY)]
        if not said:
            return [self._question(row)]
        day = " ".join((text or "").split())[:200]
        self.store.finish(row["ref"], "noted", day)
        self.store.check_in_at(row["ref"], datetime.now(UTC) + CHECK_IN_AFTER)
        return [Item("text", NOTED.format(quote=day))]

    def finished(self, patient: str) -> bool:
        row = self.store.latest(patient)
        return row is not None and row["step"] == "done"

    # ---- its cases and alerts on the staff pages (src/shalamar/cases.py) ---------------------
    def cases(self) -> list[dict]:
        return [self._row(r) for r in self.store.every()]

    def case(self, ref: str) -> dict | None:
        r = self.store.get(ref)
        if r is None:
            return None
        asked = [TOPICS[r["topic"]]] if r["topic"] else []
        said = {"in": "family", "out": "chatbot"}
        return {
            **self._row(r),
            "sections": [{"heading": "Request", "lines": [*asked, *([r["day"]] if r["day"] else [])]}],
            "conversation": [
                {
                    "who": "staff" if m["kind"] in ("staff", "doctor") else said[m["direction"]],
                    "text": m["text"],
                    "at": m["at"],
                }
                for m in self.store.platform.messages(ref)  # the platform's log, kept under case_of
            ],
        }

    def has_case(self, ref: str) -> bool:
        return self.store.get(ref) is not None

    def case_of(self, patient: str) -> str | None:
        row = self.store.latest(patient)
        return row["ref"] if row else None

    def alerts(self, patient: str) -> list[dict]:
        row = self.store.latest(patient)
        if row and row["outcome"] == "emergency":
            return [{"ref": row["ref"], "level": "bad", "title": "Emergency: phone the family", "detail": ""}]
        if row is None:
            return []
        found = []
        if row["outcome"] == "phone_them":
            found.append(("warn", "A family asked for a phone call"))
        if row["checkin"] == "no":
            found.append(("warn", "A family is still waiting for a reply"))
        return [{"ref": row["ref"], "level": level, "title": title, "detail": ""} for level, title in found]

    # ---- its check-in: "did they reply to you?", the next day ---------------------------------
    def due(self, now: datetime, outbox: Outbox) -> list[str]:
        """The platform calls this every 30 seconds. What it did, for the log: no names or numbers."""
        done = []
        for found in self.store.check_ins_due(now):
            phone, ref = found["phone"], found["ref"]
            with outbox.lock(phone):  # a message from the family waits until this is finished
                row = self.store.latest(phone)
                if row is None or row["ref"] != ref or row["checkin"] != "due":
                    self.store.set_check_in(ref, "cancelled")  # they have started something new
                    continue
                if now - datetime.fromisoformat(row["checkin_at"]) > CHECK_IN_WITHIN:
                    self.store.set_check_in(ref, "cancelled")
                    continue
                platform = self.store.platform
                route = platform.route(phone) or {}
                if route.get("bot") not in (None, PROGRAMME) and not route["finished"]:
                    continue  # part-way through another chatbot: never cut in
                family = platform.family_of("whatsapp", phone)
                if platform.held(family, PROGRAMME) or platform.doctor_active("whatsapp", phone):
                    continue  # staff have the family: tried again at the next round
                question = self._check_in()

                def ask(ref: str = ref, question: Item = question) -> list[Item]:
                    self.store.set_check_in(ref, "asked")
                    return [question]

                if outbox.send(phone, ask):  # "asked" is saved with the question, never without it
                    outbox.keep(phone, Exchange(text=None, replies=(question,), case=ref))
                    done.append(f"{ref} check-in asked")
                else:
                    self.store.set_check_in(ref, "cancelled")  # it did not go: nothing to wait for
        return done

    def awaits_reply(self, patient: str) -> bool:
        """The check-in was asked, so the next message is its answer, whatever the menu says."""
        row = self.store.latest(patient)
        return row is not None and row["checkin"] == "asked"

    def withdrawn(self, numbers: list[str]) -> None:
        """Staff withdrew the family from the study: nothing more is sent."""
        self.store.cancel_check_ins(numbers)

    def _stopped_waiting(self, patient: str) -> bool:
        """Whether it was waiting for its check-in's answer; it is not any more."""
        row = self.store.latest(patient)
        if row is None or row["checkin"] != "asked":
            return False
        self.store.set_check_in(row["ref"], "unanswered")
        return True

    def _check_in(self) -> Item:
        return Item("choice", CHECK_IN, options=[{"id": k, "label": v} for k, v in HEARD.items()])

    def _checked_in(self, patient: str, said: str) -> list[Item]:
        """The reply to its check-in; nothing if this is not one. Asked once, never again: until this
        stops waiting, every message comes here, even "menu"."""
        row = self.store.latest(patient)
        answer = next((k for k, label in HEARD.items() if said in (k, _tidy(label), _tidy(label).split(",")[0])), None)
        if row is None:
            return []
        self.store.set_check_in(row["ref"], {"heard": "yes", "not_heard": "no"}.get(answer or "", "unanswered"))
        if answer is None:
            return []
        return [Item("text", GLAD if answer == "heard" else CHASED)]

    # ---- optional ----------------------------------------------------------------------------
    def answer_first(self, channel: str, number: str, text: str) -> list[Reply] | None:
        """An emergency before the consent is agreed. It raises the alert itself."""
        return self._urgent(number) if _emergency(text) else None

    def _urgent(self, number: str) -> list[Reply]:
        self.store.platform.add_alert(
            "appointments_emergency",
            "Emergency: phone the family",
            level="bad",
            sender_id=number,
            programme=PROGRAMME,
        )
        return [Reply("note", EMERGENCY)]

    def emergency(self, channel: str, number: str, text: str) -> list[Reply] | None:
        """Its emergency reply, whatever state the family is in, with its own alert. The platform asks
        for it when it finds one of the shared emergency words."""
        return self._urgent(number) if emergencies.found(text) or _emergency(text) else None

    def follows_outcome(self, patient: str, text: str) -> bool:
        return _tidy(text) in THANKS or _emergency(text)

    def unreadable(self, patient: str, what: str) -> list[Item]:
        """A photo or voice note."""
        waiting = [] if self._stopped_waiting(patient) else self.open(patient)
        return [Item("text", UNREADABLE_MID_CHECK), *waiting]

    def tap_state(self, patient: str) -> str:
        """Which question is waiting: exactly 8 hexadecimal characters."""
        row = self.store.latest(patient)
        now = f"{row['ref']}:{row['step']}:{row['checkin'] == 'asked'}" if row else "none"
        return hashlib.sha256(now.encode()).hexdigest()[:8]

    def stale_tap(self, patient: str) -> list[Item]:
        self._stopped_waiting(patient)
        row = self._unfinished(patient)
        return [Item("text", OLD_BUTTON), *([self._question(row)] if row else [])]

    # ---- its own -----------------------------------------------------------------------------
    def _unfinished(self, patient: str) -> dict | None:
        row = self.store.latest(patient)
        return row if row and row["step"] != "done" else None

    def _question(self, row: dict) -> Item:
        if row["step"] == "day":
            return Item("text", DAY)
        return Item("choice", TOPIC, options=[{"id": k, "label": v} for k, v in TOPICS.items()])

    def _row(self, r: dict) -> dict:
        """One case, with only the keys the list accepts."""
        return {
            "ref": r["ref"],
            "patient": "",  # the name, if you know it: the list shows only initials
            "phone": r["phone"],
            "state": "finished" if r["step"] == "done" else "open",
            "outcome": r["outcome"],
            "started_at": r["started_at"],
            "completed_at": r["finished_at"],
            "attention": "asked_for_call" if r["outcome"] == "phone_them" else None,
        }


def make(data_dir: Path, platform: PlatformStore) -> AppointmentsBot:
    """`platform` must have this name: the platform's store is given only to a parameter called so."""
    return AppointmentsBot(Store(platform))
```

#### Cases and alerts

- **`cases()`** supplies every case. The platform accepts only the keys listed at the top of
  `cases.py`. A case with any other key is listed as "Details withheld", and staff receive one alert
  a day.
- **`case(ref)`** supplies one case for its page. It supplies `sections` and, when available,
  `reasons`, `rules_version`, `answered` and `found`. A case in the wrong format does not open
  ("Could not open this case"). The log records the reason. The page shows the conversation from
  the platform's log, including the pictures and buttons the family saw. The page uses the supplied
  `conversation` only when the log has none.
- **Also shown, where `case(ref)` gives them:** `told` (the result in fuller words than its label), `mr`, `about` (short remarks beside the patient, such as "vaccines up to date"), `cautious` (what was only treated as possible, in the same form as `reasons`) and `marks` (what the chatbot made of each message). The top of `cases.py` lists the keys.
- **Every chatbot's cases use the same page.** To add an action of its own under the top of a case, export `caseExtra` from the chatbot's `index.ts`; the Paediatrics chatbot uses it to move a check to another child.
- **A message that never reached the family** appears in the conversation as "Not delivered", with its words and the reason. The platform records it; `case_of` decides the case.
- **`case_of(patient)`** assigns messages and alerts to the correct case. Implement this method
  for every chatbot.
- **`ref`** must be unique across all chatbots. Use letters, digits, `_` and `-`, with a maximum
  length of 64. Start it with the programme.
- **`alerts(patient)`** is called after every answer. The platform raises each case and title
  combination once.
- The platform assigns a case number (A-0001) when the list opens or an alert names the case. The
  example requests the number at the start (`cases.number_of`) so that numbers follow the order in
  which cases began.
- Staff see only the programmes they work in. Add the programme to their accounts on Staff Accounts.
- Opening, taking, reviewing, stopping and withdrawing a case need no code from you.

#### Where a result and a question come from

Declare the documents once so that staff can see the reason and its source:

```python
DESCRIPTION = Description(
    ...,
    sources=(Source("protocol", "Clinic protocol (2026)", HERE / "protocol.pdf"),),
    questions={
        "days": Question(
            "How many days have you had it?",
            records="how long it has lasted",
            rules=(Rule("Needs a visit today", outcome="see_today", source="protocol", page=4),),
        )
    },
)
```

- **A question:** name it on the item that asks it, `Item("text", "How many days...", question="days")`. Staff get a "?" beside it. The family sees nothing.
- **A result:** `case(ref)` gives `reasons`, a list of `{"title", "text", "outcome", "source", "page"}`.
  Add `"where"` to describe the place in words ("Table 3, page 12").
- **The rules version:** `case(ref)` gives `rules_version`, the version the case was **answered**
  with. Keep it with the case. Never calculate it again later.
- A source's file is a PDF in your folder, or `None` if you may not share it. Only signed-in staff of your programme can open it.

#### The Path tab

Declare everything the chatbot can ask and conclude. Each case then has a **Path** tab showing
the whole chart and the case's route.

```python
DESCRIPTION = Description(
    ...,
    path=(
        Area(
            "Fever",
            ("fever", "days"),  # ids in `questions`, in the order they are asked
            {"long_fever": Result("Fever for 3 days or more", "see_today", source="protocol", page=4)},
            gated=True,  # a "no" to the first question skips the rest of the area
            # gate_at=1: the second question decides instead, and the first is always asked
        ),
    ),
)
```

`case(ref)` then gives the route:

- **`answered`** contains `{"question", "answer"}` for each answered question, in order. The
  `steps` value in `cases()` contains only the count. Optional fields are `concern` (`True` if the
  answer is a worrying one), `unsure`, `how` ("tapped a button"), `quote` (the family's own words),
  `at` and `changed_from`.
- **`found`** contains the ids of the results reached, or `{"result", "certain": False}` for a result
  treated only as possible. The chart fills in the box for the case's own `outcome`.

Draw both from the rules themselves so that the chart agrees with the chatbot. The chart omits
questions or results that it does not contain.

#### Optional methods

Add an optional method only when the chatbot needs it.

| Method | For |
|---|---|
| `answer_first(channel, number, text)` | What cannot wait for sign-up, such as an emergency. Gives `Reply` objects |
| `emergency(channel, number, text)` | Your emergency reply alone, or `None`. Asked when the platform finds a shared emergency word, whether or not they have agreed to your consent, and about every typed message while a doctor is talking with them; never while your chatbot is off for them (section 6). **It alerts your own staff itself.** Answer within 3 seconds, or the platform gives the general reply |
| `follows_outcome(patient, text)` | A message after the outcome that is still yours |
| `starts_again(number, text)` | `True` if these words would start an unfinished check again, so it is not started during a pause before an update |
| `unreadable(patient, what)` | A photo or voice note |
| `tap_state`, `stale_tap` | Old buttons, which stay tappable for ever. Write both |
| `due`, `awaits_reply`, `withdrawn` | Check-ins (below) |
| `medicine_started`, `yes_or_no` | Medicine reminders (below) |
| `study_case`, `study_rows` | Its study (below) |
| `forget(phones)` | Staff removed the family. Only for a chatbot that keeps records **outside** the platform's database; the example uses `on_forget` instead |
| `begin`, `code_accepted`, `codes_accepted`, `wrong_code`, `subject_label`, `case_now` | Taking part in sign-up (`signup.py`) |
| `staff_part`, `staff_act` | Its own parts of the staff pages (below) |
| `case_reach`, `case_subject`, `audit_names`, `staff_api` | Where a case's family is and who it is about, for a chatbot that keeps its own patients; its own names in the Audit Log; and routes that check who is asking themselves. The Paediatrics chatbot has them. Use parts instead where possible |

#### Its own parts of the staff pages

A **part** is a graph, table or form that only this chatbot needs. It appears as a tab on the
chatbot's cases or as a page in the account menu. Both steps below take place in the chatbot's own
folders, and no shared file changes.

**1. Declare it, and answer for it,** in the chatbot's module:

```python
DESCRIPTION = Description(..., parts=(Part("visits", "Visits", acts="act_on_cases"),))


def staff_part(self, part: str, ref: str | None) -> dict:
    return {"visits": self.store.visits(ref)}  # plain data: words, numbers, lists


def staff_act(self, part: str, ref: str | None, sent: dict, by: dict) -> dict:
    if not sent.get("note"):
        raise Refused("Write a note first.")  # shown to the staff member as it is
    self.store.add_note(ref, sent["note"], by["name"])
    return self.staff_part(part, ref)
```

**2. Draw the component** in `frontend/src/bots/<programme>/`. The folder uses the programme's name
and is discovered by that name. Place each component in its own file, such as `Visits.tsx`:

```tsx
import type { PartProps } from '@/features/parts/pages';

export function Visits({ data }: PartProps<{ visits: string[] }>) {
  return (
    <ul>
      {data.visits.map((v) => (
        <li key={v}>{v}</li>
      ))}
    </ul>
  );
}
```

`index.ts` specifies the part that each component draws.

```ts
import type { BotPages } from '@/features/parts/pages';

import { Visits } from './Visits';

const pages: BotPages = { parts: { visits: Visits } };
export default pages;
```

`help` in `index.ts` adds the chatbot's own lessons to the Help page, under the chatbot's name.

**Help stays in step with the code.** Each lesson is one task and names the permissions it needs
(`needs`), so each account sees only its own tasks. Three checks fail when Help falls behind:

- `HelpPage.test.tsx`: every permission in `src/shalamar/permissions.py` is in a lesson's `needs`
  (or in `NO_LESSON`), and every portal page has an entry in `PAGE_HELP`, the lesson its ? opens.
- `tools/check_help.sh` (the "Help kept current" check on pull requests): a change to a staff page,
  a chatbot's staff pages or the permissions also changes Help, or a commit message has the line
  `Help: unchanged`.
- A lesson with `video: true` shows its Watch button only once `help-videos/<lesson id>.mp4` exists
  (see `help-videos/README.md`). Record the video again when a page it shows changes.

- **The platform checks who is asking** before either method is called: signed in, working in this programme, and allowed `needs` (to see it) or `acts` (to do something on it). It writes the Audit Log. `ref` is always one of your own cases, or `None` for a page in the menu.
- **`where="menu"`** places the part in the account menu, under the chatbot's name.
- **Each part fails independently.** An error, a slow answer or a crash while drawing shows a
  message in its place. The case and other chatbots continue. Code that does not compile still
  stops the build. Run `npm run check` before a pull request.
- A feature that two chatbots need belongs in the platform. Each chatbot supplies its own values.
  Raise the shared requirement before writing a second copy.

#### Check-ins

```mermaid
sequenceDiagram
  participant P as Platform
  participant C as Your chatbot
  participant F as Family
  loop about every 30 seconds
    P->>C: due(now, outbox)
    C->>P: outbox.send(number, question)
    alt withdrawn, stopped, or with a doctor
      P-->>C: False: try again later, or drop it
    else
      P->>F: the question
      P-->>C: True
    end
  end
  F->>P: answers
  P->>C: awaits_reply(number)
  C-->>P: yes
  P->>C: handle(number, answer)
```

The example asks after 20 hours whether the desk replied. The following rules apply.

- **`due(now, outbox)`** is called every 30 seconds. Use the supplied `now` so that tests can move
  the clock.
- **Send only through `outbox.send`.** It uses the family's language and never writes to a family withdrawn from your study.
- **Hold `outbox.lock(phone)`** while you decide and send, and look at your record again inside it.
- **Give `send` a function that marks it as asked and returns the messages.** The mark and messages
  are saved together. If the service stops before sending, it sends the messages when it starts
  again. If `send` returns `False`, stop waiting for an answer.
- **Set a latest time.** After a long stop, a late round must not send yesterday's question.
- **Never interrupt another chatbot.** Check `route` first. Wait if the family is part-way through
  a check.
- **Keep the sent messages** with `outbox.keep` so that staff can see them on the case page.
- **Look for a stopped family and a doctor's chat first** (`held`, `doctor_active`), so that your question waits until they are over. If you don't, `outbox.send` still refuses (`False`). `held(family, PROGRAMME)` is your chatbot's own stop: a family can have another chatbot stopped and yours running. A pause for everyone is handled for you.
- **`awaits_reply` is powerful: use it for one message only.** While it is `True`, you get **every** message the family sends: "menu", and even an emergency meant for another chatbot. Ask once. If the reply is not an answer, stop waiting. A shared emergency is answered before this (section 6).
- A new message after the result starts a new request and cancels the previous check-in.
- **`withdrawn(numbers)`** cancels everything still due.
- **To show them on the case page,** give `checkins` from `case(ref)`, oldest first: `{"status", "due_at"}`, and where you have them `sent_at`, `answered_at`, `outcome`, `note` and `answers` (`{"question", "answer"}`). `status` is `scheduled`, `sent`, `answered`, `staff_call` (staff must phone), `unanswered` or `cancelled`.
- **Its `outcome`** is an id from `checkin_results`, a list of `Outcome` values like `outcomes`
  ("Improving", "Worse"). Omit `checkin_results` if a check-in has the same results as a case.
- **For the "Check in now" button**, write `checkin_now(ref)` to make the waiting check-in due now.
  Let `due` send it. Raise `Refused("...")` to explain a refusal. Without this method there is no
  button.
- **WhatsApp lets you write freely only for 24 hours after the family's last message.** Later than that needs an approved template (`outbox.template`, which is `None` when there isn't one).

#### Medicine reminders

A doctor adds a medicine on a case, and the family is asked at each dose time. The platform has the form, the sending, the answers and the records. **You supply every word.** Nothing is filled in for you, because the right advice differs between medicines: what a family should do about a missed antibiotic can be dangerous with insulin. **A doctor of your programme must agree every line and limit first.**

```python
REMINDERS = Reminders(
    started="{doctor} has prescribed {medicine} for {days} days, {start} to {end}.",
    how={
        "dose": "We will write at {times}.",
        "daily": "We will write once a day.",
        "both": "We will write at {times}, and once a day.",
    },
    remember_heading="Remember:",
    remember=("Phone the clinic if you miss a dose.",),
    dose="{time}: {medicine}. Have you taken it?",
    dose_buttons={"given": "Taken", "missed": "Not taken", "stop": "Stop reminders"},
    daily="Day {day} of {days}: did you take every dose of {medicine}?",
    daily_buttons={"all": "Every dose", "some": "Not every dose", "stopped": "I stopped it"},
    side="Do you have a rash, or trouble breathing?",
    side_buttons={"reacted": "Yes", "not_reacted": "No", "stop": "Stop reminders"},
    stop_question="Stop the reminders for {medicine}?",
    stop_buttons={"confirm": "Yes, stop", "keep": "No, carry on"},
    replies={
        "given": "Thank you.",
        "missed": "Please phone the clinic.",
        "all": "Thank you.",
        "some": "Please phone the clinic.",
        "stopped": "Please phone the clinic today.",
        "reacted": "Please go to the emergency department now.",
        "not_reacted": "Thank you.",
        "confirm": "The reminders have stopped.",
        "keep": "The reminders carry on.",
    },
    already="That is already recorded.",
    stopped_by_doctor="The doctor has stopped the reminders for {medicine}.",
    reaction_signs="Rash, or trouble breathing",  # what staff read
    reaction_told="told to go to the emergency department",
    food={"before": "before food", "after": "after food"},
    times={1: ("09:00",), 2: ("09:00", "21:00")},  # filled in for the doctor; the last is the most a day
    max_days=14,
)

DESCRIPTION = Description(..., reminders=REMINDERS)
```

- **Without `reminders`, cases have no form.**
- **Lines may use** `{name}`, `{medicine}`, `{days}`, `{start}`, `{end}`, `{times}` and `{doctor}`; `dose` also `{time}`, and `daily` also `{day}`. With `{name}` in any line, a case needs its patient's name before a medicine can be added.
- **The medicine goes out as the doctor wrote it,** in every language. The rest needs its agreed Urdu like any other line (section 7).
- **A tap on a reminder never reaches you,** nor does a typed answer that is one of its buttons. Everything else does.
- **An answer of "reacted"** stops the reminders and alerts staff as urgent. "I stopped it" ends them too.
- **One that falls due while a doctor is talking with the family is still sent**, so that a dose is not missed. Its buttons work as usual, but typed words are for the doctor.
- **One that falls due while staff have stopped your chatbot for the family is not sent, then or later.** During a pause for everyone they wait, and one more than `late_hours` late (2 unless you change it) is not sent. A tap that reports a reaction is still taken, answered and alerted.
- **After 24 hours of silence** WhatsApp lets a reminder through only with an approved template.
- **`medicine_started(ref, until)`**, optional: move your own check-in to after the course, so that the family isn't asked twice. Return `True` if you moved one.
- **`yes_or_no(text)`**, optional, reads a typed "yes" in the same way as the conversation. It returns
  `True`, `False` or `None`.

#### Its study

To compare the chatbot with doctors, a doctor enters on each case the triage they would have given and what they found, and a programme lead downloads the case data without names. **Declare a study only once it has its own ethics approval.** Until then, leave `study` out: there is no box on the case page and no file.

```python
DESCRIPTION = Description(
    ...,
    study=Study(
        columns=("age", "result", "days", "doctor_result"),
        hospital={"admitted": "Admitted", "sent_home": "Treated and sent home"},  # optional
    ),
)
```

- **The doctor chooses from your own `outcomes`.** `hospital` is what may have happened at the hospital, by the word kept in the file.
- **`study_rows()`** gives every case, oldest first: `{"ref", "phone" or "household", "values": {"age": 41, ...}}`. Add `subject_ref`, your id for the patient, where a family can have more than one. Without this method the file is empty.
- **Never put in it** a name, a phone or MR number, a date, or the family's own words. The platform stops the download if it sees a long number, a date, a long text or a column you did not declare. **It cannot recognise a name.**
- **The platform adds** `study_code`, `check_number`, `doctor_result`, `doctor_findings` and `hospital_outcome`, and leaves out families who left the study. The last three go where you name them in `columns`, or at the end.
- **`study_case(ref)`**, optional: `{"opening", "outcome"}`, the family's opening words to show the doctor, and the result.

### 6. Emergencies

**Two checks. The second is yours, if your chatbot reads typed words.**

1. **The platform reads every typed message for the shared emergency words, before anything else:** at the menu, during sign-up, and in every chatbot that is on for the family. It asks your `emergency` for a reply if the family is part-way through a check with you, or has only your chatbot. If you give none, or take over 3 seconds, the family gets the platform's general reply and your staff get the platform's alert.
2. **Your chatbot still looks for its own emergencies** on every message, before anything else: what only your chatbot would know, such as very low sugar. The platform does not look for those, not even at the menu.

**The shared words** are in `languages/<code>/emergencies.yaml`, in English and in Urdu in both scripts. Ordinary phrases that hold them ("not breathing fast") are set aside by `not_these` in `languages/danger.yaml`. They are the words the Paediatrics chatbot uses. A new one needs a yes from the project lead.

**Patterns** cover wordings no fixed phrase can ("he had a seizure", "saans ruk gayi"): `danger.phrase(text, path)` (`src/shalamar/danger.py`) reads a chatbot's own file of patterns, one file for every language because families mix them, and sets aside what is denied ("no fits"), long ago ("a fit last year") or only looks like one ("coughing fit"), by the platform's words in `languages/danger.yaml`. Paediatrics' patterns are in `bots/paediatrics/knowledge/danger_patterns.yaml`; they are read only inside that chatbot, not at the menu.

**A chatbot with only buttons still receives typed messages.** WhatsApp cannot prevent a family
from typing. The chatbot determines how to respond, for example by asking the question again.

Every emergency word needs two tests: a message that sets it off, and a close one that does not. Do not copy the shared words into your own list.

**To read your own words,** use `phrase_with(text, words, aside=...)` (`src/shalamar/typed.py`). It gives back the
family's own phrase, or `None`. Put common misspellings right first with `respelt(text, spellings)`, for reading
only: keep and quote what the family wrote. `aside` lists ordinary phrases that only look like one ("fell asleep" beside
"fell"); the rest of the message is still read. Paediatrics reads injuries with it, from the `injury` lists in its
rulebook.

- **If you ask an open question, families will use the word "emergency" about the department** ("we waited 5 hours in emergency"). Save their words before you finish the case, and test that sentence.
- Before a family's first code is accepted, it gets only the code message, even in an emergency.
- **A chatbot that is off for a family gives only its standard reply**, whatever they write. No emergency is looked for, the shared words included, and staff get no emergency alert:

  | Off because | What the family is told |
  |---|---|
  | staff stopped it for them | your `stopped_line`. It must say to call 1122 in an emergency, or your chatbot is not loaded |
  | staff paused it for everyone | the platform's "not available" line, which says so already |
  | its code was replaced and the new one not sent | "Please send your Shalamar code." |

  If another of their chatbots is on, the shared words are still answered for that one.
- `answer_first` covers the time between the code and the consent. Give back only an emergency's reply, never anything else.
- **While a doctor is talking with a family**, the platform keeps what they type for the doctor and your chatbot is not given it. An emergency is still answered: the platform asks your `emergency` about every typed message then, so look for your own words in it as well as the shared ones, and return `None` for anything else. A photo or voice note still goes to your chatbot, which asks the family to type.
- **A stopped or paused chatbot, and a doctor's chat, are the platform's work.** Your chatbot needs no code for them. During a pause before an update, families part-way through a check may finish it. If something a family writes would start their check again, say so with `starts_again(number, text)`, and they get the "not available" line instead.

### 7. Its lines and their Urdu

Each owner keeps one catalogue of every line it sends families: the platform in
`languages/lines.yaml`, each chatbot in `bots/<programme>/languages/lines.yaml`
(`src/shalamar/lines.py`). Each line has one id, and its English, its Urdu and what its voice note
says are kept together under that id. Code names a line by its id (`lines.line(folder, id)`, or a
`say` made with `lines.lookup`); a rulebook or settings file names it with the `!line` tag. A
chatbot names one of the platform's lines as `platform:<id>`, for example the hospital's address.

File: `bots/appointments/languages/lines.yaml`

```yaml
# Every line the appointments chatbot sends a family. Only the project lead adds a language to agreed.
menu.ask:
  en: "What would you like to do?"
  ur: "آپ کیا کرنا چاہتے ہیں؟"
  agreed: [ur]
menu.book:
  en: "Book a visit"
  ur: "وقت لینا"
  agreed: [ur]
  aloud: false  # a button
noted:
  en: "Thank you. We have noted: {quote}. The appointments desk will reply."
  ur: "شکریہ۔ ہم نے لکھ لیا ہے: {quote}۔ اپائنٹمنٹ ڈیسک جواب دے گا۔"
  voice: {en: "Thank you. We have noted your day. The appointments desk will reply.", ur: "شکریہ۔ ہم نے آپ کا دن لکھ لیا ہے۔ اپائنٹمنٹ ڈیسک جواب دے گا۔"}
```

| Key | Meaning |
|---|---|
| `en` | The line as it is sent in English |
| `ur` (and each other language's code) | The line in that language |
| `agreed` | The languages whose wording is agreed, such as `[ur]`. **Only the project lead adds a language**, one line at a time; a line not agreed in a language goes out in English. A line with no `agreed` is English only |
| `voice` | What the voice note says where it differs from the line: "your child" in place of a name, the time "written in this message" in place of a date |
| `aloud` | `false` for a line never read aloud on its own (a button, a piece of other lines); `[ur]` for one read aloud in Urdu only |
| `voice_first` | The id of a line its voice note says first (a question and the instruction sent before it make one voice note) |
| `one_language` | A line written in both languages at once, with no Urdu of its own; its `voice` gives each language's half |

The Urdu is still matched to a message by its words when the message is sent, so a line in code
must be sent exactly as its catalogue entry reads. Where a whole line has no agreed Urdu, each of
its sentences is tried on its own, so a message can come out partly in Urdu.

- **The name of a slot matters.** The platform matches the filled-in sentence to the line, and each name allows only certain contents (`_FILLS` in `src/shalamar/translation.py`). If they do not match, the line goes out in English even when agreed:

  | Slot names | May hold |
  |---|---|
  | `quote`, `word`, `by`, `doctor`, `code` | Anything, kept as it is. Use `quote` for a family's own words |
  | `medicine` | A medicine as the doctor wrote it: its name and dose are kept, how often and when are translated |
  | `name`, `child`, `new`, `current` | Up to 40 characters, no comma, full stop, `!` or `?` |
  | `day`, `days`, `age`, `time`, `n`, `hours`, `due` and others | Must hold a number: "3 days", not "Monday" |
  | Any other name | Anything without a full stop, `!` or `?` |
- All catalogues' Urdu is read as one table. If two have the same English line, the first in `CHATBOTS` wins.

Two checks keep a catalogue whole:

- `uv run tools/check_languages.py` lists every line without agreed Urdu, and every line read aloud whose recording is missing or says other words. It excludes only the gaps recorded in `languages/allowed-gaps.yaml`.
- `lines.problems(folder, sources)`, run by each owner's `test_line_catalogue.py`, fails on a line nothing names, a name with no line, and two entries with the same words.

**It worked if** the chatbot loads, both checks pass, and a family in Urdu gets English for every line whose `agreed` does not name `ur`.

### 8. Its voice notes

The platform reads a message aloud when it finds a current recording of its words. The chatbot
needs no additional code. Each line read aloud has one recording per language, named by its id:
`languages/<code>/audio/<id>.ogg`, mono OGG with Opus. `audio/index.yaml` lists each recording with
the words it says (`<id>: <words>`); the tool writes it, and a recording whose words no longer match
its line is not played.

```bash
uv run python tools/make_audio.py --every-message --list                   # what would be recorded
uv run python tools/make_audio.py --every-message --piper <voice>.onnx    # record it (needs Piper and ffmpeg)
```

**Recordings made by a person or another voice** go in with `--from`. Name each file after its line's id
(`signs.fever.question.ogg`, `.wav` or `.mp3`), and say exactly the words that `--list` prints:

```bash
uv run python tools/make_audio.py --every-message --language ur --list
uv run python tools/make_audio.py --every-message --language ur --from recordings/
```

They are listed in `audio/given.yaml`, and Piper does not record over them until their words change.

The tool records only the lines never recorded or reworded since, unless given `--again`. Before
speaking a line it applies `voice.spoken_form`: phone numbers are read digit by digit, dashes,
brackets and colons become pauses, °F is said in full, and words the voice mispronounces are
respelt (the respellings are each language's `spoken` list in `languages/languages.yaml`), and web links are left out. Until a line is recorded, it goes as words only, which is safe.

### 9. Install it and list it

Change these shared files in the same commit as the chatbot.

| File | Change |
|---|---|
| `pyproject.toml` | `chatbots = [...]`: add `"shalamar-appointments"` |
| | `[tool.uv.workspace] members`: add `"bots/appointments"` |
| | `[tool.uv.sources]`: add `shalamar-appointments = { workspace = true }` |
| | `[tool.ruff] src`: add `"bots/appointments/src"`, `"bots/appointments/tests"` |
| | `[tool.mypy] mypy_path` and `files`: add `"bots/appointments/src"` |
| `.env.example` | `CHATBOTS=shalamar_paediatrics.bot,shalamar_appointments.bot` |
| `Makefile` | `APP_CHATBOTS`: the same list. In `test-py`, add the first two commands of section 10. |
| `Dockerfile` | Section 11 |
| `.github/workflows/check.yml` | `CHATBOTS` in `python-checks`: the same list. A `matrix.bot` entry named `appointments` that runs the first two commands of section 10, each with `uv run --frozen`, joined with `&&` |
| `.github/workflows/weekly-update.yml` | The same `matrix.bot` entry, with `--locked` for `--frozen` |

Leave `[tool.coverage.run]` unchanged. The coverage floor is measured with the Paediatrics tests
only, so the measure would count the new chatbot's code as untested.

The order in `CHATBOTS` is the order of the menu. Then:

```bash
uv lock
uv sync --group chatbots
```

The command succeeds if it prints the chatbot under `loaded` and nothing under `left out`:

```bash
CHATBOTS=shalamar_paediatrics.bot,shalamar_appointments.bot uv run python -c "
import tempfile; from pathlib import Path
from shalamar import plug, settings; from shalamar.store import PlatformStore
d = Path(tempfile.mkdtemp()); s = PlatformStore(d / 'try.db')
good, bad = plug.load(plug.listed(settings.get().chatbots), d, platform=s)
print('loaded', [g.description.programme for g in good]); print('left out', bad)"
```

The service excludes a chatbot that does not fit and starts the others. Its staff and
administrators receive an alert with the reason.

The services use the package from its folder. A built wheel would contain only `src/` and would
exclude `languages/` and `media/`.

**On a server that is already running,** the server's own `.env` takes precedence over the image.
Add the module to `CHATBOTS` there as well, then restart both services. An empty `CHATBOTS=` loads
no chatbot.

### 10. Test it

The example uses two files. One defines the test family and the other contains the tests.

File: `bots/appointments/tests/conftest.py`

```python
"""A pretend family on the shared number, on a throwaway database."""

import os
import tempfile
from pathlib import Path

import pytest

# Before the app is imported: never the real database, and the chatbots to test.
os.environ["TRIAGE_DB"] = str(Path(tempfile.mkdtemp()) / "suite.db")
os.environ.setdefault("CHATBOTS", "shalamar_appointments.bot")

from shalamar import access, codes, emergencies, translation, whatsapp
from shalamar.store import PlatformStore

PHONE = "923000008801"


class Family:
    def __init__(self, folder: Path, monkeypatch: pytest.MonkeyPatch) -> None:
        self.store = PlatformStore(folder / "try.db")
        self.sent: list[dict] = []

        def send(to: str, body: dict, store: PlatformStore) -> bool:
            self.sent.append(
                translation.message(body, translation.language_of(store, to))
            )  # in Urdu, as the real one does
            return True

        monkeypatch.setattr(whatsapp, "send", send)
        # Made-up shared words: the real ones are not agreed yet.
        monkeypatch.setattr(emergencies, "words", lambda: (frozenset({"purple smoke"}), frozenset()))
        self.router = whatsapp.make_router(self.store, require_enrolment=True)  # those CHATBOTS lists
        self.bot = self.router.bots["appointments"]
        self.n = 0

    def register(self, *programmes: str) -> None:
        """What the registration desk does."""
        self.store.enrol(PHONE, "", "", access.otp_expiry(), by="desk", programmes=set(programmes))
        self.store.link_phone(PHONE, self.store.household_for("phone", PHONE), "Mother")

    def code(self, programme: str = "appointments") -> str:
        return codes.issue(self.store, programme, f"{programme}-1", PHONE, by="desk")

    def ready(self, *programmes: str, language: str = "en") -> None:
        """Signed up already."""
        self.register(*programmes)
        self.store.grant_access(PHONE)
        self.store.set_family_language(PHONE, language)
        for p in programmes:
            self.code(p)
            self.store.accept_code(p, f"{p}-1")
            self.store.set_consent(PHONE, p, "agreed")

    def _give(self, **message) -> list[str]:
        self.n += 1
        start = len(self.sent)
        whatsapp.handle_message(self.router, {"from": PHONE, "id": f"w{self.n}", **message})
        return [_words(b) for b in self.sent[start:] if b["type"] != "audio"]

    def say(self, text: str) -> list[str]:
        return self._give(type="text", text={"body": text})

    def photo(self) -> list[str]:
        return self._give(type="image", image={"id": "x"})

    def tap(self, answer: str, button: str | None = None) -> list[str]:
        """Tap the newest button for this answer, or an older one by its whole id."""
        found = button or next(b for b in reversed(self.buttons()) if b.split(".")[-1] == answer)
        reply = {"type": "button_reply", "button_reply": {"id": found, "title": answer}}
        return self._give(type="interactive", interactive=reply)

    def buttons(self) -> list[str]:
        return [
            b["reply"]["id"]
            for body in self.sent
            if body["type"] == "interactive"
            for b in body["interactive"]["action"].get("buttons", [])
        ]


def _words(body: dict) -> str:
    return body["text"]["body"] if body["type"] == "text" else body["interactive"]["body"]["text"]


@pytest.fixture
def family(tmp_path, monkeypatch):
    f = Family(tmp_path, monkeypatch)
    yield f
    f.store.close()
```

File: `bots/appointments/tests/test_appointments.py`

```python
"""The appointments chatbot, played through the platform.

CHATBOTS=shalamar_appointments.bot uv run pytest bots/appointments/tests/test_appointments.py
"""

from dataclasses import replace
from datetime import UTC, datetime, timedelta

import pytest
import yaml
from fastapi.testclient import TestClient

from conftest import PHONE, _words
from shalamar import access, accounts, numbers, plug, programmes, router, translation, web, whatsapp
from shalamar_appointments import bot
from shalamar_appointments.description import DESCRIPTION

ADMIN = {"id": "x", "username": "admin", "name": "Admin"}
PW = "a-long-test-password"


def _alerts(family, kind):
    return [(a["programme"], a["title"]) for a in family.store.alerts() if a["kind"] == kind]


def _staff(family, tmp_path):
    """The staff pages, signed in as a programme lead and administrator."""
    calls = [plug.Loaded("x", family.router.described[p], b) for p, b in family.router.bots.items()]
    app = web.create_app(family.store, chatbots=calls, frontend_dist=tmp_path)
    made = accounts.create(
        family.store,
        ADMIN,
        "boss",
        "Boss",
        ["programme_lead", "registration_officer", "system_admin"],
        PW,
        works_in=["appointments"],
    )
    assert made.get("ok"), made
    client = TestClient(app)
    assert client.post("/api/v2/auth/login", json={"username": "boss", "password": PW}).status_code == 200
    return client


def test_sign_up_then_a_question_then_an_answer(family):
    family.register("appointments")
    assert family.say("hello")[0].startswith(access.SEND_CODE)
    assert "Which language" in family.say(family.code())[0]
    assert family.say("English") == [DESCRIPTION.consent]
    assert family.say("I agree") == [DESCRIPTION.consent_thanks, bot.TOPIC]
    assert family.tap("book") == [bot.DAY]
    assert family.say("Monday morning") == [bot.NOTED.format(quote="Monday morning")]
    assert family.bot.finished(PHONE)


@pytest.mark.parametrize("said", ["call", "Ask for a call"])
def test_a_typed_answer_works_like_a_tap(family, said):
    family.ready("appointments")
    family.say("hi")
    assert family.say(said) == [bot.CALL]
    assert _alerts(family, "bot_alert") == [("appointments", "A family asked for a phone call")]


def test_what_it_does_not_understand_asks_again(family):
    family.ready("appointments")
    family.say("hi")
    assert family.say("blue") == [bot.TOPIC]
    assert family.photo()[-1] == bot.TOPIC


def test_thanks_and_an_old_button_start_nothing_new(family):
    family.ready("appointments")
    family.say("hi")
    old = family.buttons()[0]
    family.tap("call")
    assert family.say("thanks") == [bot.WELCOME]
    assert family.tap("book", button=old) == [bot.OLD_BUTTON]
    assert len(family.bot.cases()) == 1


def test_an_emergency_is_answered_and_alerted(family):
    family.ready("appointments")
    family.say("hi")
    assert family.say("This is an emergency!") == [bot.EMERGENCY]
    assert _alerts(family, "bot_alert") == [("appointments", "Emergency: phone the family")]
    assert family.say("I need an urgent visit") == [bot.TOPIC]  # close, but not one


def test_a_shared_emergency_gets_its_own_reply_and_one_alert(family):
    family.ready("appointments")
    assert family.say("purple smoke!") == [bot.EMERGENCY]
    assert len(_alerts(family, "appointments_emergency")) == 1


def test_an_emergency_before_the_consent(family):
    family.register("appointments")
    family.say(family.code())
    assert family.say("emergency")[0].startswith(bot.EMERGENCY)
    assert len(_alerts(family, "appointments_emergency")) == 1


def test_a_crash_tells_the_family_and_staff(family, monkeypatch):
    family.ready("appointments")
    family.say("hi")

    def broken(*args, **kwargs):
        raise RuntimeError("broken")

    monkeypatch.setattr(family.bot, "handle", broken)
    assert family.say("book") == [router.NOT_AVAILABLE]
    assert _alerts(family, "error") == [("appointments", router.COULD_NOT_ANSWER)]


def test_the_case_list_and_page(family, tmp_path):
    family.ready("appointments")
    family.say("hi")
    family.tap("call")
    staff = _staff(family, tmp_path)
    (row,) = staff.get("/api/v2/cases").json()
    assert (row["id"], row["outcome"]["label"], row["outcome"]["colour"]) == ("A-0001", "Phone the family", "yellow")
    assert row["attention"] == "The family asked for a phone call"
    page = staff.get("/api/v2/cases/A-0001").json()
    assert [m["direction"] for m in page["conversation"]] == ["in", "out", "in", "out"]
    assert staff.get("/api/v2/alerts").json()["alerts"][0]["case"] == "A-0001"


def test_staff_stop_and_resume(family, tmp_path):
    family.ready("appointments")
    family.say("hi")
    staff = _staff(family, tmp_path)
    assert staff.post("/api/v2/cases/A-0001/stop", json={"message": "will_call"}).status_code == 200
    assert family.say("book") == [DESCRIPTION.stopped_line]
    assert staff.post("/api/v2/cases/A-0001/resume", json={}).status_code == 200
    assert family.say("book") == [bot.DAY]


def test_removing_a_family_leaves_nothing(family, tmp_path):
    family.ready("appointments")
    family.say("hi")
    staff = _staff(family, tmp_path)
    assert staff.post("/api/v2/cases/A-0001/assignment/take", json={}).status_code == 200
    assert numbers.remove_family(family.store, ADMIN, PHONE)["ok"]
    assert family.bot.cases() == []
    assert family.store.assignment("A-0001") is None
    assert staff.get("/api/v2/cases/A-0001").status_code == 404


def test_a_corrected_number_keeps_its_cases(family):
    family.ready("appointments")
    family.say("hi")
    assert numbers.change_number(family.store, ADMIN, PHONE, "923000008802")["ok"]
    assert [c["phone"] for c in family.bot.cases()] == ["923000008802"]


@pytest.mark.parametrize("agreed", [False, True])
def test_urdu_goes_out_only_once_agreed(family, monkeypatch, tmp_path, agreed):
    words = yaml.safe_load((DESCRIPTION.languages / "lines.yaml").read_text(encoding="utf-8"))
    for line in words.values():
        line["agreed"] = ["ur"] if agreed else []
    copy = tmp_path / "lines.yaml"
    copy.write_text(yaml.safe_dump(words, allow_unicode=True), encoding="utf-8")
    monkeypatch.setattr(programmes, "declared", lambda: (replace(DESCRIPTION, languages=tmp_path),))
    translation._words.cache_clear()
    translation._table.cache_clear()
    try:
        family.ready("appointments", language="ur")
        assert (family.say("hi") == [bot.TOPIC]) is not agreed
        family.tap("book")
        (noted,) = family.say("Monday. Or Tuesday?")
        assert ("Thank you" in noted) is not agreed
        assert "Monday. Or Tuesday?" in noted  # the family's own words stay as they are
    finally:
        translation._words.cache_clear()
        translation._table.cache_clear()


def test_a_family_that_chooses_urdu_is_asked_the_consent(family):
    family.register("appointments")
    family.say(family.code())
    assert family.say("Urdu") == [DESCRIPTION.consent]


def test_the_language_can_be_changed(family):
    family.ready("appointments")
    family.say("hi")
    family.say("urdu")
    assert family.store.family_language(PHONE) == "ur"


def _next_day(family) -> list[str]:
    start = len(family.sent)
    family.router.run_round("appointments", datetime.now(UTC) + timedelta(hours=21))
    return [_words(b) for b in family.sent[start:] if b["type"] != "audio"]


def _noted(family) -> None:
    family.ready("appointments")
    family.say("hi")
    family.tap("book")
    family.say("Monday")


def test_the_check_in_is_asked_once_and_its_answer_alerts_staff(family):
    _noted(family)
    assert family.router.run_round("appointments") == []  # not yet
    assert _next_day(family) == [bot.CHECK_IN]
    assert _next_day(family) == []
    assert family.tap("not_heard") == [bot.CHASED]
    assert _alerts(family, "bot_alert") == [("appointments", "A family is still waiting for a reply")]
    ref = family.bot.case_of(PHONE)
    assert bot.CHECK_IN in [m["text"] for m in family.bot.case(ref)["conversation"]]  # staff see it


def test_a_check_in_is_never_a_trap(family):
    """A message that is not its answer ends the wait: the next one goes where it should."""
    _noted(family)
    assert _next_day(family) == [bot.CHECK_IN]
    assert bot.CHECK_IN not in family.say("what?")
    assert not family.bot.awaits_reply(PHONE)


def test_nor_by_a_button_or_a_photo(family):
    for wrong in (family.bot.stale_tap, lambda phone: family.bot.unreadable(phone, "sent a photo")):
        _noted(family)
        assert _next_day(family) == [bot.CHECK_IN]
        wrong(PHONE)
        assert not family.bot.awaits_reply(PHONE)


def test_a_check_in_too_late_is_not_sent(family):
    _noted(family)
    start = len(family.sent)
    family.router.run_round("appointments", datetime.now(UTC) + timedelta(days=3))
    assert family.sent[start:] == []
    assert not family.bot.awaits_reply(PHONE)


def test_a_check_in_that_did_not_go_is_not_waited_for(family, monkeypatch):
    _noted(family)
    monkeypatch.setattr(whatsapp, "send", lambda *_args, **_kw: False)
    _next_day(family)
    assert not family.bot.awaits_reply(PHONE)


def test_no_check_in_once_withdrawn(family, tmp_path):
    _noted(family)
    staff = _staff(family, tmp_path)
    assert staff.post("/api/v2/cases/A-0001/withdraw", json={}).status_code == 200
    assert family.store.consent(PHONE, "appointments") == "withdrawn"
    assert _next_day(family) == []
    assert not family.bot.awaits_reply(PHONE)


def test_a_check_in_waits_while_staff_have_the_family(family, tmp_path):
    _noted(family)
    staff = _staff(family, tmp_path)
    assert staff.post("/api/v2/cases/A-0001/stop", json={}).status_code == 200
    assert _next_day(family) == []
    assert staff.post("/api/v2/cases/A-0001/resume", json={}).status_code == 200
    assert _next_day(family) == [bot.CHECK_IN]


def test_a_new_request_replaces_the_check_in(family):
    _noted(family)
    family.say("hello again")
    assert _next_day(family) == []


def test_it_is_listed():
    assert "appointments" in programmes.known()
```

File: `bots/appointments/tests/test_beside_another.py`

```python
"""The appointments chatbot beside the Paediatrics one, with the menu.

CHATBOTS=shalamar_paediatrics.bot,shalamar_appointments.bot \
    uv run pytest bots/appointments/tests/test_beside_another.py
"""

from datetime import UTC, datetime, timedelta

import pytest

from conftest import PHONE, _words
from shalamar import access, programmes, router
from shalamar_appointments import bot
from shalamar_appointments.description import DESCRIPTION

pytestmark = pytest.mark.skipif("paediatrics" not in programmes.known(), reason="needs both chatbots in CHATBOTS")


def test_the_menu_offers_both_and_opens_this_one(family):
    family.ready("paediatrics", "appointments")
    menu = family.say("hello")
    assert menu[0].startswith(router.MENU)
    assert DESCRIPTION.menu_line in menu[0]
    assert family.tap("menu:appointments") == [bot.TOPIC]
    assert family.tap("call") == [bot.CALL]
    assert family.say("thanks") == [bot.WELCOME]
    assert family.say("hello")[0].startswith(router.MENU)


def test_it_needs_its_own_code(family):
    family.ready("paediatrics")
    family.store.set_programmes(PHONE, {"paediatrics", "appointments"})
    family.say("menu")
    assert family.tap("menu:appointments") == [access.SEND_CODE]
    assert family.say(family.code()) == [DESCRIPTION.consent]


def _noted(family) -> None:
    family.ready("paediatrics", "appointments")
    family.say("menu")
    family.tap("menu:appointments")
    family.tap("book")
    family.say("Monday")


def _next_day(family) -> list[str]:
    start = len(family.sent)
    family.router.run_round("appointments", datetime.now(UTC) + timedelta(hours=21))
    return [_words(b) for b in family.sent[start:] if b["type"] != "audio"]


def test_the_check_in_never_cuts_into_the_other_chatbot(family):
    _noted(family)
    family.say("menu")
    family.tap("menu:paediatrics")
    assert _next_day(family) == []


def test_the_check_in_takes_one_message_at_most(family):
    _noted(family)
    assert _next_day(family) == [bot.CHECK_IN]
    family.say("menu")  # taken as the reply to the check-in, and not an answer
    assert family.say("menu")[0].startswith(router.MENU)


def test_a_crash_here_leaves_the_other_working(family, monkeypatch):
    family.ready("paediatrics", "appointments")
    family.say("menu")
    family.tap("menu:appointments")

    def broken(*args, **kwargs):
        raise RuntimeError("broken")

    monkeypatch.setattr(family.bot, "handle", broken)
    assert family.say("book") == [router.NOT_AVAILABLE]
    family.say("menu")
    said = family.tap("menu:paediatrics")
    assert said
    assert router.NOT_AVAILABLE not in said
```

Run one file at a time.

```bash
CHATBOTS=shalamar_appointments.bot uv run pytest bots/appointments/tests/test_appointments.py
CHATBOTS=shalamar_paediatrics.bot,shalamar_appointments.bot uv run pytest bots/appointments/tests/test_beside_another.py
CHATBOTS= uv run pytest tests/features/test_dependencies.py          # then each other file in tests/
CHATBOTS= uv run pytest tests/features/test_bot_contract.py         # every chatbot in bots/ keeps the contract
CHATBOTS= uv run pytest tests/features/test_ci_bots.py              # and is listed in the GitHub checks
uv run ruff check . && uv run ruff format --check . && uv run mypy
CHATBOTS=shalamar_paediatrics.bot,shalamar_appointments.bot uv run tools/export_openapi.py --check
```

Each command must exit with 0. Check both the summary and the exit status using `echo $?`.

### 11. The Docker image

In `Dockerfile`, make the following changes.

1. Add `COPY bots/appointments/pyproject.toml ./bots/appointments/` beside the corresponding line
   for Paediatrics. This allows Docker to reuse the installed packages when only the chatbot code
   changes.
2. In `ENV`, add the module to `CHATBOTS`.

The image already copies all of `bots/`, and the services create the tables at start-up. The image
excludes `tests/` by name at the top level only, so it includes each chatbot's tests. No further
changes are required.

```bash
docker build -t shalamar-triage:try .
docker run --rm -d --name try-web -p 127.0.0.1:8099:8000 shalamar-triage:try
docker logs try-web
curl -f http://127.0.0.1:8099/health
docker rm -f try-web && docker rmi shalamar-triage:try
```

The image has started successfully when `/health` responds and the log does not say "a chatbot was left out".

### 12. Known problems

No known problems prevent a chatbot from working. [Known limits](#known-limits) describes the platform limits.

### 13. Before families use it

- [ ] The project lead has agreed every English and Urdu line, and the consent.
- [ ] The project lead has agreed your chatbot's own emergency words.
- [ ] Families can be registered and given codes for it.
- [ ] Every command in section 10 exits with 0.
- [ ] The image starts, and the log says no chatbot was left out.
- [ ] Its staff have the programme on their accounts.
- [ ] `CHATBOTS` is changed in the server's own `.env`.
- [ ] Decisions staff would not expect are in the user manual.

### 14. Stable, or about to change

The term "Stable" means that no change is planned.

| Part | State | Today |
|---|---|---|
| The three methods, and the optional ones in section 5 | Stable | `Bot`, `src/shalamar/router.py` |
| What the platform says about it | Stable | `Description`, `src/shalamar/plug.py` |
| Items: words, buttons, lists, pictures, map pins | Stable. Say each one's language (`lang`); it will be required later | `Item`, `src/shalamar/items.py` |
| Menu, consent, stopping, withdrawing | Stable | `Description`; `src/shalamar/signup.py` |
| Case list, case page, alerts | Stable | `src/shalamar/cases.py` |
| Check-ins | Stable | `due`, and `Outbox`, `src/shalamar/router.py`; `awaits_reply` |
| Medicine reminders | Stable | `Reminders`, `src/shalamar/plug.py`; `src/shalamar/medicine.py` |
| Its study: the doctor's findings, the case data | Stable | `Study`, `src/shalamar/plug.py`; `src/shalamar/study.py` |
| Tables, removing a family, correcting a number | Stable | `on_forget`, `src/shalamar/store/households.py`; `forget`, `router.py` |
| Packaging, `CHATBOTS`, checks | Stable | Section 9 |
| Urdu, spoken versions, recordings | Stable | `Description.languages`; `src/shalamar/languages.py` |
| Recording tools | Stable | `src/shalamar/family_lines.py`, `tools/make_audio.py`; a chatbot's own part, `src/shalamar/chatbot_tools.py` |
| **Emergency words** | Built. The shared words are the ones the Paediatrics chatbot uses | `src/shalamar/emergencies.py`; `emergency`, `src/shalamar/router.py` |
| Registering families and giving codes | Stable | `Registers`, `src/shalamar/plug.py`; `src/shalamar/registering.py` |

To keep the later change small:

- Keep all words families see in `description.py`, at the top of `bot.py`, and in `languages/`. None inside the conversation code.
- Keep the emergency check in one function, called first in `handle`.

## Adding a language

Languages are listed once, in `languages/languages.yaml` (`src/shalamar/languages.py`). English
(`en`) is the base: every line has it, and a line not agreed in a family's language goes in
English. Adding a language needs no code change.

1. **List it** in `languages/languages.yaml`:

   | Key | Meaning |
   |---|---|
   | `name`, `own_name` | Its name in English and in itself, as the language question shows them |
   | `fallback` | The language used for a line with no words in this one, before English |
   | `voice` | The Piper voice that records its voice notes (`tools/make_audio.py`), if there is one |
   | `right_to_left` | `true` for a language written right to left, such as Urdu |
   | `digits` | Its own digits, if it has them, so a family can answer a question with them |
   | `switch`, `voice_on`, `voice_off` | The typed words that choose it and turn voice notes on and off |
   | `units`, `joins` | How "3 days", "and" and the like are written, for lines with a number or a list |
   | `spoken` | How the voice reads digits and °F, and words the voice mispronounces, respelt |

2. **Its button.** Add its label under `language.labels` in `knowledge/platform.yaml`, and the line
   `language.options.<code>.label` to `languages/lines.yaml`.
3. **Its lines.** Add the language's wording under its code to every entry of every catalogue
   (`languages/lines.yaml` and each chatbot's), and the code to `agreed` once the project lead has
   agreed it. Add its shared emergency words in `languages/<code>/emergencies.yaml`.
4. **Its voice notes.** Record them with `uv run python tools/make_audio.py --every-message
   --piper <voice>.onnx`, or add recordings with `--from` (section 8 of
   [Adding a chatbot](#adding-a-chatbot)), then `bots/paediatrics/tools/make_clips.py` for the
   video clips (`-<code>.mp4`).
5. **Check it.** `uv run tools/check_languages.py` lists each line not agreed in the language and
   each missing recording.

**Punjabi** names Urdu as its `fallback`: a line with no Punjabi yet goes in Urdu, with the Urdu voice note.

Before a language is chosen, every listed language is shown, English first, so the language
question grows with the list.

**What stays per chatbot:** the typed words a chatbot reads for itself (Paediatrics' medical words
in Roman Urdu, its emergency words) are in its own files and need adding there. The recorded
conversations (`bots/paediatrics/tests/`) cover English and Urdu only. The check-in WhatsApp
template has one language.

## Known limits

This section records the platform limits and their reasons. Consult it before changing behaviour,
planning a feature or reporting a bug. The limits were checked against the code on 24 December 2026.

- What **staff** should know is in the [user manual](user-manual.md), section 9.
- What a **chatbot's developer** must supply is in [Adding a chatbot](#adding-a-chatbot).
- Remove a limit's entry in the same change that removes the limit. Add an entry for each new
  limit.

"On purpose" marks an explicit decision. Consult the project lead before changing that decision.

### Before families use it

| Limit | What it takes |
|---|---|
| **Deployment, HTTPS and the backups to the FTP server have never run on a real server** | A full rehearsal, a restore included |
| **Joined voice notes have not been played on a real phone** | A test through WhatsApp. If WhatsApp refuses them, `VOICE_JOIN=0` sends only the first recording |
| **There is no approved WhatsApp template**, so nothing reaches a family that last wrote over 24 hours ago: check-ins, medicine reminders, hospital notices, a doctor's message | Templates approved by Meta, separately for each language |
| **The platform has run with one real chatbot.** Everything for two or more is tested with made-up ones | Repeat the tests with the second one before it goes live |

### Language coverage

- **Punjabi does not have every line yet.** 63 lines have no Punjabi and go in Urdu, read aloud with the Urdu
  recording. `tools/check_languages.py` lists them.
- **The voice changes within a conversation.** Paediatrics' questions and buttons are in one recorded Pakistani voice; every
  other line is in the Piper voices.
- **Some family messages have no agreed Urdu or recording.** The platform sends English when
  Urdu is unavailable and sends text without a voice note when no recording is available. The
  language check lists the gaps; staff are not alerted.

### Emergencies

- **Words are matched, not meaning.** "She was unconscious last year" sets it off; a spelling that is not listed is missed. An ordinary sentence that holds emergency words still sets it off ("she was gasping at the joke") unless it is listed in `not_these` (`languages/danger.yaml`), which "not breathing fast" and "no breathing problems" are.
- **Voice notes, photos and videos are not understood**, so an emergency sent that way is missed. The family is asked to type.
- **A chatbot's own emergency words are looked for only inside that chatbot**, and while a doctor is
  talking with the family; not at the menu. The shared words are looked for everywhere, but a family who
  words an emergency another way at the menu gets no emergency reply.
- **The Paediatrics chatbot's injury words are not read at the menu, during a doctor's chat, or after a family refused its consent.** During a chat the doctor reads them.
- **After the first message, an ordinary phrase with an injury word can still give an Emergency** ("dettol bath") unless it is listed in `injury.not_these`. In the first message, none are set aside: "she fell asleep" gives an Emergency there.
- **A chatbot has 3 seconds to give its emergency reply.** After that the family gets the platform's general one (`EMERGENCY_WAIT`, `router.py`).
- **A family that uses two chatbots** may be phoned by both teams.
- **On purpose:** a number that is not registered, or whose code is not sent, gets no emergency reply and staff no alert. Nor does a family while the chatbot is stopped for them or paused: they are told only that it is not available, to call Shalamar, and in an emergency to go there or call 1122.
- **One answer still raises an alert while a chatbot is stopped or paused:** a tap on "reaction" under a medicine reminder sent before.

### Messages and voice

- **A message that WhatsApp reports as failed raises an alert, whether it says so at once or later** (medicine reminders included, which are then not counted as sent). There is no alert while WhatsApp is still trying: a phone that is off or has no internet gets the message when it is back, and staff see nothing until then.
- **Several failed messages to one family in the same hour raise one alert.**
- **A check-in, announcement or doctor's message that fails later still shows as sent** where it was sent from. Only the alert, the Audit Log and System status say that it did not arrive.
- **A family has one language at a time** across all chatbots.
- **The platform trusts the language a chatbot puts on a message (`lang`).** It cannot check it. A message without one is only logged today; it will be refused later.
- **Text that staff or a doctor type** is not translated and has no voice note. The medicine goes out as the doctor wrote it.
- **The Urdu voice cannot pronounce every English word.** `RECORDED_WORDS` in `tools/make_audio.py` puts an approved recording of "chatbot" in place of the voice's own. Listen to every new recording before it is used, and add an unclear word there.
- **A line without a recording is sent as text only.** No test fails in this case. Run
  `tools/make_audio.py --every-message --list` to list missing recordings.
- **A new or changed line goes in English** until its Urdu is agreed and recorded.
- **A chatbot's own typed words are per language.** Adding a language lists it once for the platform, but each chatbot's typed words (Paediatrics' medical and emergency words) need adding in its own files, and the recorded conversations cover English and Urdu only.
- **The study sheet that staff read out differs from the chatbot in places.** It promises the reasons for a result and reminders about vaccines, which families do not get here. The sheet is word for word from the consent form, so correcting it needs the ethics committee.
- **The service keeps the count of one voice note a day for an unknown number in memory.** A
  restart resets the count (`_unknown_heard`, `router.py`).
- **A message cut off by a stop before its answer was saved is not answered later.** The family is told that the chatbot was not available and staff are alerted. If the service was down for over 24 hours, only staff are. An answer that was saved is sent at the next start.
- **After a stop, one message of a reply can arrive twice,** if WhatsApp took it just before the stop. If WhatsApp refused a message of that reply before the stop, everything from that message on is sent again. A chatbot's own voice note may then go without its words.
- **A reply is not sent late** to a family whose chatbot was stopped, paused or withdrawn from in the meantime, or after 24 hours. Staff are asked to phone.
- **A numbered answer typed after a restart is not matched** to a choice that went as numbered text
  before the restart.

### Chatbots side by side

- **Chatbots share one process, one set of Python packages and one database connection per thread.**
  Errors and slow calls are contained. Memory exhaustion and a Python crash affect the shared
  process.
- **The router stops waiting for a slow call but does not stop the call.** The service discards its
  changes except alerts at level `bad`. The call retains its thread until it returns. If both
  threads remain blocked, that chatbot cannot answer until the service restarts. Other chatbots
  continue.
- **Scheduled rounds (`due`) have no time limit** because stopping a round part-way through could
  ask a family twice. After 5 minutes, the service alerts staff. Later check-ins for that chatbot
  wait.
- **Sign-up, including a chatbot's hooks, has 20 seconds** (`OWN_LIMIT`, `router.py`), and
  `emergency` has 3 seconds. Eight sign-ups can run at once.
- **One chatbot at a time can save.** A slow chatbot holds up the others and the staff portal after
  its first change, for up to its `time_limit`. The service logs a save that takes over a second.
- **A page or tab that crashes shows an error in its own box, but one that does not compile stops the whole staff portal from building.** GitHub's checks catch it before a merge.
- **The platform checks who may open a chatbot's own page.** What the page then shows is up to that chatbot.
- **A stop applies to the chatbots a family uses at that time.** A chatbot that the family adds
  later runs even after "Stop all".
- **Staff can stop only the chatbots they work in**, and are not told that the family has others.
- **After "Stop all", the service tells the family once** using the words of the chatbot whose case
  was open. Each chatbot uses its own words if the family writes to it.
- **On purpose:** a family with one chatbot stopped still receives notices sent to all families.
  The family can type "menu" to use the other chatbot.
- **A notice to one chatbot's families skips** those it is stopped for, those who declined or withdrew from its study, and those whose code for it has not been accepted. A notice to all families looks at none of these for a single chatbot.
- **The service sends notices as written in one language**, without a voice note.
- **The check that no chatbot is named in shared code** covers only the chatbots in `bots/`.

### Roles

- **An account has the same roles in every programme it works in.** No account can be a Programme
  Lead in one programme and a Doctor in another.
- **A consultant and a House Officer can do the same things**, because both start as Doctors. A hospital that wants a difference adds a role.
- **System Administrators can register families as well as delete them.** One permission opens the
  Patient Registry for both.
- **The Audit Log hides patients from System Administrators, but the Patient Registry does not.** They open it to delete a family's records, so names and phone numbers are visible there.
- **An account that can change roles can grant itself any permission**, including the permission
  that shows patient details. The Audit Log records each change to roles or accounts.
- **Patient details in the Audit Log are shown only for families whose programmes the reader all works in.** A Programme Lead of one chatbot sees a reference for entries about a family that also uses another, apart from their own chatbot's cases. A removed family shows as a reference to them too, unless they work in every programme.
- **A Programme Lead can read every entry in the Audit Log**, including staff sign-ins, but cannot
  export it.
- **An event the platform does not know counts as one about a patient**, so its details are hidden from anyone who may not see them.
- **Roles saved before the starting roles changed keep their earlier permissions.** "Restore
  default" on Roles and permissions applies the new ones. An account with a role that no longer
  exists must be given another role first.

### Registering

- **The phone number is stored once; a person's details are kept by each chatbot.** Correcting a name in one does not change the other. "Same person?" copies them once.
- **Registering for two chatbots is two saves.** If the second fails, the first stays, and the page says which.
- **A code works only from the number it was given to.** A second phone in the family needs its own.
- **Anyone who types a registered number** sees that it uses another Shalamar chatbot, but not which one or whose it is.
- **Staff who work in every programme see every family.**
- **Deleting a family deletes it from every chatbot**, so only someone who works in all of its chatbots can.
- **Correcting a phone number moves it for every chatbot**, even one the person correcting it does not work in.
- **The alert for a failed message to a number that no chatbot knows** goes to every account with
  the Register Families permission and shows the full number. All other alerts show only the last
  four digits.
- **Shalamar's own system can ask for codes only for children** (`/api/integration/v1`).
- **If a chatbot fails while a family is removed**, its own records stay until someone clears them. The Audit Log and `tools/forget_family.py` name it.
- **On purpose:** nothing is deleted because of its age. A family's records stay until staff remove them. Copies made before a removal go after 14 days.

### Cases

- **A case row in the wrong shape shows "Details withheld"** and alerts staff. The same applies to
  old cases when a chatbot no longer declares their result. Keep the result in `outcomes`.
- **Nothing checks that red is used only for emergencies**, though red means an emergency everywhere on the staff pages.
- **The outcome filter puts every chatbot's red results under one "Emergency".**
- **Five colours: red, orange, yellow, green, blue.** Orange and yellow look close, so the words are always beside them. To add one, see [Its results](#its-results).
- **The page that a source or question names is not checked.** The chatbot's author is responsible
  for it.
- **The conversation shows only the words of voice notes.** The recordings are not available in
  the conversation.
- **"Not delivered" depends on WhatsApp's report.** A message WhatsApp never reports on is shown as sent. A report more than 30 days after the message raises the alert but does not show which message it was.
- **A voice note that does not arrive is not marked** on the case; only the words it reads are.
- **A message with no case is not marked anywhere**, such as one sent during sign-up. Staff still receive the alert.
- **Path tab.** The chart depends on what the chatbot declares. The chart omits a missing question
  or result without a warning. The chart draws old cases on the current version and cannot show
  jumps between areas in either direction.

### Check-ins and medicine reminders

- **"Check in now" takes up to about 30 seconds**, until the chatbot's next round.
- **A check-in refused because staff have the family is not kept for later.** The chatbot must try
  again if `outbox.send` returned `False`.
- **A medicine reminder due while staff have the chatbot stopped for the family is skipped for good.**
  Staff should tell the family about that dose.
- **A medicine reminder more than `late_hours` late is not sent** (2 hours unless the chatbot changes it).
- **A skipped reminder raises no alert.** The service does not tell the family.
- **The platform has no advice of its own.** It cannot tell whether a chatbot's missed-dose line is safe. A doctor of that programme must agree every line.
- **Medicines are free text.** Names, doses and clashes between medicines are not checked.

### Study and case data

- **The platform cannot check that a study has its ethics approval.** Declaring `study` turns on the doctor's box and the file, so whoever reviews the code must.
- **The file is refused if a chatbot's own columns hold** a long number, a date, a long text or a column it did not declare. One bad value stops the whole file. **A name is not recognised.**
- **What doctors type in their findings is not checked.** They are asked not to write names or numbers.
- **Renaming a question can stop the file:** the Paediatrics chatbot's old answers then have no declared column. List the old name too.
- **A family that withdrew and later agrees again goes back into the file**, earlier checks included.
- **The file must be made within the chatbot's `time_limit`** (20 seconds unless it changes it).

### Running it

- **The staff portal's sign-in page is reachable from the internet** (decided on 24 December 2026).
  There is no second sign-in step. Anyone who knows a username can keep that account locked by
  entering wrong passwords.
- **The alert that backups stopped is shown on the staff pages only**, to administrators. Nothing is sent to their phones, and if the server is down only an outside monitor notices.
- **The backup server's certificate is trusted by its exact copy.** When Shalamar renews it, the copies stop until the new one is saved ([installation guide](installation-guide.md), section 7).
- **A chatbot's own database is checked for damage only.** What is in its backup is not read.
- **The platform uses one server and one SQLite file.** This is suitable for the pilot of 300
  families. More than one server would require another database.
- **`/health` fails under 200 MB of free disk.** The number is our own choice (`MIN_FREE_BYTES`, `health.py`).
- **Older code refuses a newer database.** Going back means restoring the backup from before the update, and losing what was entered since ([installation guide](installation-guide.md), section 8).
- **A family in the middle of a check when the questions change must start again.** It learns this only when it next writes. Any change to a question or rule counts, even a corrected word or a question it has not reached.
- **A change to the Paediatrics code, not its rulebook, is not detected.** When the change affects
  what is asked or how an answer is read, increase `CODE_VERSION` (`rules/engine.py`) manually.
- **Each chatbot manages its own unfinished checks** ([Its tables](#4-its-tables)). The platform
  does not know when a chatbot's questions have changed.
- **Before an update, "in the middle of a check" means answered within the last 6 hours.** A number that has just signed up also counts, so it can still start a check.
- **Those families are told just before the services stop** (`tools/update.py`, `tell_unfinished`), and staff phone any that could not be. A family that finishes its check and writes while the services are down is answered only when they start again. An unplanned stop sends nothing beforehand.
- **Someone with access to the server has to run the update** ([installation guide](installation-guide.md), section 8). It is not on the staff pages, and nothing reminds them to turn new checks back on except the red strip on every page.
- **A message staff send is marked sent just after it goes.** If the service stops at that moment,
  the family receives it twice.
- **All chatbots are updated and restart together.**
- **Databases from before 23 December 2026 do not open.** They held test data only.
