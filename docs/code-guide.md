# Code guide

For developers maintaining the paediatric triage chatbot.

## 1. Overview

- **Backend:** Python 3.13, FastAPI, SQLite (one file), Alembic migrations. Package manager: `uv`.
- **Frontend:** React + TypeScript (Vite): the staff portal.
- **Two services** from one codebase: WhatsApp (`shalamar.whatsapp`, port 8001) and the staff
  portal (`shalamar.web`, 8000), plus a maintenance job.
- **Clinical logic is data:** the IMNCI booklet as rules in `knowledge/imci_rules.yaml`; the code
  walks those rules and never hard-codes clinical decisions.

## 2. Folders

| Path | Contents |
|---|---|
| `src/shalamar/` | Backend (one module per area, described below) |
| `src/shalamar/store/` | The platform's database access, one file per area (households, sign-up, messages, staff, audit…) |
| `src/shalamar/paediatric_store/` | The paediatric chatbot's database access (children, assessments, conversation state, check-ins, medicine), on the platform's connection |
| `knowledge/imci_rules.yaml` | The rulebook: signs (questions), modules, classifications, results, check-ins, every text families see |
| `knowledge/urdu.yaml` | Agreed Urdu for every line families see; `agreed: false` lines are sent in English |
| `media/` | Pictures, clips and voice notes (`media/audio/<lang>-<voice>/`) |
| `config/access.yaml` | Roles, the permissions each grants, job titles |
| `migrations/versions/` | The platform's database schema history (Alembic); the paediatric chatbot's is its own (`src/shalamar/paediatric_store/migrations/`) |
| `frontend/src/` | Staff portal (`features/<page>/`), each chatbot's own panes and pages (`bots/<programme>/`), shared UI (`components/`) |
| `frontend/openapi.json` | The API contract the frontend types are generated from |
| `tests/` | Clinical, safety, snapshot and feature tests (`tests/features/`) |
| `tools/` | Command-line tools: staff accounts, API keys, removing a family, WhatsApp checks, test chat |
| `deploy/caddy/`, `compose*.yaml`, `Dockerfile` | Running on a server |

## 3. How a message becomes a result

```
WhatsApp (Meta webhook) ─▶ whatsapp.py ─┬─▶ conversation.py ─▶ engine.py ─▶ results.py ─▶ reply
                                        │        │                 ▲
                                        │        └─ answers.py     └─ knowledge/imci_rules.yaml
                                        └─▶ store/ (every step saved)
```

1. **Channel in** (`whatsapp.py`): verifies the caller, turns the message into
   text or a button id.
2. **Sign-up** (`signup.py`, `codes.py`): the platform's, for every chatbot. The number must be
   registered and a code accepted; until then it gets only the sign-up reply, whatever it sends.
   Then the language, and each chatbot's own consent the first time it is used
   (`plug.Description`). The router (`router.py`) sends the rest to the chatbot, every chatbot the
   same way through its hooks (`router.Bot`); the paediatric chatbot is one of them
   (`paediatric_bot.py`). One that fails or is slow gets the family the platform's "not
   available" line (`knowledge/platform.yaml`) and its staff an alert.
3. **Conversation** (`conversation.py`): the state machine: language, voice notes, which child,
   age, the opening words, then question by question. Emergency words and injuries are checked on
   every message first.
4. **Reading the answer** (`answers.py`, `ages.py`): yes / no / not sure / a number, in English,
   Roman Urdu or Urdu.
5. **Next question** (`questions.py`): only what the rules still need; a danger sign ends it.
6. **Decision** (`engine.py`): evaluates every classification's `when` against the facts; the
   most urgent wins. `decision_trace.py` records why, for the staff "Path" view.
7. **Result** (`results.py`, `replies.py`): the family's message, in the agreed order, in their
   language (`urdu.py`), with voice (`voice.py`) and pictures (`media.py`).
8. **Channel out** (`items.py`): every chatbot answers with plug items (text, voice note, clip,
   picture, buttons or list, map pin); the router sends them, keeping WhatsApp's limits without
   cutting words (a choice that fits no buttons or list goes as numbered text). The paediatric
   chatbot makes its replies into items itself (`paediatric_items.py`, with `reply_items.py`).
9. **After:** each chatbot's scheduled round (`Bot.due`, run by the router every 30 seconds): for
   the paediatric chatbot, check-ins (`checkins.py`), medicine reminders (`medicine.py`) and the
   quiet-family alert.

## 4. Backend modules

