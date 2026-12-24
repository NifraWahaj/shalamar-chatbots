# Staff portal (React)

The staff portal is a single-page application written in React 19 and TypeScript and built with Vite. The
staff server (`src/shalamar/web.py`) serves the built files from `frontend/dist`. Node is required to build
the portal, but not to run it.

The portal contains every staff page: **Sign in**, **Triage Cases**, **Patient Registry**, **Staff
Accounts**, **Roles and permissions**, **Hospital announcements**, **Chatbot availability**,
**Help** and the **Audit Log**, with the shared app bar (pages, alerts, system status, account
menu). It uses only the typed API, `/api/v2`.

## Stack

| Part        | What                                                                                                  |
| ----------- | ----------------------------------------------------------------------------------------------------- |
| UI          | React 19, TypeScript (strict), [shadcn/ui](https://ui.shadcn.com) components on Radix, Tailwind CSS 4 |
| Server data | TanStack Query (caching, polling, refetch after a change)                                             |
| Routing     | React Router 7; each page loads when first opened                                                     |
| API         | `openapi-fetch`, typed from `openapi.json`, the contract FastAPI writes                               |
| Flowchart   | React Flow (`@xyflow/react`), for a case's path through the IMNCI chart                               |
| Tests       | Vitest and Testing Library, with the network mocked by MSW; Playwright end to end                     |
| Quality     | ESLint (type-aware, React hooks, accessibility, TanStack Query rules), Prettier                       |

Versions are pinned exactly (`.npmrc`: `save-exact`).

## Commands

```bash
npm ci                      # install exactly what package-lock.json says
npm run dev                 # http://localhost:5173, the API, pictures and booklet passed through to :8000
npm run build               # production build -> dist/ (what the server sends)
npm run build:staging       # staging mode: a "Staging: test data only" banner, source maps
npm run check               # contract up to date, types, lint, formatting, unit and component tests
npm test                    # unit and component tests
npm run test:coverage
npm run e2e                 # build, then Playwright against a throwaway server (see below)
```

`npm run dev` requires the FastAPI server (`uv run python -m shalamar.web`). Set `BACKEND_URL` if the server
does not run on `http://127.0.0.1:8000`.

## The API contract

The pages use only the typed API, `/api/v2` (`src/shalamar/api_v2.py`, models in `src/shalamar/api_models.py`).
The contract is generated and must not be edited manually:

```
src/shalamar/api_models.py ──tools/export_openapi.py──> frontend/openapi.json ──npm run api:types──> src/api/schema.d.ts
```

After changing an endpoint or a model:

```bash
python3 tools/export_openapi.py     # from the project folder
npm run api:types                   # here
npm run typecheck                   # every page that used the old shape fails here, not in a browser
```

The Python suite (`tests/features/test_api_v2.py`) fails if `openapi.json` is out of date, and
`npm run check` fails if `schema.d.ts` is. The server does not publish the schema.

Conventions (in `src/shalamar/api_v2.py`): a refusal is `{"error": "..."}`, a sentence the page shows as
it is; 409 is a possible duplicate child that staff may confirm; phone numbers travel in request
bodies, never in URLs; what an account may do comes from the server (`/auth/me` →
`capabilities`), so the pages never re-implement the role and post rules.

## Layout

```
src/
  api/            core.ts (ApiError, call), client.ts (staff API), schema.d.ts (generated)
  app/            routes, providers, query client, which paths this app draws
  components/     ui/ (shadcn/ui, owned here), layout/ (app bar, menus, status, alerts), shared pieces
  features/
    auth/         sign in, who is signed in, page guards
    cases/        Triage Cases: the list, the home screen, a case, its path on the chart
    registry/     Patient Registry
    staff/        Staff Accounts
    access/       Roles and permissions
    announcements/ Hospital announcements
    availability/ Chatbot availability (pausing the chatbot for everyone)
    help/         Help
    audit/        Audit Log
    system/       system status
    alerts/       the bell, pop-ups, sound and desktop notifications
  lib/            formatting, roles, small helpers
  bots/<programme>/ one chatbot's own pages, its tests (`e2e/` for the browser ones) and its test data
  test/           fixtures and factories (typed from the contract), MSW server, render helper
e2e/              Playwright tests and the fixture accounts
```

Each feature keeps its data hooks in `api.ts` and its pure logic in `logic.ts` (tested on its own),
apart from the components.

## Adding a page

1. Add the endpoints it needs to `src/shalamar/api_v2.py`, with models, and tests in
   `tests/features/test_api_v2.py`; regenerate the contract (above).
2. Add the page under `src/features/<name>/`, with a `route.tsx` that checks the capability.
3. Add its path to `routes.tsx`, `SPA_PATHS` (`src/app/paths.ts`) and `PAGES` in `src/shalamar/web.py`
   (with the level the server checks before sending the app).
4. Component tests beside it; an end-to-end test in `e2e/` for its main path. A test that needs one chatbot goes in that
   chatbot's folder: the shared tests pass with any chatbots, or none.

## Build modes

At present there is one environment. The modes change only how the pages are built. A separate staging
environment, with its own server, database, settings and WhatsApp test number, does not exist yet. The
staging mode is prepared for it.

| Mode        | Command                 | Banner                  | Source maps |
| ----------- | ----------------------- | ----------------------- | ----------- |
| Development | `npm run dev`           | Development             | yes         |
| Staging     | `npm run build:staging` | Staging: test data only | yes         |
| Production  | `npm run build`         | none                    | no          |

The settings are in `.env.development`, `.env.staging` and `.env.production` (they contain
no secrets, because the browser receives all of these values). The Docker image builds production (`npm run build`).

## End-to-end tests

`npm run e2e` builds the pages and starts `tools/e2e_server.py`: the real FastAPI server (the
staff pages on port 8766, on a throwaway database), one fixture account per kind of user
(`e2e/accounts.ts`), and the chatbots listed in `CHATBOTS`, each with the test families it brings
(`bots/<programme>/tools/e2e.py`). The tests do not use the real database, WhatsApp or the running services. They
require a Python installation with the server's dependencies. If this is not `python3`, specify it:

```bash
PYTHON=../.venv/bin/python npm run e2e
npx playwright install chromium     # once, on a new machine
```

To use the pages manually on the same temporary server, run `python3 tools/e2e_server.py` (port 8765) and sign in as `admin`, `lead`, `doctor`, `viewer` or `frontdesk` with the password in `e2e/accounts.ts`.

## Security

- The session is the server's `HttpOnly`, `SameSite=Strict` cookie; the pages cannot read it.
- Every request with a body is JSON, which a form on another site cannot send.
- The pages are sent with a content security policy (only this server's scripts, no framing).
- After signing in, only a page on this site is followed (`safeNext`), never another site.
- The server checks each page's level before sending the app, and every endpoint checks again.
