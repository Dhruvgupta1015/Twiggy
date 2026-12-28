# Production Verification Plan — Neon Postgres on Render (Batch 4b)

This checklist is for the **operator (user)** to verify that the Render API persists data in Neon Postgres across restarts. Never paste `DATABASE_URL`, `GEMINI_API_KEY`, passwords, or tokens into chat, issues, or the repository.

## 1. Set `DATABASE_URL` in Render
- Open the `twiggy-api` service in the Render dashboard → **Environment**.
- Set `DATABASE_URL` to your Neon **POOLED** connection string (the `-pooler` hostname) with `sslmode=require`.
- Do **not** share or commit this connection string.
- (`app/db.py` disables psycopg server-side prepared statements with `prepare_threshold=None` for PgBouncer transaction-mode compatibility.)

## 2. Deploy latest commit
- In Render → **Manual Deploy** → **Deploy latest commit**.
- Wait until the service status shows **Your service is live**.

## 3. Health check
- Run:
  ```bash
  curl -i https://twiggy-api-pxhp.onrender.com/health
  ```
- Expect HTTP `200` with `{"status":"ok"}`.

## 4. Persistence test (survives restart)
1. **Sign up** with a throwaway, unique email and password:
   ```bash
   curl -i -X POST https://twiggy-api-pxhp.onrender.com/api/auth/signup \
     -H "Content-Type: application/json" \
     -d '{"email":"persist-check-<unique>@example.com","password":"<local-throwaway-password>","name":"Persist Check"}'
   ```
   - Expect HTTP `201`. Record the **email only** (never save the password or returned token in a file).
2. **Restart Render:** go to Render → **Manual Deploy** → **Deploy latest commit** (or restart service) and wait until it is live again.
3. **Log in** with the same throwaway email and password:
   ```bash
   curl -i -X POST https://twiggy-api-pxhp.onrender.com/api/auth/login \
     -H "Content-Type: application/json" \
     -d '{"email":"persist-check-<unique>@example.com","password":"<local-throwaway-password>"}'
   ```
   - Expect HTTP **`200`**.
   - If it returns **`401`**, persistence failed (the user did not survive the restart). **Stop and report** before making further changes.

## 5. Optional Genie smoke test (1 message only)
- Create a fresh eval user or use the logged-in token in memory only, and send **one** message to `POST /api/genie/chat` (e.g. `"mujhe veg thali chahiye"`) to conserve Gemini free-tier quota.
- Confirm HTTP `200` with SSE events (`tool_call`, `tool_result`, `message`, `done`).

## 6. Rollback
- If anything breaks, remove `DATABASE_URL` from the Render **Environment** tab and redeploy.
- The app automatically falls back to SQLite (catalogue re-seeds on startup; note free-plan SQLite data resets on restart).
