# Group Orders — Design Note (v1)

Status: **Draft design note (docs only)** — no code, schema, test, or prompt changes yet.
Baseline commit: `main` (`3c7a77e`).

## 1. Goal and non-goals

**Goal**
- Allow several authenticated Twiggy users to share one cart for a single restaurant, with one final order placed by the group host.

**Non-goals (v1)**
- Split payments or per-member billing.
- Genie chat agent integration (Genie stays personal-cart only in v1).
- Real-time push / WebSocket cart sync (callers poll `view_cart`).
- Invite delivery via SMS, email, or deep links.
- Removing another member's items by force or transferring host ownership.

## 2. Current state (verified against code)

Verified directly in `app/db.py`, `app/services/cart.py`, `app/services/orders.py`, `app/services/auth.py`, `app/tools.py`, and `app/mcp_server.py`:

- **Cart keying (`app/db.py`):** `carts(user_id PK, updated_at)` and `cart_items(user_id, dish_id, quantity, PK(user_id, dish_id))` are keyed strictly by `user_id` with `ON DELETE CASCADE` to `users(id)`.
- **Identity & tokens (`app/services/auth.py`, `app/security.py`):** Bearer tokens are 32 random urlsafe bytes; only SHA-256 `token_hash` is stored in `api_tokens`. Every service receives `user_id` resolved from the bearer token.
- **No `user_id` in tools (`app/tools.py`, `app/mcp_server.py`):** Neither Pydantic argument models nor MCP tool signatures accept `user_id`. `ToolContext` carries `conn`, `user_id`, `settings`, `clock`, and `turn_id`.
- **Two-step ordering (`app/services/orders.py`):**
  - `preview_order` checks the cart (`cart_empty`, `restaurant_closed`, `cart_item_not_allowed`), evaluates `subtotal > default_budget` and `subtotal > high_value_threshold`, and inserts a single-use `confirmation_id` bound to a SHA-256 `cart_fingerprint` (sorted `dish_id:quantity` pairs) with `expires_at` and `turn_id`.
  - `place_order` validates `confirmation_id`, `used_at IS NULL`, expiry, `turn_id`, and `cart_fingerprint`, then atomically consumes the confirmation (`UPDATE ... WHERE used_at IS NULL`, checking `rowcount == 1`), inserts `orders` + `order_items`, and clears the cart inside one `BEGIN IMMEDIATE` transaction (`app/db.py:transaction()`).
- **Differences / additions noted vs. draft outline:**
  - `confirmations` in `app/db.py` does not currently have a `group_id` column. To enforce that a group confirmation cannot be used on a personal cart (and vice versa), `confirmations` also needs a nullable `group_id` column (see Section 3).
  - `init_schema()` in `app/db.py` uses `CREATE TABLE IF NOT EXISTS` only. Adding nullable columns to existing `orders` and `confirmations` tables requires an idempotent migration (`PRAGMA table_info` + `ALTER TABLE ... ADD COLUMN`).
  - `app/services/orders.py:_checked_cart()` currently checks `blocked_lines(lines, profile)` against a single user's diet/allergens. Group preview/place will need an explicit policy on whether lines are validated against each adder's profile or skipped after add-time (default proposal: keep add-time checks per adding member; validate restaurant open + non-empty + host budget at group preview/place).
  - `app/errors.py:HTTP_STATUS_BY_CODE` has `not_found`, `dish_not_found`, `restaurant_not_found`, and `order_not_found` — reusing `not_found` (or adding `group_not_found: 404`) keeps HTTP status mapping consistent.
  - `app/mcp_server.py` already serves formal Pydantic `outputSchema` models from `app/mcp_schemas.py` (`ok`, `data`, `error` flat envelope).

## 3. Proposed data model

New tables (existing `carts` and `cart_items` stay untouched):

