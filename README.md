# Professional Telegram Referral + Content Access Bot

A production-ready Telegram platform with a mandatory private-channel verification flow, a
one-time referral/points system, admin-managed dynamic content and menus, a support ticket
system, broadcasts, and a secure web admin panel.

Built with **Python 3.12+, aiogram 3.x, FastAPI, SQLAlchemy 2.x (async), PostgreSQL, Redis,
Alembic** and Docker.

---

## Features

**Bot**
- `/start` flow: user registration, referral deep-links (`ref_<telegram_id>`), welcome screen
- Mandatory **private-channel** verification via the Telegram API (`get_chat_member`) — never trusted from button clicks
- Public channel is informational only and never required
- Main interface with How to Use (admin-configured video + text), Profile, Referral system, Support
- Dynamic content menu driven entirely by the database (text / photo / video / GIF / document / audio)
- Point-locked content (`required_points`), clear lock screens with "you need X more points"
- Referrals award points **exactly once**, only after the referred user completes verification
- Full point audit trail (`point_transactions`) — displayed balance always matches history
- Support tickets with FSM, cancellation, cooldowns and open-ticket limits; admins are notified in Telegram
- Anti-abuse: self/duplicate referral rejection, throttling, backend permission & points enforcement
- Maintenance mode (admins keep access, users see a friendly notice)

**Web admin panel** (`/admin`)
- Session auth with hashed-password support, secure cookies and CSRF protection
- Dashboard with key statistics cards
- User management: search, profile, point adjustments (audited), block/unblock
- Referral list, Content CRUD, dynamic Menu-button CRUD (categories, ordering, locks)
- Support tickets: filter/search, conversation view, reply (delivered to the user), status changes
- Broadcasts to all / verified / minimum-point audiences with per-type media and delivery statistics
- Settings page for non-secret runtime configuration (welcome text/media, how-to, referral reward…)
- Audit logs for every admin action

---

## Requirements

