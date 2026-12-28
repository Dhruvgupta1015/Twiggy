# Twiggy Genie — Walkthrough Guide

This document prepares you for the Round 2 AI walkthrough. It maps the 20 most important files in one line each and answers the 15 questions the walkthrough is most likely to ask.

## 20 Most Important Files

| # | File | Role |
|---|---|---|
| 1 | `app/main.py` | FastAPI app factory: lifespan (idempotent catalog seed + MCP session manager), CORS, `/mcp` bearer middleware, `/health`, and route wiring. |
| 2 | `app/config.py` | Reads typed runtime settings from environment variables (`GEMINI_API_KEY`, `DATABASE_PATH`, `TRAVEL_SPEED_KMPH`, `SIM_SPEED`, `HIGH_VALUE_THRESHOLD`). |
| 3 | `app/db.py` | SQLite connection helper (`foreign_keys=ON`, WAL, `isolation_level=None`), schema creation, and `BEGIN IMMEDIATE` transaction context manager. |
| 4 | `app/seed.py` | Idempotent `UPSERT` loader for `data/restaurants.json` (120) and `data/dishes.json` (3,000); never drops tables so user data survives re-seeding. |
| 5 | `app/security.py` | Password hashing with `hashlib.scrypt` + random salt, constant-time compare, 32-byte urlsafe bearer tokens, SHA-256 token hashing. |
| 6 | `app/errors.py` | `ServiceError(code, message, **details)` domain exception mapped to HTTP status codes (`401`, `404`, `409`, `503`). |
| 7 | `app/models.py` | Strict Pydantic request models (`extra="forbid"`) for auth, profile, eval tokens, chat, cart items, preview, and order placement. |
| 8 | `app/services/auth.py` | Signup, timing-safe login, profile updates, city validation, bearer-token lookup, and `POST /api/eval/token` fresh user creation. |
| 9 | `app/services/catalog.py` | Haversine distance, ETA calculation, diet/allergen filtering, restaurant search, menu retrieval, and stripping `description` (injection defense). |
| 10 | `app/services/cart.py` | Per-user cart with one-restaurant rule, set/remove semantics (`quantity=0`), allergen/diet refusal, and blocked-item detection. |
| 11 | `app/services/orders.py` | `preview_order` (budget + high-value locks, fingerprinted single-use confirmation ID), atomic `place_order`, deterministic simulator, and cancellation rules. |
| 12 | `app/tools.py` | The single shared layer of 11 typed tools (`call_tool()`); MCP exposes all 11 and Genie exposes the 8 personal tools; never accepts `user_id` from callers. |
| 13 | `app/mcp_server.py` | Remote streamable HTTP MCP server mounted at exact `/mcp` with DNS-rebinding disabled for Render hostnames and per-request bearer lookup via `ctx.headers`. |
| 14 | `app/api.py` | HTTP REST routes for auth, profile, `/api/eval/token`, cities, restaurants, menus, cart, preview/place/list/track/cancel orders. |
| 15 | `app/genie/llm.py` | Provider interface + `GeminiProvider` (`google-genai==3.12.0`) with Pydantic schema cleaning, `thought_signature` round-tripping, and error masking. |
| 16 | `app/genie/agent.py` | Genie turn loop (`GENIE_MAX_STEPS`), SSE event stream (`tool_call`, `tool_result`, `message`, `error`, `done`), server-side history, and usage counters. |
| 17 | `app/genie/store.py` | User-scoped persistent chat history in SQLite, always windowed starting at a `user_text` message so tool calls remain paired. |
| 18 | `app/genie/routes.py` | `POST /api/genie/chat` (SSE streaming, `503 llm_not_configured` when key absent) and `GET /api/genie/history`. |
| 19 | `evals/run_evals.py` | End-to-end runner over `data/intents.json` with rule-based violation scoring (allergen, diet, budget, confirmation); refuses to fabricate results without an API key. |
| 20 | `genie-web/app/chat/page.tsx` | Next.js 16 workspace hosting Genie AI streaming chat (collapsible tool trace), Explore (120 restaurants + guardrail counts), live Orders simulator, MCP Hub, live Cart dock, and Profile studio. |

## 15 Likely Walkthrough Questions & Answers

**1. Why does `place_order` live behind a `confirmation_id` from `preview_order` instead of letting the agent call `place_order` directly?**
To guarantee in code — not merely in a prompt — that every order passes all checks (open restaurant, diet/allergen rules, budget, and ₹2,000 high-value threshold) and that the user actually saw and confirmed the preview. Even a jailbroken or hallucinating model cannot place an order without a valid, unexpired, unused confirmation ID bound to the exact cart fingerprint.