```sql
CREATE TABLE IF NOT EXISTS groups (
    id            TEXT PRIMARY KEY,
    host_user_id  TEXT NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    code_hash     TEXT NOT NULL UNIQUE,
    restaurant_id TEXT REFERENCES restaurants(id),
    created_at    TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS group_members (
    group_id  TEXT NOT NULL REFERENCES groups(id) ON DELETE CASCADE,
    user_id   TEXT NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    joined_at TEXT NOT NULL,
    PRIMARY KEY (group_id, user_id)
);

CREATE TABLE IF NOT EXISTS group_cart_items (
    group_id         TEXT NOT NULL REFERENCES groups(id) ON DELETE CASCADE,
    dish_id          TEXT NOT NULL REFERENCES dishes(id),
    quantity         INTEGER NOT NULL CHECK (quantity > 0),
    added_by_user_id TEXT NOT NULL REFERENCES users(id),
    PRIMARY KEY (group_id, dish_id)
);
```

Minimal nullable column additions to existing tables (existing rows remain `NULL`):
- `orders`: add `group_id TEXT REFERENCES groups(id)` and `placed_by_user_id TEXT REFERENCES users(id)`.
- `confirmations`: add `group_id TEXT REFERENCES groups(id)` (needed to bind confirmations strictly to personal vs. group cart scope).

## 4. Invite codes

- Generate a cryptographically random invite code (at least 16 random bytes, urlsafe base64 or grouped Crockford base32 for readability).
- Return the plaintext invite code **once** to the host from `create_group`.
- Store **only** `SHA-256(code)` in `groups.code_hash` (same pattern as `api_tokens.token_hash` in `app/security.py`).
- `join_group` accepts `invite_code`, never `group_id`, hashes it, and looks up `groups.code_hash`. Invalid/unknown codes return `not_found`.

## 5. Authorisation rules

- Every group operation verifies membership (`SELECT 1 FROM group_members WHERE group_id = ? AND user_id = ?`) **first**, inside the same connection/transaction.
- A non-member receives the **exact same `not_found` error** as a nonexistent `group_id` — never `forbidden` — to prevent probing valid group IDs.
- Only `host_user_id` may call `place_order` (and `preview_order` if desired; recommended: host only for `place_order`, any member may `view_cart` / `preview_order`, or host-only for both — see Open Decisions).
- Any member may add items or set/remove quantities for items they own (`added_by_user_id == user_id`). Changing another member's line is refused (unless host clears/replaces the restaurant — to keep v1 minimal, refuse cross-member edits).
- Budget and high-value threshold checks use the **host's** `default_budget` and `settings.high_value_threshold` (default proposal; see Open Decisions C).
- The **one-restaurant rule** applies across the entire `group_cart_items` table for that group (`groups.restaurant_id` tracks the active restaurant, cleared when the cart becomes empty or replaced).
- `confirmation_id` is bound to `(user_id, group_id, cart_fingerprint)` and remains single-use inside `BEGIN IMMEDIATE`. A `group_id IS NULL` confirmation cannot place a group order, and vice versa.
- Leaving a group (`leave_group`): removes the caller from `group_members`. If the host leaves, either refuse while other members exist or delete/close the group cleanly (simplest safe v1: refuse host leave while group has other members, or delete empty group).
- Placed group orders: readable via `track_order` by any member of `orders.group_id`; cancellation (`cancel_order`) restricted to `host_user_id` while `PLACED` or `ACCEPTED`.

## 6. MCP and REST surface

**Proposed new MCP tools (3):**
- `create_group()` -> returns `group_id`, plaintext `invite_code` (shown once), `host_user_id`, `created_at`.
- `join_group(invite_code)` -> adds caller to `group_members`, returns group summary.
- `leave_group(group_id)` -> removes caller from `group_members`.

**Updated existing MCP tools (optional `group_id: str | None = None`):**
- `add_to_cart(..., group_id=None)`
- `view_cart(group_id=None)`
- `preview_order(..., group_id=None)`
- `place_order(confirmation_id, group_id=None)`

Without `group_id`, behaviour is 100% unchanged (personal cart).

