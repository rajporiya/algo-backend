# Frontend API Migration Prompt

Copy the prompt below into the frontend coding agent:

---

Update the frontend to use the backend's clean, unversioned REST API paths. Do
not add `/api`, `/api/v1`, `/api/v2`, or any other global API prefix.

## Backend base URL

Use the existing environment-variable and API-client conventions in this
frontend. The base URL should point to the backend origin only, for example:

```text
http://localhost:8000
```

Construct requests with the paths below directly. Do not duplicate the base
URL or add a path prefix in individual services.

## Implemented endpoints

| Purpose | Method and path | Request | Success |
| --- | --- | --- | --- |
| Register | `POST /auth/register` | `{ "email", "full_name", "password" }` | `201`; public user profile |
| Log in | `POST /auth/login` | `{ "email", "password" }` | `200`; token pair |
| Refresh tokens | `POST /auth/refresh` | `{ "refresh_token" }` | `200`; rotated token pair |
| Log out | `POST /auth/logout` | `{ "refresh_token" }` | `204`; empty response body |
| Current user | `GET /auth/me` | Bearer access token | `200`; public user profile |
| Health | `GET /health` | None | `200` |
| Readiness | `GET /ready` | None | `200` |

Registration validation: `full_name` must be 2-255 characters and `password`
must be 12-128 characters. Email must be valid.

Token response:

```json
{
  "access_token": "...",
  "refresh_token": "...",
  "token_type": "bearer"
}
```

The current-user and registration response contains `id`, `email`, `full_name`,
`is_active`, `is_blocked`, and `roles`. Never expect or display password hashes
or other credentials.

## Authentication client behavior

- Send protected requests with `Authorization: Bearer <access_token>`.
- Use one shared API client/interceptor rather than adding auth headers in
  individual screens.
- On an expired access token, refresh through `POST /auth/refresh`, replace
  both stored tokens, and retry the original request at most once.
- Prevent concurrent requests from starting multiple refresh operations.
- If refresh fails, clear the session and return the user to the login flow.
- Do not attempt to parse JSON from the `204` logout response.
- Follow the frontend's existing secure token-storage approach; do not put
  credentials in source code or logs.

## Error handling

Use HTTP status codes rather than assuming failed operations return `200`.
The current backend uses FastAPI's default error shape (`detail`), including
validation errors; do not assume a custom `{ "success": false, ... }` envelope.
Handle at least `401` (invalid/expired authentication), `403` (account or
permission restriction), `409` (duplicate registration), and `422` (invalid
input). Show safe, user-friendly messages and do not display raw internal
errors.

## Scope and implementation steps

1. Inspect the frontend's API client, auth store/context, route guards, tests,
   mocks, and environment configuration before editing.
2. Update every existing authentication and health request to the paths above.
3. Remove any `/api`, `/api/v1`, or other global prefix from URL construction,
   tests, mocks, and frontend documentation.
4. Keep base URL configuration centralized and preserve the current app's
   framework, state-management, and styling conventions.
5. Update or add focused tests for clean request paths, bearer headers, token
   refresh, logout's empty response, and authentication failures.
6. Do not invent frontend integrations for endpoints the backend has not
   implemented.

The backend currently does **not** implement user-list/management, roles,
sub-admin, broker, instrument, strategy, order, trade, position, portfolio,
risk, dashboard, report, notification, or settings endpoints. Do not wire
screens to these paths as if they were live APIs; leave them on their existing
mock/data-provider behavior or clearly mark them as unavailable until the
backend provides those routes.

At completion, list the frontend files changed, describe the API-client/auth
behavior changes, and report the tests run and their results.

---
