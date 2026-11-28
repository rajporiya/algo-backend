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

5. Seed roles:

   ```powers
   python scripts/seed_roles.py
   ```

6. Start the API:

   ```powers
   uvicorn app.main:app --reload
   ```

## Development Checks

Install the development tools and enable the local Git hooks:

```powershell
pip install -r requirements-dev.txt
pre-commit install
```

The pre-commit hook runs Ruff linting, Ruff formatting, and the pytest suite.
Tests use a temporary SQLite database and do not modify the project `test.db`.
Run the same checks manually with:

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
