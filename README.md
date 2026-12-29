# Shalamar Triage

> Developed at LUMS with Shalamar Hospital.

Shalamar Triage lets families registered at Shalamar Hospital use the hospital's chatbots on WhatsApp, in
English or Urdu. All chatbots share one WhatsApp number, and staff follow every case in one portal.

## How it works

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

1. Staff register a family in the portal and give them a one-time code.
2. The family sends the code on WhatsApp, chooses a language and agrees to take part.
3. The chatbot asks its questions and gives a result. An emergency result alerts staff in the portal.

## Repository

| Folder | Contents |
|---|---|
| [`src/shalamar`](src/shalamar) | The platform that all chatbots share |
| [`bots`](bots) | The chatbots, one folder each: [Paediatrics](bots/paediatrics/README.md) |
| [`frontend`](frontend/README.md) | The staff portal |
| [`migrations`](migrations/README.md) | Changes to the platform's database tables |
| [`docs`](docs) | The guides |
| [`deploy`](deploy) | Server scripts and the web server settings |

Built with Python 3.13, FastAPI, SQLite and React. It runs in Docker.

## Run it on your computer

This requires [uv](https://docs.astral.sh/uv/) and Node.js 20.19 or newer.

```bash
make install                  # Python and frontend packages, the commit checks
make build                    # build the staff portal
cp .env.example .env          # leave WhatsApp blank: test mode
uv run tools/staff.py add <username> "Your Name" system_admin --programmes paediatrics
uv run python -m shalamar.web            # staff portal: http://localhost:8000
uv run python -m shalamar.whatsapp       # WhatsApp side: port 8001
```

Before a change is merged, `make check` runs the code checks and the tests.

## What changed

Version 2.0.0 is not released yet. In short:

- Punjabi was added as a third language, in draft.
- Families are greeted before the language question, and are asked once whether they want voice notes.
- The questions, their retries and the answer buttons have recorded voice notes in English, Urdu and Punjabi.
- New voice recordings were created: 183 for English, 83 for Punjabi, 5 for Urdu, and 1 welcome message in all three
  languages.
- More ways of wording an emergency are recognised, and an injury is an Emergency at every step.
- The Maaboli dataset - Bimal was added.

The full lists are in the change logs: [the platform](CHANGELOG.md) and [Paediatrics](bots/paediatrics/CHANGELOG.md).

## Documentation

| Guide | For |
|---|---|
| [User manual](docs/user-manual.md) | Hospital staff who use the portal |
| [Installation guide](docs/installation-guide.md) | The person who installs, updates and backs up the server |
| [Developer guide](docs/developer-guide.md) | Developers who change the code or add a chatbot |
