# Shalamar Triage

Shalamar Triage allows several chatbots to share one WhatsApp number and one staff portal at Shalamar
Hospital. A family registered at the hospital sends a one-time code and selects a chatbot, which then
answers the family. Every message with a recording is also read aloud as a voice note, in English or
Urdu, unless the family turns voice notes off. Staff use one portal for the cases, alerts and patients of
all chatbots, and each team sees only its own.

Developed at LUMS with Shalamar Hospital.

## Architecture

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

| Part | Purpose |
|---|---|
| **Platform** (`src/shalamar`, `frontend`) | The functions that all chatbots share: codes, consent, the menu, sending and receiving, the staff portal, staff accounts and roles, the Audit Log. Its code names no chatbot |
| **Chatbots** (`bots/`) | One package for each chatbot, with its own questions, rules, wording, pictures and tests. The setting `CHATBOTS` lists the chatbots that run |
| **WhatsApp service** (`shalamar.whatsapp`, port 8001) | Receives families' messages from Meta and replies |
| **Staff portal** (`shalamar.web`, port 8000) | Cases, alerts, Patient Registry, staff accounts |
| **Maintenance** | The daily backup and the Audit Log seal |
| **Database** | SQLite, one file on the `/data` volume |

Python 3.13 (FastAPI) and React, run with Docker.

## The chatbots

| Chatbot | Purpose | Details |
|---|---|---|
| Paediatrics | Children aged 2 months to 5 years: how urgently a sick child needs to be seen (Pakistan IMNCI, 2019) | [bots/paediatrics](bots/paediatrics/README.md) |

### Adding a chatbot

A new chatbot requires no change to the platform's code:

1. Create its package in `bots/<name>/`, with its description, conversation, wording in English and Urdu,
   recordings, tables and tests.
2. Add it to `CHATBOTS` in the settings. The menu, codes, consent, voice notes, case list, alerts and
   Patient Registry then include it.
3. Run its tests, and then `make check`.

[The developer guide](docs/developer-guide.md#adding-a-chatbot) describes every step, with a small working example.

## Installation on a server

The system runs in Docker on one Linux server. Caddy provides HTTPS.

```bash
cp .env.example .env          # then enter the WhatsApp settings, the web address and the secrets
docker compose -f compose.yaml -f compose.proxy.yaml up -d --build
docker compose exec web python tools/staff.py add <username> "Full Name" system_admin --programmes paediatrics
```

The [installation guide](docs/installation-guide.md) describes every step.

## Local development

Local development requires [uv](https://docs.astral.sh/uv/) and Node.js 20.19 or newer.

```bash
make install                  # Python and frontend packages, the commit checks
make build                    # build the staff portal
cp .env.example .env          # leave WhatsApp blank: test mode
uv run tools/staff.py add <username> "Your Name" system_admin --programmes paediatrics
uv run python -m shalamar.web            # staff portal: http://localhost:8000
uv run python -m shalamar.whatsapp       # WhatsApp side: port 8001
uv run tools/fake_whatsapp.py            # talk to it as a parent, in the terminal
```

## Checks

```bash
make check                    # lint, types, the API contract, the platform's tests and each chatbot's
```

The rules, messages, Urdu text, pictures and recordings of a chatbot are clinical content. A Shalamar
doctor must approve every change before it is merged. The platform's own messages to families
(`knowledge/`, `languages/`) also require approval.

## Documents

| Document | Audience and content |
|---|---|
| [User manual](docs/user-manual.md) | Shalamar staff: registering families, working with cases, administration, privacy |
| [Installation guide](docs/installation-guide.md) | IT: the server, settings, WhatsApp, backups, updates |
| [Developer guide](docs/developer-guide.md) | Developers: how the code is organised, setting up, tests, adding a chatbot, known limits |
| [Paediatrics chatbot](bots/paediatrics/README.md) | The decisions of the chatbot, and the location of its rules and wording |
| [Staff portal code](frontend/README.md) | Developers of the staff portal |
| [Database changes](migrations/README.md) | Developers who change a table |
| [Platform media](media/README.md), [Paediatrics media](bots/paediatrics/media/README.md) | Pictures, clips and recordings |