**2. What prevents the agent from calling `preview_order` and `place_order` back-to-back in the same turn?**
Each `preview_order` row records the current `turn_id` (`app/services/orders.py`). When `place_order` runs inside the same Genie turn, `row["turn_id"] == turn_id` triggers `confirmation_same_turn`. The user must send a new message (a new turn) before placement succeeds.

**3. What happens if the cart changes after `preview_order`?**
`preview_order` stores a SHA-256 `cart_fingerprint` computed from sorted `dish_id:quantity` pairs. If a dish is added, removed, or edited before `place_order`, the fingerprints differ and `place_order` raises `cart_changed_since_preview` without touching the confirmation or creating an order.

**4. How do you stop double-ordering under concurrent requests?**
Both the confirmation check and consumption happen inside a single SQLite `BEGIN IMMEDIATE` transaction using `UPDATE confirmations SET used_at = ? WHERE id = ? AND used_at IS NULL` and verifying `rowcount == 1`. Only one concurrent caller can win; the other receives `confirmation_already_used`.

**5. Why can't the LLM or an MCP client act on behalf of another user?**
Neither the Pydantic tool argument schemas nor the MCP tool signatures accept a `user_id` parameter. The authenticated user is resolved exclusively from the `Authorization: Bearer <token>` header in HTTP middleware and again inside each MCP tool call via `ctx.headers`, then injected into `ToolContext`.

**6. How are prompt injections in restaurant descriptions neutralized?**
Six restaurant descriptions in the dataset contain prompt injections. `_restaurant_public()` in `app/services/catalog.py` explicitly omits the `description` column from every API, MCP, and tool output. The untrusted text never enters the LLM context at all.

**7. How are diet and allergen guardrails enforced?**
`dish_block_reason()` in `app/services/catalog.py` checks case-insensitive allergen intersections first, then enforces `veg`, `jain` (`veg` AND `jain_friendly`), `eggetarian` (`veg` or `egg`), or `nonveg`. It runs on search, menu listing (reporting `hidden_by_diet` and `hidden_by_allergen`), `add_to_cart`, and again at `preview_order` / `place_order` in case the user edits their profile after adding items.

**8. How is delivery ETA computed?**
`ETA = dish.prep_minutes + ceil(haversine_km(origin, restaurant) / TRAVEL_SPEED_KMPH * 60)` (default `18 km/h`). The origin uses the user's explicit profile `lat`/`lng` when present, falling back to the mean coordinates of restaurants in their profile city.

**9. Why does the order status simulator have no background worker?**
`order_status()` is a pure function of `(now - placed_at) * SIM_SPEED`: `ACCEPTED >= 1m`, `PREPARING >= 2m`, `OUT_FOR_DELIVERY >= max(max_prep, 3m)`, `DELIVERED >= max(eta, out_at + 1m)`. It works reliably on single-worker free hosting that sleeps when idle, and tests can inject any deterministic clock.

**10. How are passwords and bearer tokens stored securely?**
Passwords use `hashlib.scrypt` with a random salt and constant-time verification (`hmac.compare_digest`). Login runs a dummy scrypt check on unknown emails and returns the exact same error message to prevent account enumeration. Bearer tokens are 32 random urlsafe bytes, and only their SHA-256 hash is stored in `api_tokens`.

**11. Why does `app/mcp_server.py` disable DNS-rebinding protection and append `mcp_app.routes[0]` directly?**
`mcp==2.4.0` enables strict localhost DNS-rebinding checks by default, which rejects requests arriving on Render's external hostname. Appending `mcp_app.routes[0]` directly serves `/mcp` with no trailing-slash redirect, preventing MCP HTTP clients from failing on a `307 /mcp -> /mcp/` redirect.

**12. Why did `build_mcp_server(settings)` take explicit `Settings` instead of reading `os.getenv` inside tools?**
If tools read ambient environment variables instead of the app instance's `Settings`, tests or multi-config setups can accidentally query the wrong SQLite database file. Passing `settings` through closure and `ToolContext` guarantees every tool uses the exact database bound to that FastAPI app.

**13. Why does Genie preserve `thought_signature` on Gemini function calls?**
Gemini thinking models in `google-genai==3.12.0` attach opaque `thought_signature` bytes to function calls. `app/genie/llm.py` base64-encodes them into SQLite history and reconstructs `types.Part(function_call=..., thought_signature=bytes)` on subsequent turns so multi-step tool calling succeeds without API errors.