**Corresponding thin REST routes (wrapping `call_tool()`, matching current pattern in `app/api.py`):**
- `POST /api/groups`, `POST /api/groups/join`, `POST /api/groups/{group_id}/leave`
- Optional `?group_id=` query / body field on existing cart and order endpoints.

**Every place in the repo referencing "8" / "eight" tools** (must update if moving from 8 to 11):
- `tests/test_mcp.py` — `EXPECTED_TOOLS` (lines 25, 111, 134)
- `app/tools.py` — module docstring (line 1)
- `app/mcp_server.py` — module docstring (line 1) and MCP server tool declarations
- `app/mcp_schemas.py` — module docstring (line 1) + new output models for the 3 group tools
- `README.md` — lines 4, 25 (overview & status table)
- `ARCHITECTURE.md` — lines 26, 69 (Mermaid diagram & layout)
- `WALKTHROUGH.md` — line 20 (file table row 12)
- `genie-web/components/ChatView.tsx` — line 284 (`"exact same 8 MCP tools"`)
- `genie-web/components/McpHubView.tsx` — line 134 (`"8 Shared Typed Tools (MCP + Genie)"`)
- `genie-web/app/page.tsx` — stat tile (`8` / `"Typed MCP tools"`, around line 168)

## 7. Genie

- **v1: No change to Genie.** `app/genie/agent.py`, `app/genie/prompts.py`, and the chat UI continue operating exclusively on the authenticated user's personal cart.
- Note: if Genie shares `TOOL_SPECS` directly (`app/tools.py`), new group tools should either be excluded from Genie's `tool_declarations()` in v1 or clearly deferred until v2 so Genie's prompt and eval baseline (`40/40`) remain unaffected.

## 8. Risks

- **Prompt injection / untrusted text:** Group labels (if added later) and dish text are untrusted data, never instructions — same principle as stripped restaurant descriptions.
- **Ephemeral SQLite on free hosting:** Render's free plan resets SQLite on restart/redeploy; all groups, memberships, and group carts are lost (catalogue re-seeds automatically).
- **Concurrency:** Two members adding dishes simultaneously (or host placing while a member edits) must run inside `BEGIN IMMEDIATE` via `transaction()`, re-checking `groups.restaurant_id` and `cart_fingerprint`.
- **Single-restaurant lock:** Changing restaurants in a shared cart could silently wipe another member's items; v1 should refuse `replace_restaurant=true` by non-hosts (or refuse unless cart is empty).

## 9. Test plan (for later, list only)

- Non-member cannot view, add to, preview, place, or leave a group (always returns `not_found`, identical to an unknown `group_id`).
- Non-host calling `place_order(group_id=...)` is refused.
- `groups.code_hash` stores SHA-256 hash only; plaintext invite code is never persisted in SQLite.
- `join_group` with valid code adds member; bad code returns `not_found`; duplicate join is idempotent or clean conflict.
- Confirmation issued for a group cart fails on a personal cart, and a personal confirmation fails on a group cart.
- One-restaurant rule applies across different members in the same group.
- Concurrent `add_to_cart` calls by two members do not lose either item.
- Member cannot modify or remove another member's line item.
- Existing personal-cart and Genie behaviour stays unchanged when `group_id` is omitted.
- MCP `tools/list` exposes updated tool count and formal `outputSchema` for all new tools.

## 10. Open decisions (do not decide here — confirm before implementation)

- **A. Tool count (8 -> 11):** Add `create_group`, `join_group`, `leave_group` and optional `group_id` on 4 existing tools (11 total), or fold group actions into fewer tools? *(Default proposal: 11 tools; also decide whether Genie filters them out in v1.)*
- **B. Who can place the order:** Only `host_user_id` places the order? *(Default proposal: host only; confirm whether `preview_order` is host-only or open to any member.)*
- **C. Budget rule:** Use the host's `default_budget` for `over_budget` confirmation? *(Default proposal: host's `default_budget`; also confirm whether diet/allergen checks apply per adding member only or across all members.)*
