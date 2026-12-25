# Tomato Live

Async food-delivery order dispatch and tracking API built with FastAPI, SQLAlchemy,
PostgreSQL, and Redis. The deployment target is Python 3.12+, PostgreSQL 16, and
Redis 7.

**Live demo:** [Tomato Live frontend](https://tomato-live-frontend.onrender.com/) ·
[API health](https://tomato-live-api-hfv3.onrender.com/health)

## Architecture

```mermaid
flowchart LR
  Client --> API[FastAPI API]
  API --> PG[(PostgreSQL)]
  API --> Redis[(Redis: GEO, queue, Pub/Sub, rate limits)]
  Redis --> Worker[Dispatch / expiry / offline worker]
  Worker --> PG
  Worker --> Rider
  Redis --> SSE[SSE tracking subscribers]
```

The API persists orders, state transitions, idempotency records, webhook event
deduplication, and audit events in PostgreSQL. Redis holds ephemeral rider
locations, dispatch jobs, rider assignments, and tracking messages. The worker
is a separate service in Compose; set `RUN_EMBEDDED_WORKER=true` to run it in
the API process for a single-service deployment.

## Quickstart

```sh
cp .env.example .env
docker compose up --build
```

The local Compose API container applies database migrations before starting.
The production Docker image does not run migrations at startup; run
`alembic upgrade head` once as a release step before starting the API.

The API is available at `http://localhost:8000`; OpenAPI docs are at `/docs`.
The local frontend is the sandbox console. Run it with
`docker compose --profile frontend up --build`, or start Vite with
`cd frontend && npm install && npm run dev`.

## Production setup

The production frontend image builds static assets and serves them with
unprivileged Nginx. Build it with public frontend configuration:

```sh
docker build -t tomato-live-frontend \
  --build-arg VITE_API_BASE_URL=https://api.example.com \
  --build-arg VITE_SUPABASE_URL=https://your-project.supabase.co \
  --build-arg VITE_SUPABASE_ANON_KEY=your-public-anon-key \
  ./frontend
```

The Supabase anon key is public; do not put Supabase service-role credentials,
Razorpay secrets, or database credentials in frontend build variables.
Configure the backend with `APP_ENV=staging`. Payments are enabled by default;
when enabled, staging requires Razorpay test credentials and production
requires live Razorpay keys. Set `PAYMENTS_ENABLED=false` to deploy without
payment credentials; payment endpoints return `503` until re-enabled. Both
environments require PostgreSQL, non-local Redis, explicit HTTPS CORS origins,
rate limiting enabled, and evaluation hooks/bypass disabled. Production also
disables interactive API documentation. The API listens on `PORT` when
supplied by the hosting platform.
The API container defaults to `APP_ENV=production`; local Compose explicitly
uses development settings.

## Deploy to Render

The root `render.yaml` Blueprint provisions the API, frontend, PostgreSQL 16,
and a private Redis-compatible Key Value instance in Singapore. The API runs
the dispatch loop in-process to avoid requiring a separate worker service on
the free demo setup. Free Render services can sleep when idle, and free
PostgreSQL instances are temporary; use paid, always-on services and a separate
worker for a persistent production deployment.

1. Sign in to Render and choose **New → Blueprint**.
2. Connect `Saumya79S/tomato-live-hackathon`, select `main`, and review the
   resources before deploying.
3. Enter the Supabase project URL and public anon key for the frontend
   variables. This Blueprint initially sets `PAYMENTS_ENABLED=false`, so
   Razorpay credentials can be added later. Keep secret values in Render; do
   not put them in Git or share them in chat.
4. Deploy the Blueprint. When enabling payments later, add Razorpay test
   credentials and a webhook secret of at least 32 bytes, set
   `PAYMENTS_ENABLED=true` and `VITE_PAYMENTS_ENABLED=true`, and configure the
   Razorpay webhook endpoint as `https://<api-host>/api/payments/webhook`.
   Subscribe to `payment.captured` and `order.paid`.
5. In Supabase Auth URL configuration, add
   `https://tomato-live-frontend.onrender.com` as the site URL/allowed redirect
   URL. Set the same origin in the API's `CORS_ORIGINS` if Render assigns a
   different frontend hostname. If the API hostname differs, update
   `VITE_API_BASE_URL` on the frontend to its HTTPS URL and redeploy.

The Blueprint uses `APP_ENV=staging` with online payments disabled. Do not
enable payments or switch to live payment keys until credentials, webhook
settings, production settings, and the public frontend origin have been
reviewed.

Set `SUPABASE_URL` to the project URL. The API validates Supabase access tokens
against the project's JWKS and requires the `authenticated` audience and
`app_metadata.tomato_role` claim. Assign `customer`, `restaurant`, `rider`, or
`admin` using a trusted server-side Supabase Admin API process or auth hook;
never let users set this role in `user_metadata` or from the browser. A role
change takes effect after the user refreshes their token or signs in again.

Razorpay orders are created by the backend from database menu prices in INR.
The current amount is the menu subtotal; delivery fees, taxes, and discounts
are not modeled yet.
Configure `RAZORPAY_KEY_ID`, `RAZORPAY_KEY_SECRET`, and
`RAZORPAY_WEBHOOK_SECRET` as backend secrets. Set the Razorpay webhook URL to
`/api/payments/webhook` and subscribe to `payment.captured` and `order.paid`.
The backend verifies the raw request body signature and deduplicates using
`X-Razorpay-Event-Id`; only a verified webhook marks an order paid.

After an admin user has the `admin` role claim, use the admin UI to add
restaurants, menu items, and rider profiles. Restaurant and rider IDs must be
the corresponding Supabase user UUIDs. Customers can then browse available
menu items and place orders. Razorpay Checkout is available when
`PAYMENTS_ENABLED` and `VITE_PAYMENTS_ENABLED` are both `true`; otherwise new
orders remain unpaid and payment actions are unavailable. New signups must be
assigned a server-managed application role before they can use the API.

For production builds, set `VITE_API_BASE_URL`, `VITE_SUPABASE_URL`, and
`VITE_SUPABASE_ANON_KEY` at build time. The frontend refuses production builds
without those values; only HTTPS API URLs or `/` for same-origin API routing
are accepted. Set `VITE_PAYMENTS_ENABLED=false` to hide checkout until the
backend payment credentials are configured.
Tests use an in-memory SQLite database for fast service-level verification:

```sh
pip install -e '.[test]'
pytest
```

In development, local evaluation tokens are enabled only when
`ENABLE_EVAL_HOOKS=true`. Staging and production use Supabase JWT verification.

The moving-rider/payment/dispatch simulator is `python scripts/simulate.py`.
For local webhook demonstrations only, `VITE_WEBHOOK_SECRET` may be set in
`frontend/.env.local` and must match the backend `WEBHOOK_SECRET`. This legacy
simulator is development-only; never use its secret as a production payment
flow.

## Environment

| Variable | Purpose |
|---|---|
| `DATABASE_URL` | Async SQLAlchemy DSN; production uses `postgresql+asyncpg` |
| `REDIS_URL` | Redis connection URL |
| `APP_ENV` | `development`, `staging`, or `production`; non-development modes validate deployment settings |
| `SUPABASE_URL` | Supabase project URL used for JWKS token verification |
| `SUPABASE_JWT_AUDIENCE` | Expected JWT audience (default `authenticated`) |
| `RAZORPAY_KEY_ID` / `RAZORPAY_KEY_SECRET` | Backend credentials for creating INR payment orders |
| `RAZORPAY_WEBHOOK_SECRET` | Razorpay webhook HMAC secret |
| `PAYMENTS_ENABLED` | Enables Razorpay API routes; defaults to `true` |
| `JWT_SECRET` / `JWT_ALGORITHM` | Local development evaluation-token signing only |
| `WEBHOOK_SECRET` | Local development webhook simulator only |
| `OPENAI_API_KEY` / `GEMINI_API_KEY` | Optional support assistant provider credentials |
| `ENABLE_EVAL_HOOKS` | Enables `/api/eval/actors` |
| `RUN_EMBEDDED_WORKER` | Runs queue and sweeper loops inside the API |
| `CORS_ORIGINS` | Comma-separated browser origins allowed by the API |
| `RATE_LIMIT_ENABLED` | Enables Redis sliding-window request limits |
| `RATE_LIMIT_EVAL_BYPASS` | Bypasses rate limiting for eval routes |
| `RATE_LIMIT_DEFAULT`, `RATE_LIMIT_ORDERS`, `RATE_LIMIT_WEBHOOK`, `RATE_LIMIT_RIDERS` | Per-route window ceilings |
| `RATE_LIMIT_WINDOW_SECONDS` | Sliding-window duration in seconds |

## Tracking and dispatch invariants

`GET /api/orders/{id}/track` sends a `snapshot` immediately, then Redis Pub/Sub
events (`location_update`, `status_update`, `eta_update`) and 15-second
keepalive comments. EventSource clients may pass their JWT as `?token=...`.

Double assignment is prevented by locking the order row before locking rider
and offer rows during acceptance, plus the partial unique index on accepted
offers. Rider capacity is checked and incremented in that same transaction.
Offers expire after 30 seconds; late acceptance returns `OFFER_EXPIRED` and
requeues a still-unassigned ready order.

Ready orders are indexed in Redis GEO and retried when a nearby rider reports a
location. The worker periodically reconciles ready, unassigned orders against
PostgreSQL so a lost Redis queue item is recovered after a worker restart or
Redis interruption. An active offer prevents duplicate dispatch attempts.

Location writes go to Redis in a single pipeline (`GEOADD`, alive TTL, location
hash and supply-cell counters) and do not write each heartbeat to PostgreSQL.
Active order ETA updates are published to the order tracking channel.

## API outline

- `GET /api/me` returns the verified Supabase user ID and server-managed role.
- `POST /api/orders` requires an `Idempotency-Key` and customer JWT. In
  staging/production, send menu item IDs and quantities; the server calculates
  the INR subtotal from its catalog.
- `GET /api/orders` returns orders visible to the authenticated role.
- `GET /api/restaurants` and `/api/restaurants/{id}/menu` list restaurants and available items.
- `POST /api/admin/restaurants`, `/api/admin/restaurants/{id}/menu`, and
  `PATCH /api/admin/menu/{id}` manage restaurants and server-priced menus.
- `POST /api/admin/riders` provisions a rider profile for a Supabase user ID.
- `POST /api/orders/{id}/status` applies the explicit order state machine.
- `POST /api/riders/{id}/location`, `/offers`, and `/offers/{offer_id}/accept`
  support rider operations.
- `POST /api/payments/orders` creates a Razorpay order for an authenticated
  customer's server-priced order.
- `POST /api/payments/webhook` verifies Razorpay raw-body HMAC signatures,
  deduplicates events, and checks the captured INR amount against the order.
- `POST /api/support/ask` returns live order facts and a persisted delay reason.
- `GET /api/zones/surge?lat=...&lng=...` returns local demand/supply estimates.

Every API error uses `{"error":{"code":"...","message":"...","details":null}}`.
