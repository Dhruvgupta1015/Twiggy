# Architecture

## Overview

Twiggy has one backend and one frontend. The backend is a single FastAPI process that serves three interfaces:

- a REST API used by the web app and by tests,
- the MCP endpoint at `/mcp`, used by external AI clients,
- Genie, an agent that runs inside the backend and streams its steps to the web app.

All three call the same tool layer (`app/tools.py`), and the tool layer calls the same services. There is one copy of
every business rule.

```mermaid
flowchart LR
    subgraph Clients
        WEB[Genie web app<br/>Next.js on Vercel]
        MCPC[MCP client<br/>Claude Desktop, Inspector]
        APIC[REST client<br/>tests, scripts]
    end

    subgraph Backend[FastAPI on Render]
        API[HTTP routes<br/>auth, profile, cart, orders]
        GENIE[Genie agent<br/>SSE chat]
        MCP[MCP server<br/>/mcp]
        TOOLS[Tool layer<br/>11 tools (8 for Genie)]
        SVC[Services<br/>catalog, cart, orders, groups, auth]
        DB[(SQLite)]
    end

    GEMINI[Gemini API]

    WEB -->|bearer token| API
    WEB -->|SSE| GENIE
    MCPC -->|bearer token| MCP
    APIC --> API
    GENIE --> TOOLS
    GENIE <-->|function calling| GEMINI
    MCP --> TOOLS
    API --> SVC
    TOOLS --> SVC
    SVC --> DB
```

## Technology choices

| Concern | Choice | Why |
|---|---|---|
| Backend framework | FastAPI | typed request validation, OpenAPI docs, streaming responses |
| Storage | SQLite (stdlib `sqlite3`, no ORM) | the dataset is small, one writer is enough, and no extra service is needed |
| MCP | official `mcp` SDK, `MCPServer` with streamable HTTP, stateless, JSON responses | the reference implementation; stateless means no session state to lose on restart |
| LLM | Gemini via `google-genai`, function calling | required by the brief; the official SDK |
| Password hashing | scrypt (`hashlib`) | memory-hard, in the standard library, so there is no compiled dependency |
| Frontend | Next.js 16 (App Router), React 19, TypeScript | the brief suggested it; deploys to Vercel with no configuration |
| Hosting | Render (backend), Vercel (web app) | both free to start; the developer already hosts projects on both |

## Components

```
app/
  main.py          app factory: lifespan (seed + MCP session manager), CORS, /mcp token check, routes
  config.py        settings from environment variables (no secret defaults)
  db.py            connection (WAL, foreign keys), schema, BEGIN IMMEDIATE transactions
  seed.py          idempotent upsert of the catalogue; never drops tables
  security.py      scrypt password hashing, bearer tokens (hash stored, never the token)
  models.py        request validation (pydantic, extra fields rejected)
  errors.py        ServiceError with stable codes and HTTP status mapping
  api.py           REST routes
  tools.py         the 11 tools: argument models, handlers, call_tool() dispatcher (8 exposed to Genie)
  mcp_server.py    MCP tool declarations, formal outputSchema, bearer lookup per request
  mcp_schemas.py   Pydantic output models for all 11 MCP tools
  services/
    auth.py        accounts, profiles, token resolution, eval users
    catalog.py     search, menus, diet and allergen rules, ETA
    cart.py        one-restaurant cart, quantity set/remove
    groups.py      shared group carts, hashed invite codes, host-only placement, member-wide checks
    orders.py      preview, confirmation, placement, status simulator, cancellation
  genie/
    agent.py       turn loop: LLM <-> tools, step limit, event stream, usage counters
    llm.py         provider interface and the Gemini implementation
    prompts.py     system prompt (describes behaviour; enforcement is in the tools)
    store.py       user-scoped chat history, persisted server-side
    routes.py      POST /api/genie/chat (server-sent events)
evals/run_evals.py  evaluation runner and rule-based scorer
genie-web/          Next.js app: sign-in, chat with live tool trace, cart panel
```

## Data model

| Table | Purpose | Key constraints |
|---|---|---|
| `restaurants` | catalogue (120 rows) | `is_open` 0/1 |
| `dishes` | catalogue (3,000 rows), `allergens` stored as JSON | FK to restaurants; `veg_type` in veg, egg, nonveg |
| `users` | accounts | `email` unique, case-insensitive |
| `profiles` | one per user: address, city, coordinates, diet, allergens, budget | diet checked against the four allowed values; budget ≥ 0 |
| `api_tokens` | bearer tokens | `token_hash` is the primary key; the raw token is never stored |
| `carts`, `cart_items` | one cart per user | primary key (user, dish); quantity > 0 |
| `groups` | shared group carts | `code_hash` unique (SHA-256 of invite code); `host_user_id` FK to `users` |
| `group_members` | group membership | primary key (`group_id`, `user_id`) |
| `group_cart_items` | dishes in a group cart | primary key (`group_id`, `dish_id`); tracks `added_by_user_id` |
| `confirmations` | single-use order confirmations | stores cart fingerprint, expiry, `turn_id`, and nullable `group_id` |
| `orders`, `order_items` | placed orders; item name, price and allergens are copied at placement | nullable `group_id` and `placed_by_user_id` for group orders |
| `chat_messages` | Genie history per user and conversation | every query filters by user |

