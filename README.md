# Shalamar Triage

One WhatsApp number and one staff portal for Shalamar Hospital, shared by several chatbots. A family
registered at the hospital sends a one-time code, picks what they need help with, and that chatbot
takes over. Every message is also read aloud as a voice note, in English or Urdu, unless the family
turns that off. Staff see every chatbot's cases, alerts and patients in the same portal, each team only
its own.

Developed at LUMS with Shalamar Hospital.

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

| Part | What it does |
|---|---|
| **Platform** (`src/shalamar`, `frontend`) | Everything the chatbots share: codes, consent, the menu, sending and receiving, the staff portal, staff accounts and roles, the Audit Log. It names no chatbot |
| **Chatbots** (`bots/`) | One package each: its own questions, rules, words, pictures and tests. `CHATBOTS` in the settings lists the ones that run |
| **WhatsApp service** (`shalamar.whatsapp`, port 8001) | Receives families' messages from Meta and replies |
| **Staff portal** (`shalamar.web`, port 8000) | Cases, alerts, Patient Registry, staff accounts |
| **Maintenance** | The daily backup and the Audit Log seal |
| **Database** | SQLite, one file on the `/data` volume |

Python 3.13 (FastAPI) and React, run with Docker.

## The chatbots

| Chatbot | For | More |
|---|---|---|
| Paediatrics | Children aged 2 months to 5 years: how urgently a sick child needs to be seen (Pakistan IMNCI, 2019) | [bots/paediatrics](bots/paediatrics/README.md) |

### Adding a chatbot

A new one is added without changing the platform's code:

1. Make its package in `bots/<name>/`: its description, conversation, words in English and Urdu,
   recordings, tables and tests.
2. Add it to `CHATBOTS` in the settings. The menu, codes, consent, voice notes, case list, alerts and
   Patient Registry then work for it.
3. Run its tests, then `make check`.

[The developer guide](docs/developer-guide.md#adding-a-chatbot) has every step, with a small working example.

## Run it on a server

Everything runs in Docker on one Linux server, with Caddy in front for HTTPS:

```bash
cp .env.example .env          # then fill it in: WhatsApp, the two web addresses, secrets
docker compose -f compose.yaml -f compose.proxy.yaml up -d --build
docker compose exec web python tools/staff.py add <username> "Full Name" system_admin --programmes paediatrics
```

The [installation guide](docs/installation-guide.md) has every step.

## Run it on a computer, for development

Needs [uv](https://docs.astral.sh/uv/) and Node.js 20.19 or newer.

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

A chatbot's rules, messages, Urdu, pictures and recordings are clinical content: a Shalamar doctor
approves any change first. The platform's own words to families (`knowledge/`, `languages/`) need
approval too.

## Documents

| Document | For |
|---|---|
| [User manual](docs/user-manual.md) | Shalamar staff: registering families, working with cases, administration, privacy |
| [Installation guide](docs/installation-guide.md) | IT: the server, settings, WhatsApp, backups, updates |
| [Developer guide](docs/developer-guide.md) | Developers: how the code is organised, setting up, tests, adding a chatbot, known limits |
| [Paediatrics chatbot](bots/paediatrics/README.md) | What it decides, where its rules and words are |
| [Staff portal code](frontend/README.md) | Developers of the staff pages |
| [Database changes](migrations/README.md) | Developers changing a table |
| [Platform media](media/README.md), [Paediatrics media](bots/paediatrics/media/README.md) | Pictures, clips and recordings |
