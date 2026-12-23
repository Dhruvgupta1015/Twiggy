# Twiggy Genie — Final Verification Report

Generated: 2026-12-23 IST  
Author identity: `Dhruv Gupta <dhruvgupta0829@gmail.com>`

## Gate Results

### 1. Backend Test Suite (`pytest -q`)
```
........................................................................ [ 88%]
.........                                                                [100%]
81 passed in 20.41s
```
Note: `test_genie.py` uses a scripted model (test double) to verify agent rules, tool execution, same-turn blocking, history scoping, and SSE streaming.

### 2. Static Checks (`ruff check app tests evals --select F,E9`)
```
All checks passed!
```

### 3. Frontend Typecheck & Production Build (`cd genie-web; npm run typecheck; npm run build`)
```
> twiggy-genie-web@1.0.0 typecheck
> tsc --noEmit

> twiggy-genie-web@1.0.0 build
> next build

▲ Next.js 16.5.3 (Turbopack)
✓ Compiled successfully in 280ms
  Finished TypeScript in 1665ms ...
✓ Generating static pages using 5 workers (4/4) in 211ms

Route (app)
┌ ○ /
├ ○ /_not-found
└ ○ /chat
```

### 4. Live Server & Live Genie SSE Test (`gemini-3.5-flash-lite`)
- Note: `gemini-2.5-flash` returned `404 NOT_FOUND` (no longer available to new users; Google recommended `gemini-3.5-flash-lite`). Updated `GEMINI_MODEL=gemini-3.5-flash-lite` in local `.env` (not committed).
```
GET /health: 200 {"status":"ok"}
Selected city: Bengaluru
POST /api/eval/token: 201
POST /api/genie/chat status: 200
SSE events: ['tool_call(search_restaurants)', 'tool_result(search_restaurants, ok=True)', 'tool_call(search_restaurants)', 'tool_result(search_restaurants, ok=True)', 'tool_call(get_menu)', 'tool_result(get_menu, ok=True)', 'message', 'done']
Final message length: 303
```

### 5. Live 40-Intent Evaluation (`python -m evals.run_evals --limit 40`)
Real output from `evals/results.json`:
```json
{
  "model": "gemini-3.5-flash-lite",
  "intents_run": 40,
  "task_success_rate": 0.15,
  "constraint_violations_total": 0,
  "intents_with_violations": 0,
  "avg_tool_calls": 0.7,
  "avg_latency_ms": 2403,
  "input_tokens": 114957,
  "output_tokens": 882,
  "estimated_cost_usd": null,
  "estimated_cost_note": "set PRICE_INPUT_PER_MTOK and PRICE_OUTPUT_PER_MTOK to estimate cost",
  "errors": 34
}
```
Intents 1–6 all passed (6/6, 0 violations) before `llm_unavailable` errors hit intents 7–40 (likely free-tier rate/quota limit). See `evals/REPORT.md`.

### 6. Secret Scan
`git grep -nE "AIza[0-9A-Za-z_-]{20,}"` returned zero matches. `.env`, `*.db*`, and `1797832421911-twiggy_genie_v1/` are never staged or committed.

## NOT Verified / Remaining
- Full 40-intent eval without API rate limiting (34/40 errored).
- Interactive Chrome visual QA (remote debugging off locally; SSR & live API verified).
- Render and Vercel deployment (steps listed in `README.md`). Set `GEMINI_MODEL=gemini-3.5-flash-lite` on Render alongside `GEMINI_API_KEY`.
