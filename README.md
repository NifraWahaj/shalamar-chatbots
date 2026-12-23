# Shalamar Paediatric Triage Chatbot

A WhatsApp chatbot that tells families of sick children **how urgently their child needs to be
seen**, following the **Pakistan IMNCI Chart Booklet (2019)**, for children aged 2 months to
5 years. Staff see every conversation in a staff portal, with the reasons behind each result.

It asks the booklet's questions one at a time, in English or Urdu (with voice notes, pictures
and short clips), and ends with one of three results:

| Result | What the family is told |
|---|---|
| **Emergency** (red) | Go to Shalamar emergency now, or call 1122 |
| **Clinic visit today** (yellow) | The child should be seen at Shalamar OPD today |
| **Home care** (green) | Care at home, and when to come back |

**It triages; it does not diagnose.** Families are never told a condition name, a medicine or a
dose, except a medicine a Shalamar doctor prescribed, repeated exactly as the doctor wrote it.

Developed at LUMS with Shalamar Hospital.

## What is in it

| Part | What it does |
|---|---|
| WhatsApp service (`shalamar.whatsapp`, port 8001) | Receives families' messages from Meta and replies |
| Staff portal (`shalamar.web`, port 8000) | Cases, alerts, patient registry, medicine reminders, staff accounts |
| Maintenance | Daily backup and the audit log seal, once a day |
| Database | SQLite, one file on the `/data` volume |
| Platform | `src/shalamar`: sign-up, the menu, the staff pages and the shared case actions; it names no chatbot |
| Paediatric chatbot | `bots/paediatrics`, listed in `CHATBOTS`: its code, rules (`knowledge/imci_rules.yaml`, the booklet as rules), agreed Urdu, media and tests |

Python 3.13 (FastAPI) and React, run with Docker.

## Run it on a server

Everything runs in Docker on one Linux server, with Caddy in front for HTTPS:

```bash
cp .env.example .env          # then fill it in: WhatsApp, the two web addresses, secrets
docker compose -f compose.yaml -f compose.proxy.yaml up -d --build
docker compose exec web python tools/staff.py add <username> "Full Name" system_admin --programmes paediatrics
```

Documents:

- [docs/installation-guide.md](docs/installation-guide.md): the server, settings, WhatsApp, running, backups, updates, connecting Shalamar's systems (codes API)
- [docs/user-manual.md](docs/user-manual.md): for staff: what the chatbot decides, registering families, working with cases, administration, data and privacy
- [docs/code-guide.md](docs/code-guide.md): for developers: how the code is organised, how a message becomes a result, data, APIs, tests, making changes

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
make check                    # lint, types, the API contract, the platform's tests and the chatbot's
```

The clinical rules are checked against the booklet's own cases
(`bots/paediatrics/tests/test_clinical_cases.py`),
a snapshot of every result for about 1,800 generated children, and safety checks that no danger
sign is ever missed.

## Clinical content

The rules (`bots/paediatrics/knowledge/imci_rules.yaml`), every message families receive, the Urdu
(`knowledge/urdu.yaml` and `bots/paediatrics/knowledge/urdu.yaml`), and the pictures, clips and
voice notes (`media/` and `bots/paediatrics/media/`) are clinical content.
Do not change them in this copy: any change goes through the research team and is approved by a
Shalamar doctor first. The tests show any change: the snapshot test for a result, and
`bots/paediatrics/tests/test_family_messages.py` for a message.