| Module | Purpose |
|---|---|
| `engine.py`, `questions.py`, `decision_trace.py` | The IMNCI rules: evaluation, next question, explanation |
| `conversation.py` | The whole conversation, independent of channel |
| `answers.py`, `ages.py`, `speaker.py` | Reading what families type |
| `results.py`, `replies.py`, `urdu.py`, `voice.py`, `media.py` | What families receive |
| `whatsapp.py` | Meta Cloud API adapter (webhook, signature check, sending, uploads) |
| `router.py`, `plug.py`, `signup.py` | The shared number: which chatbot a message goes to, the menu, each chatbot's hooks and scheduled round; loading chatbots and their descriptions; sign-up |
| `paediatric_bot.py`, `paediatric_description.py` | The paediatric chatbot as the platform sees it (its hooks on the shared number and on the staff pages), and what the platform says about it |
| `paediatric_api.py`, `paediatric_models.py`, `paediatric_audit.py` | The paediatric chatbot's own staff routes and their shapes (its case tools, its children in the Patient Registry, the IMNCI booklet, Shalamar's codes API), and its entries in the Audit Log |
| `staff_actions.py`, `typed.py` | Staff actions on any programme's case (stop, message, resume, doctor chat, pause for everyone, alerts); reading what families type |
| `cases.py` | Every programme's cases on the staff pages: case numbers, each chatbot's cases, case pages and alerts through its hooks |
| `items.py`, `reply_items.py`, `paediatric_items.py` | Plug items and how they are sent; `Reply` objects as items; the paediatric chatbot's layout and result wording |
| `web.py`, `api_v2.py`, `api_models.py` | Staff portal server and its typed API (`/api/v2`); each chatbot adds its own routes (`staff_api`) |
| `numbers.py` | A registered number: its language, switching it off, a corrected digit, removing the family |
| `auth.py`, `accounts.py`, `permissions.py`, `roles.py`, `access_admin.py` | Staff sign-in, accounts, permissions |
| `registration.py`, `child_codes.py`, `access.py` | Registering families, the children's codes, who may use the chatbot |
| `signup.py`, `codes.py`, `chatlog.py`, `knowledge/platform.yaml` | Sign-up for every chatbot: codes, language, consent, and its words |
| `admin.py`, `assign.py`, `movecase.py`, `study.py`, `study_export.py` | Case views, ownership, moving a check, doctor's triage, de-identified case data |
| `checkins.py`, `medicine.py`, `announcements.py` | Follow-up and messages to families |
| `integration_api.py`, `api_key.py` | The codes API for Shalamar's systems |
| `audit_log.py`, `store/audit.py` | Tamper-evident audit trail |
| `health.py`, `restore.py`, `logs.py`, `settings.py`, `migrate.py`, `clock.py` | Health, backups, logging, settings, migrations, time |

## 5. Data

- One SQLite file (`TRIAGE_DB`, `/data/triage.db` in Docker), two owners. The platform's tables
  (`store.PlatformStore`): `household`, `household_phone`, `enrolment`, `consent`, `access_code`,
  `route`, `message`, `alert`, `staff`, `audit` and the rest of sign-up and staff. The paediatric
  chatbot's (`paediatric_store.PaediatricStore`): `child`, `assessment`, `fact` (each answer),
  `finding` (each classification), `conversation`, `checkin`, `doctor_review`, `medicine_*`. Both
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

- Staff portal: `frontend/src/features/<page>/` (cases, audit, staff, access, announcements,
  availability, alerts, system, help, auth); each has `api.ts` (queries) and components. Built
  into `frontend/dist`, served by `web.py`.
- Each chatbot's own panes and pages: `frontend/src/bots/<programme>/` (the paediatric chatbot's
  case page and Patient Registry), listed by programme in `bots/cases.ts` (its case page) and
  `bots/routes.ts` (its pages). Nothing in `features/` imports a chatbot's folder; a programme
  with no case page of its own shows its cases in the shared view.
- `npm run build`, `npm test`, `npx tsc -b`, `npx eslint .`.

## 8. Tests

```bash
make check                         # everything: lint, types, API contract, all tests
uv run pytest tests/test_safety.py -q
```

| Test | Guards |
|---|---|
| `tests/test_safety.py` | Every danger sign → Emergency; no condition name or medicine reaches a family |
| `tests/test_clinical_cases.py` | Cases written from the booklet give the expected result |
| `tests/test_rules.py`, `tests/data/vignettes.yaml` | Every rule at its cut-offs |
| `tests/test_snapshot.py` | Results for ~1,700 generated children; any change shows for review |
| `tests/test_family_messages.py` | Every message families can receive |
| `tests/features/` | One file per feature (consent, codes, check-ins, staff pages…) |

## 9. Making changes

- **What families see and hear** (the rules, every message and question, the Urdu, pictures,
  clips and voice notes) is clinical content. Do not change it here: any change goes through the
  research team and is approved by a Shalamar doctor first. The tests guard it: a changed result
  shows in the snapshot test (`tests/test_snapshot.py`), and a changed message in
  `tests/test_family_messages.py`.
- **Permission:** add it in `permissions.py`, grant it in `config/access.yaml`.
- **Try it locally:** `cp .env.example .env` (leave WhatsApp blank), `make install`,
  `make build`, `uv run python -m shalamar.web`, then `uv run tools/fake_whatsapp.py` to chat as
  a parent in the terminal.
