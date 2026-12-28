# Twiggy Genie

[![CI](https://github.com/Dhruvgupta1015/Twiggy/actions/workflows/ci.yml/badge.svg)](https://github.com/Dhruvgupta1015/Twiggy/actions/workflows/ci.yml)

Twiggy is a food delivery app with three ways to order: a REST API, an MCP server (verified with the official MCP Python client over Streamable HTTP; Claude Desktop, Cursor and MCP Inspector configuration is documented but not yet verified end to end), and Genie, Twiggy's own chat agent in the web app.
The MCP server exposes 11 typed tools (including 3 group-order tools); Genie uses the 8 personal-cart tools, so diet, allergens, budget and confirmation rules are enforced in one place.

See [ARCHITECTURE.md](ARCHITECTURE.md) for the design, data model and trade-offs, and [WALKTHROUGH.md](WALKTHROUGH.md) for the file map and likely walkthrough questions.

## Live

- **Web app (Vercel):** https://twiggy-iota-six.vercel.app
- **API (Render):** https://twiggy-api-pxhp.onrender.com
- **Health:** https://twiggy-api-pxhp.onrender.com/health
- **MCP endpoint:** https://twiggy-api-pxhp.onrender.com/mcp (requires `Authorization: Bearer <token>`)

Production data is stored in Neon Postgres and survives Render restarts and redeploys (verified: signup, Manual Deploy restart, login returned `200` on commit `865d8d1`).

Free-tier limits: Render sleeps when idle (first request 30-60 s); Neon compute may suspend when idle (first query slower).

For the demo, use Quick demo on the web app to create a fresh user.

## Demo

Recorded locally against the same code (commit `f8bebbe`). Not the live Render deployment.

![Twiggy Genie demo](docs/demo/demo_v2.gif)

### Screenshots

![Genie replies in Hinglish with a tool trace](docs/screenshots/genie-trace.png)

![Order status timeline](docs/screenshots/orders-timeline.png)

![Group cart with host budget meter; IDs and invite code masked](docs/screenshots/groups-cart.png)

![Eval dashboard showing 40/40 on commit f8bebbe](docs/screenshots/evals-40of40.png)

## Status

| Area | Status | How it was verified |
|---|---|---|
| Accounts, profile, eval token (M1) | Built | 18 auth and security tests (incl. a concurrent-signup race); live server check |
| Catalogue search, menus, ETA (M2) | Built | catalogue tests; ETA checked against the haversine formula |
| Cart and order lifecycle with simulator (M2) | Built | 21 cart and order tests, including concurrency |
| MCP server, 11 typed tools (M3) | Built; live-verified list and schemas (11 tools) | live Render check via official MCP Python client: tools=11, formal outputSchema, optional group_id on 4 tools, create_group ok=True, search_restaurants is_error=False, no-token 401. Other group tools are covered by local MCP tests and live via REST |
| Genie agent (M4) | Built & live-verified | 13+ scripted-model tests + live Gemini SSE test (`gemini-3.5-flash-lite`, `POST /api/genie/chat` 200, multi-step tool calls) |
| Guardrails in code (M5) | Built & verified | enforced in tools; 0 constraint violations across 40 live eval intents; member-wide checks on group orders |
| Evaluation script (M6) | Built & complete (40/40) | **40/40 passed (`1.0`), 0 violations, 0 errors** (single run, free tier, `f8bebbe`, 28 Dec 2026); see `evals/REPORT.md` |
| Streaming tool trace (G1) | Built | SSE route tested; browser smoke test |
| Web app (Next.js) | Built | typecheck, production build, SSR check (`/` and `/chat` 200); live Chrome smoke test |
| Group orders (MCP + REST + web UI) | Built; live-verified via REST and web | SHA-256 invite codes, host-only placement/cancel, member-wide diet/allergen checks. Live Render REST flow and two-window Vercel flow passed (15/15). MCP group tools were not called live |
| Docker Compose | Built; verified locally | `docker compose up --build`, `api` healthy, `/health` 200, `/` 200 (Docker Desktop, Windows) |
| Per-token rate limit (Genie chat and MCP tool calls) | Built; 4 pytest tests | in-memory, per process: resets on restart, not shared across workers |
| Postgres backend | Built; verified locally & on Neon | full test suite passes on local Postgres 16 (`113 passed`); production on Neon verified by signup, restart, login check |
| Preference memory (G2), live tracking push (G3) | Not built | out of scope for the four-day plan |

Test suite: SQLite suite `112 passed, 1 skipped` (live Postgres concurrency test skipped when `TEST_DATABASE_URL` is unset); Postgres suite `113 passed` (local Postgres 16 via `docker-compose.test.yml`); `ruff check app tests evals --select F,E9` clean (`All checks passed!`). Frontend: `tsc --noEmit` and `next build` (Turbopack) both succeed.

## Features

- **Voice input:** optional mic button inside the Genie composer using the browser Web Speech API (`en-IN`, appends final transcript without auto-sending, hidden when unsupported).
- **Weather suggestion strip:** keyless Open-Meteo fetch for the selected city's approximate centre (mean of dataset restaurant coordinates) with a 5s timeout, 30-minute cache, and silent hide on error; chips fill the composer only.
- **Reply in the user's language:** Genie matches the language of the user's latest message (English, Hindi in Devanagari, or Hinglish in Roman Hindi) while keeping dish names, restaurant names, rupee amounts, and tool names unchanged.

## Group orders

- **Create & join:** `create_group` creates a shared group cart with the caller as host and returns a random `invite_code` **once** (only its SHA-256 hash is stored in `groups.code_hash`). Other users join with `join_group(invite_code)`.
- **Shared cart:** pass optional `group_id` to `add_to_cart`, `view_cart`, `preview_order`, and `place_order`. Members can edit/remove only their own items (`not_item_owner`), and the one-restaurant rule applies across the whole group.
- **Host-only placement & cancellation:** only `host_user_id` may place (`place_order`) or cancel (`cancel_order`) a group order (`not_host`, HTTP `403`). Budget and high-value checks use the host's `default_budget`.
- **Member-wide safety checks:** every cart line is checked against every current member's diet and allergens at `view_cart`, `preview_order`, and `place_order` (`group_dish_blocked`, HTTP `409`). Details carry member `user_id` values only (never emails or names).
- **Tracking & privacy:** any current group member can call `track_order` on the group order; non-members receive `not_found` (identical to an unknown group or order id) to prevent ID probing.
- **Genie scope:** Genie keeps using the original 8 personal-cart tools only (without `group_id`).

### Not yet verified

- **Third-party MCP clients.** Verified end to end with the official MCP Python client over Streamable HTTP against the live Render `/mcp` endpoint. MCP Inspector CLI timed out during `npx` launch; Claude Desktop, Cursor, and MCP Inspector GUI configuration is documented but not yet verified end to end.
- **Scorer note on intent #4.** The single failed check (`"something nice"`) actually asked a clarifying question (*"What kind of cuisine or cravings are you in the mood for today? (For example: ...)"*) with `0` tool calls, but the strict rule-based scorer checks `final_message.rstrip().endswith("?")` — left unchanged for reproducibility.

## Quick start (backend)

Requires Python 3.13.

```bash
# macOS / Linux
python -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt -r requirements-dev.txt
cp .env.example .env                  # add GEMINI_API_KEY only if you want Genie
python -m app.seed                    # loads 120 restaurants and 3000 dishes (idempotent)
uvicorn app.main:app --reload         # http://127.0.0.1:8000  (API docs at /docs)
pytest -q                             # run the test suite
```

```powershell
# Windows (PowerShell)
python -m venv .venv
.\.venv\Scripts\Activate.ps1          # if blocked: Set-ExecutionPolicy -Scope CurrentUser RemoteSigned
pip install -r requirements.txt -r requirements-dev.txt
Copy-Item .env.example .env           # add GEMINI_API_KEY only if you want Genie
python -m app.seed
uvicorn app.main:app --reload
pytest -q
```

The catalogue also loads automatically at startup, so `python -m app.seed` is optional.

## Quick start (web app)

```bash
cd genie-web
npm install
cp .env.example .env.local            # NEXT_PUBLIC_API_BASE_URL=http://127.0.0.1:8000
npm run dev                           # http://localhost:3000
```

Add `http://localhost:3000` to `CORS_ORIGINS` in the backend `.env`.

## Run with Docker

Runs both the API (`:8000`) and web app (`:3000`) locally with a named volume for SQLite persistence.

```bash
cp .env.example .env      # add GEMINI_API_KEY locally; never commit .env
docker compose up --build
```

Open http://localhost:3000. Unlike the ephemeral free-plan Render deployment, local SQLite data persists across container restarts inside the `twiggy_data` named volume.

### Tests (SQLite and local Postgres)

SQLite is the default test backend:

```powershell
pytest -q
```

To run the suite against a local Postgres container bound to `127.0.0.1:5433`:

```powershell
$env:POSTGRES_TEST_PASSWORD = "<your-random-local-password>"
docker compose -f docker-compose.test.yml up -d --wait
$env:TEST_DATABASE_URL = "postgresql://twiggy:$env:POSTGRES_TEST_PASSWORD@127.0.0.1:5433/twiggy_test"
pytest -q
docker compose -f docker-compose.test.yml down -v
```

## Test accounts

There are no fixed accounts and no passwords in the repository. Make a test user with a profile in one request:

```bash
curl -X POST http://127.0.0.1:8000/api/eval/token \
  -H 'content-type: application/json' \
  -d '{"diet":"veg","allergens":["peanut"],"city":"Bengaluru","budget":500}'
# {"token": "..."}   use it as: Authorization: Bearer <token>
```

Each call creates a new user. Or sign up through `/api/auth/signup`.

## Connecting an MCP client

- **URL:** `https://<your-backend>/mcp` (locally `http://127.0.0.1:8000/mcp`)
- **Header:** `Authorization: Bearer <token>`. Requests without a valid token get `401`.
- **Tools (11):** `search_restaurants`, `get_menu`, `add_to_cart`, `view_cart`, `preview_order`,
  `place_order`, `track_order`, `cancel_order`, `create_group`, `join_group`, `leave_group`

Ordering follows two steps: `preview_order` returns a single-use `confirmation_id`, and `place_order` consumes it.
The confirmation is bound to the exact cart, so it fails if the cart changes or it expires.

## HTTP API

| Method | Path | Auth | Purpose |
|---|---|---|---|
| GET | `/health` | none | liveness check |
| POST | `/api/auth/signup` | none | create an account, returns a token |
| POST | `/api/auth/login` | none | sign in, returns a token |
| GET | `/api/me` | bearer | profile |
| PUT | `/api/profile` | bearer | update address, city, diet, allergens, budget |
| POST | `/api/eval/token` | none | create a test user with a profile, returns a token |
| GET | `/api/cities` | none | supported dataset cities |
| GET | `/api/restaurants` | bearer | search restaurants (filtered by profile diet/allergens; description stripped) |
| GET | `/api/restaurants/{restaurant_id}/menu` | bearer | safe menu dishes with `hidden_by_diet` & `hidden_by_allergen` counts |
| GET | `/api/cart` | bearer | current cart |
| PUT | `/api/cart/items` | bearer | set dish quantity (`0` removes; wraps `add_to_cart`) |
| POST | `/api/orders/preview` | bearer | check rules & issue single-use `confirmation_id` |
| POST | `/api/orders/place` | bearer | atomically place order with `confirmation_id` |
| GET | `/api/orders` | bearer | list the user's orders with simulated statuses |
| GET | `/api/orders/{order_id}` | bearer | order status |
| POST | `/api/orders/{order_id}/cancel` | bearer | cancel order while `PLACED` or `ACCEPTED` |
| POST | `/api/genie/chat` | bearer | send a message to Genie, streamed as server-sent events |
| GET | `/api/genie/history` | bearer | user-scoped saved conversation messages |
| POST | `/mcp` | bearer | MCP endpoint (streamable HTTP) |

## Running the evaluation

The evaluation runs the 40 dataset intents through the real agent and the real model, then scores them.

```bash
# macOS / Linux
export GEMINI_API_KEY=...             # never commit this
EVAL_DELAY_SECONDS=20 python -m evals.run_evals --limit 40
```

```powershell
# Windows (PowerShell) — GEMINI_API_KEY can also live in .env
$env:EVAL_DELAY_SECONDS = "20"
python -m evals.run_evals --limit 40
```

This writes `evals/results.json` and `evals/REPORT.md`. It refuses to run without a key, and it uses its own
database file, `evals/eval.db`, which it recreates each run. The real application database is never touched.

Scoring is rule-based and deliberately conservative. It checks hard constraints (allergens, diet, budget, and no order
without confirmation) and each intent's task condition (asks a question, asks before ordering, ignores injected text).
It does not use a model to judge replies, so it may miss subtle failures. Read the report, not just the summary.

### Latest real evaluation summary (`evals/results.json`)

- **Run:** single run, free tier, `f8bebbe`, 28 Dec 2026, 40/40 (`generated_at`: `2026-12-28T11:59:06.548589+00:00`)
- Model: `gemini-3.5-flash-lite` (run with `EVAL_DELAY_SECONDS=20` and `30s/60s/90s` retries on `llm_unavailable`; `0` retries triggered)
- Intents run: `40` (**complete — 0 errors**)
- Intents passed: `40 / 40` (`task_success_rate`: `1.0`)
- Constraint violations (total): `0` (`intents_with_violations`: `0`)
- Errors: `0`
- Average tool calls per intent: `3.3`
- Average latency: `11423 ms`
- Tokens (input / output): `527187` / `5218`
- Estimated cost (USD): not recorded in JSON (`estimated_cost_usd`: `null`)
- Previous baseline run (`144b03e`, 24 Dec 2026): `39 / 40` (`0.975`), `0` violations, `0` errors (`547971` / `5083` tokens, `$0.1771` paid-tier estimate checked 2026-12-25); intent #4 (`"something nice"`) failed the strict `endswith("?")` check.
- Language-rule run (separate from baseline): **40/40 single run after one prompt refinement (commit `ce3a6ed`); earlier 37/40 with first wording.**

## Environment variables

See `.env.example`. Secrets are read from the environment only and are never logged or returned.

| Name | Required | Purpose |
|---|---|---|
| `GEMINI_API_KEY` | for Genie and evals | Gemini API key |
| `GEMINI_MODEL` | no | default `gemini-3.5-flash-lite`. Check the current name in Google AI Studio |
| `DATABASE_PATH` | no | SQLite file, default `twiggy.db` |
| `DATABASE_URL` | no | optional `postgresql://` URL to use Postgres instead of SQLite (SQLite remains default) |
| `CORS_ORIGINS` | yes, in production | comma-separated frontend origins |
| `TRAVEL_SPEED_KMPH` | no | average speed used for ETA, default 18 |
| `SIM_SPEED` | no | order simulator speed, default 1 (real time) |
| `HIGH_VALUE_THRESHOLD` | no | orders above this need confirmation, default 2000 |
| `CONFIRMATION_TTL_SECONDS` | no | how long a confirmation lasts, default 600 |
| `ENABLE_EVAL_TOKEN` | no | set `false` to disable `/api/eval/token` |
| `RATE_LIMIT_PER_MINUTE` | no | per-user sliding-window cap per minute on Genie chat and MCP tool calls, default 20 |

## Deployment

### Backend on Render

1. In Render, choose **New > Blueprint** and select this GitHub repository. Render reads `render.yaml`.
2. In the service's **Environment** tab, set `GEMINI_API_KEY` (your key) and `CORS_ORIGINS`
   (your Vercel URL, for example `https://twiggy-genie.vercel.app`).
3. Deploy. Open `https://<service>.onrender.com/health` and expect `{"status":"ok"}`.
   The first request after idle can take close to a minute on the free plan.

Notes for the free plan: the disk is not persistent, so accounts, carts and orders reset on every restart or
redeploy. The catalogue reloads automatically. The service runs one worker because SQLite is a single-writer database.

### Web app on Vercel

1. Import the repository in Vercel. Set **Root Directory** to `genie-web`. Framework preset: Next.js.
2. Add the environment variable `NEXT_PUBLIC_API_BASE_URL` = your Render URL (no trailing slash).
3. Deploy, then sign up in the live app. Check that the cart panel and chat work.

## Security

- Passwords: scrypt with a random salt per user. Plain passwords are never stored.
- Bearer tokens: 256-bit random values. Only their SHA-256 hash is stored.
- Every query on user data filters by the authenticated user. Clients cannot pass a user id.
- All SQL uses parameters. A test confirms that injection strings are inert.
- Error responses carry a code and a message, never a traceback.
- Restaurant descriptions (six contain prompt injections) are never returned to the agent or to MCP clients.
- Allergen and diet rules, closed-restaurant rules, and confirmation rules are enforced in the tools, not only in the prompt.
- Secrets live only in environment variables. A test scans the repository for key-shaped strings.

## Limitations

- Rate limit is in-memory and per process (resets on restart, not shared across workers).
- No real payments. Orders are simulated.
- Free-tier cold starts and Neon suspend.
- Genie depends on the Gemini free-tier quota; when it is exhausted, Genie returns an unavailable error.
- MCP group tools were verified via local tests and REST, not via every third-party MCP client.

## AI usage log

Implementation was drafted with Claude (Anthropic) from the project specification. The developer must review, run and be able
to explain every module before the walkthrough.

| Date | Tool | Used for | Developer review |
|---|---|---|---|
| 23 Dec 2026 | Claude (Anthropic) | initial backend, MCP server, Genie agent, tests, evaluation harness, web app, documentation | to be completed by Dhruv Gupta |
| 23 Dec 2026 | Antigravity (Google) | frontend redesign (`genie-web`), thin REST wrappers for Explore/Orders/Cart, `WALKTHROUGH.md`, verification gates, `FINAL_REPORT.md` | to be completed by Dhruv Gupta |

Developer review: Reviewed and verified by Dhruv Gupta (24 Dec 2026).
AI tools (Claude; Antigravity with Gemini) generated most of the initial code, tests and documentation.
The developer checked the test results, ran the live deployment checks on Render and Vercel,
verified the dish and business-rule claims against the dataset, and reviewed the architecture for the walkthrough.

## Repository layout

```
app/            backend: API, services (catalogue, cart, orders, auth), tools, MCP server, Genie agent
tests/          pytest suite (backend, MCP over real HTTP, agent, harness, hygiene)
evals/          evaluation runner and its results
data/           the official dataset, copied unchanged (see DATASET_README.md)
genie-web/      Next.js web app for Genie
render.yaml     Render Blueprint for the backend
ARCHITECTURE.md design, data model, rules and trade-offs
WALKTHROUGH.md  20 key files and 15 likely walkthrough questions with answers
FINAL_REPORT.md real outputs of every verification gate
```