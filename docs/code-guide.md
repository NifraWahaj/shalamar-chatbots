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
| `src/shalamar/store/` | Database access, one file per area (families, assessments, conversations, staff, audit…) |
| `knowledge/imci_rules.yaml` | The rulebook: signs (questions), modules, classifications, results, check-ins, every text families see |
| `knowledge/urdu.yaml` | Agreed Urdu for every line families see; `agreed: false` lines are sent in English |
| `media/` | Pictures, clips and voice notes (`media/audio/<lang>-<voice>/`) |
| `config/access.yaml` | Roles, the permissions each grants, job titles |
| `migrations/versions/` | Database schema history (Alembic) |
| `frontend/src/` | Staff portal (`features/<page>/`), shared UI (`components/`) |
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
2. **Access** (`access.py`, `child_codes.py`): the number must be registered, the child's code
   accepted and consent given (`conversation._ask_consent`).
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
8. **After:** check-ins (`checkins.py`), medicine reminders (`medicine.py`), staff alerts.

## 4. Backend modules

| Module | Purpose |
|---|---|
| `engine.py`, `questions.py`, `decision_trace.py` | The IMNCI rules: evaluation, next question, explanation |
| `conversation.py` | The whole conversation, independent of channel |
| `answers.py`, `ages.py`, `speaker.py` | Reading what families type |
| `results.py`, `replies.py`, `urdu.py`, `voice.py`, `media.py` | What families receive |
| `whatsapp.py` | Meta Cloud API adapter (webhook, signature check, sending) |
| `web.py`, `api_v2.py`, `api_models.py` | Staff portal server and its typed API (`/api/v2`) |
| `auth.py`, `accounts.py`, `permissions.py`, `roles.py`, `access_admin.py` | Staff sign-in, accounts, permissions |
| `registration.py`, `child_codes.py`, `access.py` | Registering families, codes, who may use the chatbot |
| `admin.py`, `assign.py`, `movecase.py`, `study.py`, `study_export.py` | Case views, ownership, moving a check, doctor's triage, de-identified case data |
| `checkins.py`, `medicine.py`, `announcements.py` | Follow-up and messages to families |
| `fhir.py`, `fhir_api.py`, `integration_api.py`, `api_key.py` | FHIR export/API and the codes API for Shalamar's systems |
| `audit_log.py`, `store/audit.py` | Tamper-evident audit trail |
| `health.py`, `restore.py`, `logs.py`, `settings.py`, `migrate.py`, `clock.py` | Health, backups, logging, settings, migrations, time |

## 5. Data

- One SQLite file (`TRIAGE_DB`, `/data/triage.db` in Docker). Main tables: `household`,
  `household_phone`, `child`, `assessment`, `fact` (each answer), `finding` (each
  classification), `conversation`, `message`, `checkin`, `doctor_review`, `staff`, `audit`.
- Schema changes: `make migration m="what changes"`, fill in the file, run `make check`. The
  services back up the database and migrate it on start; older code refuses a newer database.

## 6. APIs

| Prefix | Used by | Notes |
|---|---|---|
| `/api/v2` | Staff portal | Session cookie; permission per endpoint; contract in `frontend/openapi.json` |
| `/fhir` | Shalamar's systems | FHIR R4, read-only, OAuth2 client credentials |
| `/api/integration/v1` | Shalamar's systems | Issue a child's code by MR number (API key) |
| `/` on the WhatsApp service | Meta | Webhook (signed) |

After changing an endpoint: `uv run python tools/export_openapi.py`, then
`cd frontend && npm run api:types`.

## 7. Frontend

- Staff portal: `frontend/src/features/<page>/` (cases, registry, audit, staff, access,
  announcements, availability, alerts, system, help, auth); each has `api.ts` (queries) and
  components. Built into `frontend/dist`, served by `web.py`.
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
| `tests/features/` | One file per feature (consent, codes, check-ins, staff pages, FHIR…) |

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
