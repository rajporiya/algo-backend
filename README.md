# Algorithmic Trading Platform Backend

This repository contains the first implemented phase of a modular FastAPI and PostgreSQL
algorithmic trading platform.

## Implemented

- FastAPI application with clean, unversioned API routes
- SQLAlchemy 2.0 database setup
- Alembic migration for authentication tables
- Normal, sub-admin, and super-admin role models
- Argon2id password hashing
- Access and rotating refresh JWT tokens
- User registration, login, refresh, logout, and current-user endpoints
- Protected role dependency
- Health and readiness endpoints
- Docker and Docker Compose setup

## Local Setup

1. Copy `.env.example` to `.env` and replace all secrets.
   Keep the local `DATABASE_URL` host as `localhost`; `DATABASE_URL_DOCKER`
   must use the Compose service host `postgres`. If a password contains URL
   reserved characters, percent-encode it in both database URLs.
2. Start PostgreSQL:

   ```powers
   docker compose up -d postgres
   ```

3. Install dependencies:

   ```powers
   pip install -r requirements.txt
   ```

4. Run migrations:

   ```powers
   alembic upgrade head
   ```

5. Start the API:

   ```powers
   uvicorn app.main:app --reload
   ```

For the full containerized stack, run `docker compose up --build` after
configuring `.env`. The role-seeding migration creates the core roles and
assigns the normal-user role to existing users who have no role.

## Development Checks

Install the development tools and enable the local Git hooks:

```powershell
pip install -r requirements-dev.txt
pre-commit install
```

The pre-commit hook runs Ruff linting, Ruff formatting, and the pytest suite.
Local tests use a temporary SQLite database and do not modify the project
`test.db`. Set `TEST_DATABASE_URL` to run the suite against PostgreSQL; CI does
this and also checks migrations and concurrent token refresh. Run the checks
manually with:

```powershell
pre-commit run --all-files
```

## API

- Swagger UI: `http://localhost:8000/docs`
- Health: `GET /health`
- Readiness: `GET /ready`
- Authentication: `/auth/*`

## Remaining Work

The broker adapters, strategy engine, backtesting, live execution, risk system,
administration APIs, PostgreSQL job queue, notifications, audit logs, and comprehensive
tests are not yet implemented. Live trading must remain disabled until broker
sandbox testing and reconciliation controls are completed.

## Broker Connection and Copy Trading

- `POST /brokers/accounts` connects a client's broker account (credentials are stored
  encrypted). `GET /brokers/supported` lists brokers and the credentials each needs.
- Adapters live in `app/brokers/` (Angel One, Dhan, and a paper simulator). To add a
  broker, subclass `BaseBroker` and register it in `app/brokers/registry.py`.
- An admin creates a strategy, clients subscribe with a quantity multiplier, and
  `POST /strategies/{id}/signals` copies the trade to every subscribed client.
- Accounts default to `paper` mode. Real orders are refused unless
  `LIVE_TRADING_ENABLED=true`. Set `CREDENTIAL_ENCRYPTION_KEY` to a Fernet key:
  `python -c "from cryptography.fernet import Fernet; print(Fernet.generate_key().decode())"`
- Install real broker SDKs with `pip install -r requirements-brokers.txt`, then run
  `alembic upgrade head`.
- The Angel One and Dhan adapters are not yet tested against real broker accounts.
  Test with a tiny order before enabling live trading.

### Zerodha daily login

Zerodha cannot be logged in by the server alone. A client with a live Zerodha account
clicks **Login to Zerodha** on the Brokers page, logs in on Zerodha's site, and is sent
back to the frontend page `/user/zerodha-callback`, which finishes the login. The login
lasts until early next morning, so each client repeats this every trading day. Until they
do, that client's orders fail with "Zerodha login required". Set the redirect URL in the
Kite Connect app to `https://<your-frontend>/user/zerodha-callback`.