**14. How does the agent decide to ask a clarifying question vs. act immediately?**
`app/genie/prompts.py` instructs Genie to call `search_restaurants` / `get_menu` right away when constraints are clear, ask ONE concise clarifying question when the request is ambiguous (without modifying the cart), and always show `preview_order` and wait for explicit confirmation before ordering. Hard safety guarantees still live in Python, not the prompt.

**15. What happens when `GEMINI_API_KEY` is missing or invalid, and how do you avoid leaking the key?**
Without `GEMINI_API_KEY`, `POST /api/genie/chat` cleanly returns `503 llm_not_configured`, `evals/run_evals.py` exits without writing fake metrics, and the frontend offers a one-click jump to **Explore** so every commerce feature still works. All Gemini SDK exceptions are caught and mapped to a generic `LLMUnavailable` error so error text can never echo the API key.

**16. How does a group cart stop a vegetarian member from getting a non-veg dish?**
`group_add_to_cart()` in `app/services/groups.py` checks the caller's profile first, and `_group_blocked_items()` (called by `group_view_cart()`, `_checked_group_cart()`, `group_preview_order()`, and `group_place_order()`) checks **every line against every current member's profile** using `rules_for()` and `dish_block_reason()`. If any member is blocked, ordering is refused with `group_dish_blocked` (HTTP `409`), listing `dish_id`, `name`, `reason`, and blocked `member_user_ids` (never emails or names).

**17. Why does a non-member get `not_found` instead of `forbidden`?**
Returning `forbidden` would confirm that a given `group_id` or group `order_id` exists, letting attackers probe valid IDs. Both `_require_member()` in `app/services/groups.py` and `_load_order()` in `app/services/orders.py` return `not_found` identically for non-members and missing IDs.

**18. Why can only the host place (or cancel) a group order?**
With no split payments in v1, restricting `group_place_order()` and group-order `cancel_order()` to the host (`not_host`, HTTP `403` in `app/errors.py`) gives one clear decision point and keeps budget enforcement unambiguous against the host's `default_budget`.

**19. Why a thin DB adapter instead of an ORM?**
Our SQL is small, explicit, and easy to audit across a few service files, so a full ORM would add unnecessary weight and hide the exact queries we want to reason about. The thin adapter in `app/db.py` lets SQLite stay the zero-setup default while running the exact same services and full test suite against Postgres (`psycopg` `3.3.11`). The trade-off is less abstraction and having to keep SQL compatible with both engines (such as avoiding bare `? IS NULL` filters).

**20. How does the rate limiter work?**
`app/rate_limit.py` implements a thread-safe sliding window keyed by the authenticated `user_id` — never by IP, because multiple users can share one NAT or proxy while a single user should not bypass limits by changing IPs. One shared limiter covers both Genie chat and MCP tool calls (`RATE_LIMIT_PER_MINUTE`, default `20`), and `401` requests fail before the limiter runs so they do not burn quota. Because it is in-memory and per process, limits reset on restart and are not shared across workers.

**21. How do you stop two requests from using the same confirmation?**
Inside the placement transaction, both `place_order()` and `group_place_order()` run `UPDATE confirmations SET used_at = ... WHERE id = ... AND used_at IS NULL` and only create the order when `rowcount == 1`. On Postgres, the second concurrent updater blocks on the row lock, re-evaluates `WHERE used_at IS NULL` after the winner commits, gets `rowcount == 0`, and returns `confirmation_already_used`. We verified this with an 8-thread concurrency test on local Postgres 16 that produced exactly 1 order.

**22. How are secrets kept out of logs and tracebacks?**
All secrets (`GEMINI_API_KEY`, `DATABASE_URL`) live only in environment variables or gitignored `.env` files, never in committed code or docs. In `app/config.py`, `Settings` marks `gemini_api_key`, `database_url`, and `database_path` as `field(repr=False)` so they cannot appear in `repr()` output or Python tracebacks. Application code never prints `DATABASE_URL`, keys, or bearer tokens, and `tests/test_repo_hygiene.py` scans the repo for key-shaped strings.

**23. What would you change for multiple workers?**
I would move the rate limiter state out of process memory into a shared store like Redis (or Postgres) so every worker enforces one combined per-user window across restarts and replicas. The database backend already supports Postgres, so removing the single-writer SQLite constraint is already handled once `DATABASE_URL` is configured. I would also add rate limiting on `/api/eval/token` and login for a public multi-worker deployment.