- Python 3.12+ (local runs) or Docker + Docker Compose (recommended)
- A PostgreSQL database
- A Redis instance (FSM storage; falls back to in-memory if unavailable)
- A Telegram bot token from [@BotFather](https://t.me/BotFather)

## 1. Create the Telegram bot

1. Message [@BotFather](https://t.me/BotFather) → `/newbot`, follow the steps.
2. Copy the token into `BOT_TOKEN` and the username (without `@`) into `BOT_USERNAME`.

## 2. Add the bot to the private channel & permissions

1. Create a **private** channel, add the bot as an **administrator**.
2. The bot needs the **"Invite users via link" / member visibility** permission — practically,
   admin rights in the channel are required so `getChatMember` works.
3. Get the channel ID (e.g. forward a channel post to @userinfobot or use Telegram Web's
   `-100…` id) and set `PRIVATE_CHANNEL_ID` and `PRIVATE_CHANNEL_INVITE_LINK`.
4. Optionally set `PUBLIC_CHANNEL_ID` / `PUBLIC_CHANNEL_LINK` for the optional community button.
   Joining the public channel is **never** required.

## 3. Environment variables

Copy the template and fill it in — never commit real secrets:

```bash
cp .env.example .env
```

| Variable | Purpose |
|---|---|
| `BOT_TOKEN` | Bot token from BotFather |
| `BOT_USERNAME` | Bot username without `@` (used in referral links) |
| `BOT_MODE` | `polling` (dev) or `webhook` (production) |
| `WEBHOOK_URL` / `WEBHOOK_SECRET` | Public HTTPS URL + secret path segment for webhook mode |
| `ADMIN_ID` / `ADMIN_IDS` | Telegram admin ID(s); comma separated for multiple admins |
| `SUPPORT_ADMIN_ID` | Telegram ID receiving support tickets (defaults to first admin) |
| `PRIVATE_CHANNEL_ID` / `PRIVATE_CHANNEL_INVITE_LINK` | Mandatory channel + join link |
| `PUBLIC_CHANNEL_ID` / `PUBLIC_CHANNEL_LINK` | Optional community channel |
| `DATABASE_URL` | `postgresql+asyncpg://user:password@host:5432/dbname` |
| `REDIS_URL` | `redis://host:6379/0` |
| `WEBAPP_HOST` / `WEBAPP_PORT` | Admin panel bind address/port (`WEBAPP_PORT=0` disables web) |
| `ADMIN_USERNAME` / `ADMIN_PASSWORD` | Web panel credentials (plain fallback) |
| `ADMIN_PASSWORD_HASH` | Preferred: bcrypt hash of the password |
| `SECRET_KEY` | Long random string used to sign admin sessions |
| `ENVIRONMENT` | `production` enables secure cookies |
| `MAINTENANCE_MODE` | `true`/`false` initial value |
| `REFERRAL_REWARD_POINTS` | Default referral reward (changeable in Settings) |

Generate strong values:

```bash
openssl rand -hex 32            # SECRET_KEY / WEBHOOK_SECRET
python -m app.core.security     # prompts for a password, prints a bcrypt hash
```

## 4. Creating the PostgreSQL database

```sql
CREATE USER bot_user WITH PASSWORD 'change-me-db-password';
CREATE DATABASE telegram_bot OWNER bot_user;
```

## 5. Creating the Redis instance

Any Redis 6+ works. With Docker: `docker run -d -p 6379:6379 redis:7-alpine`.
If Redis is unreachable the bot logs a warning and uses in-memory FSM storage.

## 6. Running locally

```bash
python -m venv .venv
.venv\Scripts\pip install -r requirements.txt      # Windows
# source .venv/bin/activate && pip install -r requirements.txt   # Linux/macOS

copy .env.example .env                              # then edit values

set PYTHONPATH=.                                    # Windows (cmd)
.venv\Scripts\python -m alembic upgrade head        # run migrations
.venv\Scripts\python -m app.main                    # bot (polling) + admin panel on :8000
```

Linux/macOS equivalent:

```bash
export PYTHONPATH=.
python -m alembic upgrade head
python -m app.main
```

Open the admin panel at `http://localhost:8000/admin`.

## 7. Running with Docker

```bash
docker compose up -d --build
docker compose exec bot python -m alembic upgrade head   # first run only
```

Services: `bot` (polling worker), `web` (admin panel + webhook receiver on port 8000),
`postgres`, `redis` — with health checks. Stop with `docker compose down`.

## 8. Running migrations

```bash
python -m alembic upgrade head                 # apply
python -m alembic revision --autogenerate -m "change"   # after model edits
python -m alembic downgrade -1                 # roll back one step
```

## 9. Starting the admin panel

The panel starts automatically with the bot (`python -m app.main`). To run only the web
process (webhook deployments): `uvicorn app.main:app --host 0.0.0.0 --port 8000`.
Log in at `/admin` with `ADMIN_USERNAME` / `ADMIN_PASSWORD`.

## 10. Production deployment (VPS)

1. Install Docker + Docker Compose.
2. Clone the project, create `.env` (use strong secrets, `ENVIRONMENT=production`).
3. Point a domain at the VPS and put a TLS reverse proxy (Caddy/nginx) in front of port 8000.
4. `docker compose up -d --build`, then run migrations inside the container.
5. Recommended: `BOT_MODE=webhook` with `WEBHOOK_URL=https://your-domain` (see below).

## 11. Deploying to Railway

The repo is Railway-ready (`railway.json` + Dockerfile build). One service runs everything:
the bot (polling), database migrations and the admin panel on Railway's `$PORT`.

1. In [Railway](https://railway.app): **New Project → Deploy from GitHub repo** → pick this repo.
2. Add plugins in the same project: **PostgreSQL** and **Redis** (canvas → Create).
3. In your service → **Variables**, Railway injects `DATABASE_URL` and `REDIS_URL`
   automatically (the app converts their format, including SSL, on its own). Add:

   ```
   BOT_TOKEN=...
   BOT_USERNAME=...
   ADMIN_ID=...
   PRIVATE_CHANNEL_ID=...
   PRIVATE_CHANNEL_INVITE_LINK=...
   PUBLIC_CHANNEL_ID=...            # optional
   PUBLIC_CHANNEL_LINK=...          # optional
   ADMIN_USERNAME=admin
   ADMIN_PASSWORD=<strong password>
   SECRET_KEY=<openssl rand -hex 32>
   ENVIRONMENT=production
   BOT_MODE=polling
   ```

4. Generate a public domain: **Settings → Networking → Generate Domain**. The admin panel
   is at `https://<your-domain>/admin`; `/health` is the health check.
5. Migrations run automatically on every deploy (`alembic upgrade head` is part of the
   start command in `railway.json`).

Webhook mode instead: after generating the domain set `BOT_MODE=webhook` and
`WEBHOOK_URL=https://<your-domain>` — the app registers the webhook on startup.

### Using Supabase as the database

You can host the Postgres database on [Supabase](https://supabase.com) (free tier works)
instead of the Railway PostgreSQL plugin — Redis still needs a separate provider
(Railway Redis or a free [Upstash](https://upstash.com) Redis).

1. Create a Supabase project.
2. Go to **Project Settings → Database → Connection string → Session pooler** (port 5432)
   and copy the URI.
3. Replace `[YOUR-PASSWORD]` with the database password and set it in Railway variables
   (or `.env`) as:

   ```
   DATABASE_URL=postgresql://postgres.xxxx:PASSWORD@aws-0-region.pooler.supabase.com:5432/postgres
   ```

   Both plain `postgresql://` and `postgresql+asyncpg://` forms are accepted; SSL is added
   automatically. PgBouncer-safe connection settings (disabled statement caching) are
   applied automatically for Supabase pooler hosts, including for Alembic migrations.

4. Recommended: use the **Session pooler** (5432) rather than the transaction pooler (6543)
   for the best compatibility.

## 12. Webhook configuration

Set in `.env`:

```env
BOT_MODE=webhook
WEBHOOK_URL=https://your-domain
WEBHOOK_SECRET=<random string>
```

Telegram will call `https://your-domain/webhook/<WEBHOOK_SECRET>`. The app registers the
webhook automatically on startup when `WEBHOOK_URL` is set. Business logic is identical in
polling and webhook modes (single dispatcher).

## 12. Bot admin commands

`/admin`, `/stats`, `/users`, `/tickets`, `/user <id>`, `/addpoints <id> <amount> [reason]`,
`/removepoints <id> <amount> [reason]`, `/broadcast` — available **only** to `ADMIN_ID`/`ADMIN_IDS`.
The web panel remains the primary management interface.

## 13. Typical admin workflow

1. Create content under **Content** (title, type, Telegram file ID or text, required points).
2. Create a button under **Menus** and link the content.
3. Enable it — users see the new button immediately, no redeploy.
4. Adjust texts/media anytime under **Settings** (welcome, How-to video, referral reward…).

## 14. Tests

```bash
pip install -r requirements.txt
python -m pytest tests -q
```

Covers referral safety (self/duplicate/one-time activation), points ledger consistency,
verification outcomes (member / non-member / API failure), content locking, support ticket
rules and admin panel auth/CSRF.

## 15. Troubleshooting

| Symptom | Fix |
|---|---|
| "Verification unavailable" for everyone | Bot lacks admin rights in the private channel, or `PRIVATE_CHANNEL_ID` is wrong. Check logs for `membership_check_failed`. |
| Join button missing | Set `PRIVATE_CHANNEL_INVITE_LINK` in `.env`. |
| Admin panel returns 500 on login | Set `ADMIN_PASSWORD` or `ADMIN_PASSWORD_HASH`. |
| Bot starts but no updates | `BOT_MODE=webhook` without a reachable `WEBHOOK_URL`; use polling behind a proxy-free setup to test. |
| Points look wrong | Every change is a row in `point_transactions`; audit in **Transactions**. |
| Media won't send | The Telegram `file_id` is invalid or from another bot — re-register it. |
| Redis errors at startup | Bot falls back to memory FSM; fix `REDIS_URL` when possible. |

Logs are structured (`asctime | level | logger | message`) and never contain tokens or passwords.

---

## Project structure

```
app/
├── bot/            # aiogram handlers, keyboards, states, filters, middlewares
├── database/       # models, repositories, session
├── services/       # business logic (referrals, verification, points, content, support, broadcast)
├── admin/          # FastAPI admin panel (auth, routes, templates, static)
├── core/           # config, logging, security
└── main.py         # entry point (polling / webhook / web)
alembic/            # migrations
tests/              # pytest suite
```

Handlers never touch the database directly: `handler → service → repository`.
