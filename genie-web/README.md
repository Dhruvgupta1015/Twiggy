# Twiggy Genie (web)

Next.js 16 frontend for the Genie chat agent. It talks to the Twiggy backend in `../` over HTTPS.

## Run locally

    npm install
    cp .env.example .env.local        # set NEXT_PUBLIC_API_BASE_URL to your backend
    npm run dev                        # http://localhost:3000

The backend must allow this origin in `CORS_ORIGINS` (for example `http://localhost:3000`).

## Checks

    npm run typecheck
    npm run build
