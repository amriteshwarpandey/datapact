# DataPact

People decide which app may use which part of their data, for what, and for how long. They can end it at any time, and they can see every use.

![The consent page: a pact is one sentence](docs/consent.png)

![The pacts of one person](docs/pacts.png)

## Try it

### With Docker

```
docker compose up --build -d
docker compose exec api python -m app.seed
```

Open http://localhost:3000. The API documentation is at http://localhost:8000/docs.

### Without Docker

You need [uv](https://docs.astral.sh/uv/) and Node.js 22. SQLite and threads stand in for PostgreSQL, Redis and the workers.

```
cd backend
uv sync
uv run alembic upgrade head
uv run python -m app.seed
uv run uvicorn app.main:app
```

In a second terminal:

```
cd frontend
npm ci
npm run dev
```

### Demo accounts

| Email | Role |
|---|---|
| rahul@example.com | a person with data and pacts |
| developer@example.com | owns the demo apps |
| admin@example.com | checks apps and sets rules |
| auditor@example.com | may check records, but sees no data |

The password is `demo-password`. The seed script refuses to run with `ENVIRONMENT=production`.

### Use it from another app

Stride Health is a pretend app in `examples/`. In Docker it already runs at http://localhost:9100. Without Docker:

```
cd backend
uv run uvicorn --app-dir ../examples demo_app:app --port 9100
```

Connect it, choose what it may see, then end the pact and press "Read again". The next request is refused.

## How it works

```mermaid
flowchart LR
    app([Third-party app]) -- OAuth 2.0 with PKCE --> api[FastAPI]
    app -- data request --> api
    person([Person]) --> web[Next.js] --> api
    api --> policy[Consent and policy check]
    policy --> vault[Encrypted vault]
    policy --> audit[Activity record]
    vault --> db[(PostgreSQL)]
    audit --> db
    api -- pact ended --> redis[(Redis)] --> worker[Celery worker]
    worker -- signed webhook --> app
```

**Consent down to single fields.** An app asks for data and a purpose. The person picks fields, an end date, a number of looks per day and hours of the day. The app receives those fields and nothing else.

**Ending a pact works at once.** Each data request checks the pact in the database, not only the token. Reading and ending take the same lock, so after an ending was confirmed, no later read can succeed. A test with real parallel requests covers this on PostgreSQL.

**Rules can only refuse.** Administrators can add rules such as "only checked apps may read documents". The rule engine has no way to allow something, because that would go around consent. Administrators cannot read anybody's data.

**One key per person.** Data is encrypted with AES-256-GCM under a key of its own per person, and that key is wrapped by a master key. Deleting the vault deletes the key.

**A record that shows tampering.** Each entry carries a fingerprint of the entry before it. Changing, removing or cutting off entries breaks the chain, and the person can check it with one button.

More about the choices is in [docs/decisions.md](docs/decisions.md).

## Tests

```
cd backend
uv run pytest
uv run ruff check .
```

48 tests run against a real, migrated database. CI runs them twice, on SQLite without Redis and on PostgreSQL with Redis, then builds the web app and starts the whole system with Docker Compose.

## Limits

- The record shows tampering by someone who edits the table. Someone who can change the whole database could rebuild the chain. Storing the newest fingerprint in another system would close that gap.
- Older database backups still hold the data and key of a person who deleted their vault, until the backups expire.
- The master key comes from an environment variable. A real service should keep it in a key management service.
- This is a technical project, not legal advice. It does not make anybody compliant with the DPDP Act or the GDPR by itself.

## Layout

| Folder | Content |
|---|---|
| `backend/app/policy.py` | the decision about one access, without any web code |
| `backend/app/consent.py` | granting, using and ending a pact |
| `backend/app/vault.py`, `audit.py` | encryption and the activity record |
| `backend/app/api` | the HTTP API, version 1, and the OAuth endpoints |
| `examples` | the pretend app |
| `frontend` | the web app |

The code in `backend/app/core` (settings, database, sessions, cache, tasks, live updates, errors, logs) is small and knows nothing about this project.