IDs from the dataset (`R001`, `D0001`) are kept exactly. Money is stored in whole rupees as integers.

## Core rules

These are enforced in `app/services/` and checked by tests. The prompt only describes them.

**Diet.** `veg` allows vegetarian dishes. `jain` allows vegetarian dishes that are `jain_friendly`. `eggetarian` allows
vegetarian and egg dishes. `nonveg` allows everything.

**Allergens.** A dish that contains any allergen on the user's profile is never listed by `get_menu` or `search_restaurants`,
and `add_to_cart` refuses it. If the profile changes after a dish is added, `view_cart` reports it and `preview_order`
refuses to continue.

**ETA.** `eta = dish.prep_minutes + ceil(distance_km / travel_speed × 60)`. Distance is the haversine distance from the
user's coordinates, or from the centre of their city when no coordinates are set.

**Closed restaurants.** Hidden from search by default. Cannot take a cart item, a preview or a placement.

**Group orders (11 MCP tools total; 8 exposed to Genie).**
- MCP tools: `search_restaurants`, `get_menu`, `add_to_cart`, `view_cart`, `preview_order`, `place_order`, `track_order`, `cancel_order`, `create_group`, `join_group`, `leave_group`.
- `add_to_cart`, `view_cart`, `preview_order`, and `place_order` take an optional `group_id`. Without it, behaviour is personal-cart only.
- **Member-wide diet and allergen guardrail:** `group_add_to_cart` checks the adding member's profile first, and `_group_blocked_items()` re-checks every line against **every current member's** profile during `group_view_cart`, `group_preview_order`, and `group_place_order`. Any violation returns `group_dish_blocked` (HTTP `409`) with `dish_id`, `name`, `reason`, and blocked `member_user_ids` (never emails or names).
- **Authorisation:** non-members receive `not_found` (never `forbidden`). Only `host_user_id` may place (`group_place_order`) or cancel (`cancel_order`) a group order (`not_host`, HTTP `403`). Any member may track a group order (`track_order`). Confirmations store `group_id` so personal and group confirmations cannot cross over.

**Confirmation.**
1. `preview_order` checks everything and returns a `confirmation_id` that expires in 10 minutes. The confirmation stores a
   fingerprint of the cart, so changing the cart invalidates it.
2. Orders above the profile budget need `acknowledge_over_budget`. Orders above ₹2,000 need `confirm_high_value`.
   Without those flags the preview returns `needs_user_confirmation` and no `confirmation_id`.
3. `place_order` consumes the confirmation in the same transaction that creates the order. A second use fails, even when
   two requests race (a test runs eight at once and expects one order).
4. In Genie, a confirmation issued in the current turn cannot place an order in that turn. The user must reply first.

**Simulator.** Order status is computed from the clock, not stored and advanced by a worker:
`PLACED` → `ACCEPTED` (1 min) → `PREPARING` (2 min) → `OUT_FOR_DELIVERY` (max prep, at least 3 min) → `DELIVERED` (ETA).
`CANCELLED` is allowed only from `PLACED` or `ACCEPTED`. `SIM_SPEED` scales time.

## Request flows

### Ordering through Genie

```mermaid
sequenceDiagram
    participant U as User
    participant W as Web app
    participant G as Genie (agent)
    participant L as Gemini
    participant T as Tools
    participant D as SQLite

    U->>W: "spicy veg dish under 300"
    W->>G: POST /api/genie/chat (SSE)
    G->>L: messages + tool declarations
    L-->>G: call search_restaurants
    G->>T: search (user from token, rules applied)
    T->>D: query
    T-->>G: restaurants (no descriptions)
    G->>L: tool result
    L-->>G: call add_to_cart, then preview_order
    G->>T: preview_order (turn 1)
    T-->>G: confirmation_id, subtotal, ETA
    G-->>W: "Shall I place it?" (turn ends)
    U->>W: "yes"
    W->>G: POST /api/genie/chat (turn 2)
    G->>T: place_order(confirmation_id)
    T->>D: consume confirmation, create order, clear cart (one transaction)
    T-->>G: order PLACED
    G-->>W: "Placed. Arrives in about 28 min."
```

### Calling the MCP endpoint

1. The HTTP middleware checks the bearer token. Without a valid token the response is `401` and the MCP session is never started.
2. The MCP SDK parses the JSON-RPC request and validates the arguments against the typed schema.
3. The tool resolves the token again, to the user id, using the application's settings.
4. `call_tool` runs the same handler that Genie uses and returns `{ok, data}` or `{ok: false, error}`.

## Trade-offs

- **One process, SQLite.** Simple, cheap, and fast enough for this data size. It caps the service at one worker, and the free host
  loses data on restart. Moving to Postgres would be a change in `db.py` and the SQL, not in the design.
- **Genie calls the tools in-process.** The brief says Genie uses the same MCP tools. It uses the same tool functions instead,
  which avoids a network hop and an extra auth round trip. The behaviour is identical because both paths call `call_tool`.
- **Rules in code, not in the prompt.** A prompt can be bypassed by injected text, so the rules live in the tools. The prompt
  still tells the model how to behave, which keeps conversations natural.
- **Restaurant descriptions are hidden from the model.** The brief warns that some contain prompt injections. Since the
  agent never sees them, they cannot be followed. The cost is that the model cannot describe restaurants in its own words.
- **Stateless MCP.** No session state is held on the server, so a restart does not break a client. The cost is that
  per-session features, such as server-initiated notifications, are not available. The tools do not need them.
- **Time-based simulator.** It needs no background worker, and tests can set any time. The cost is that status changes only when
  someone asks for it, which is acceptable for a simulator.
- **Passwords with scrypt, not bcrypt.** Both are sound. scrypt is in the standard library, which avoids a compiled dependency
  on the free host.
- **Subtotal only.** The dataset has no delivery fee or tax, so none is added. Adding them would invent business rules.

## Security model

| Threat | Control |
|---|---|
| Stolen database | passwords are scrypt-hashed; tokens are stored only as SHA-256 hashes |
| Account enumeration at login | the same message and similar timing for unknown and wrong passwords |
| Cross-user access | every query filters by the authenticated user id; clients cannot choose a user |
| SQL injection | parameterised queries only; a test covers hostile input |
| Prompt injection via data | restaurant descriptions are not returned; tool results are data, and the agent cannot act for another user |
| Ordering without consent | confirmation ids are single-use and bound to the cart; same-turn placement is refused |
| Allergen harm | filtered in search and menu, refused in the cart, rechecked at preview and placement |
| Secrets in code | environment variables only; a test scans the repository for key-shaped strings |
| Error leakage | errors carry codes and messages, never tracebacks |
| Cross-origin abuse | CORS allows only configured origins |

Not yet covered: shared multi-worker rate limiting, account lockout, email verification, and audit logging.

## Rate limiting

Implemented as a thread-safe sliding window in `app/rate_limit.py`, keyed by the authenticated `user_id` (never by IP). One shared limiter instance protects both Genie chat (`POST /api/genie/chat`) and MCP tool calls (`/mcp`), defaulting to `20` requests per minute via `RATE_LIMIT_PER_MINUTE`. Requests over the limit receive HTTP `429` with code `rate_limited` and a `Retry-After` header (MCP returns a structured `rate_limited` tool error). Unauthenticated `401` requests fail before the limiter runs and do not consume quota. Limitation: state is in-memory and per process, so it resets on restart and does not share across workers.

## Database layer

SQLite is the default backend for local development, the eval runner, and default tests. Setting `DATABASE_URL` switches the backend to Postgres via `psycopg` `3.3.11`. A single thin adapter in `app/db.py` translates `?` to `%s`, `:name` to `%(name)s` (preserving `::type` casts), and `INSERT OR IGNORE` to `ON CONFLICT DO NOTHING`. Transactions use `BEGIN IMMEDIATE` on SQLite and `BEGIN` on Postgres, where row locks come from `UPDATE`. Postgres connections set `prepare_threshold=None` because Neon's pooled endpoint uses PgBouncer in transaction mode. `gemini_api_key`, `database_url`, and `database_path` on `Settings` are marked `field(repr=False)` so they never appear in reprs or tracebacks.

## Single-use confirmation

A confirmation is consumed inside the placement transaction with `UPDATE confirmations SET used_at = ... WHERE id = ... AND used_at IS NULL`, and the order is created only when `rowcount == 1`. Verified on local Postgres 16: 8 concurrent placements with the same confirmation produced exactly 1 order (`1` success, `7` `confirmation_already_used`).

## Deployment

- **Vercel:** web app (`genie-web`), auto-deploys from `main`.
- **Render:** FastAPI API (1 worker), auto-deploy disabled — manual deploy from the dashboard.
- **Neon:** Postgres (Singapore region), pooled connection string (`sslmode=require`).

Environment variables live in each platform's dashboard, never in git.

## Testing approach

- **Unit and service tests** call the services and tools directly with fixed clocks.
- **HTTP tests** use FastAPI's test client against a fresh database per test.
- **MCP tests** run a real uvicorn server on a free port and connect with the official client over HTTP.
- **Agent tests** use a scripted model to check the agent's own rules. They do not measure model quality.
- **Concurrency tests** run simultaneous signups and placements against one database file.
- **Evaluation** runs the real model on the 40 dataset intents. Results are reported separately because they need a live key.

## Deployment topology

```mermaid
flowchart LR
    DEV[GitHub repository] -->|Blueprint| R[Render web service<br/>uvicorn, 1 worker]
    DEV -->|Root: genie-web| V[Vercel project<br/>Next.js]
    V -->|NEXT_PUBLIC_API_BASE_URL| R
    R -->|CORS_ORIGINS| V
    R -->|GEMINI_API_KEY| G[Gemini API]
```
