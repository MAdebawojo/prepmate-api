# PrepMate API

PrepMate API is a FastAPI backend. It uses PostgreSQL through SQLAlchemy's async
driver and Alembic for database migrations.

## Getting started

### Requirements

- Python 3.12 or newer
- [uv](https://docs.astral.sh/uv/)
- A reachable PostgreSQL database

### 1. Install dependencies

From the repository root, run:

```bash
uv sync
```

### 2. Configure environment variables

Create a local `.env` file from the example:

```bash
cp .env.example .env
```

Edit `.env` and set the required values:

| Variable | Required | Description |
| --- | --- | --- |
| `DATABASE_URL` | Yes | PostgreSQL connection URL using the `postgresql+asyncpg` driver, for example `postgresql+asyncpg://USER:PASSWORD@HOST:5432/DATABASE`. |
| `JWT_SECRET` | Yes | Secret used to sign authentication tokens. Use a private, sufficiently random value. |
| `FRONTEND_URL` | Yes | Frontend base URL used when creating email-verification links. |
| `DATABASE_CA_CERT_PATH` | No | Path to a database CA certificate when SSL certificate verification is required. Leave blank if it is not needed. |
| `ENVIRONMENT` | No | Environment name; defaults to `development`. |
| `ACCESS_TOKEN_MINUTES` | No | Access-token lifetime in minutes; defaults to `60`. |
| `VERIFICATION_TOKEN_MINUTES` | No | Email-verification token lifetime in minutes; defaults to `1440`. |
| `LOG_LEVEL` | No | Logging level; defaults to `INFO`. |
| `LLM_PROVIDER` | Yes | Primary model provider: `gemini`, `groq`, or `stub`. |
| `LLM_API_KEY` | Yes | API key for the primary provider. |
| `LLM_MODEL` | Yes | Model name for the primary provider. |
| `LLM_FALLBACK_PROVIDER` | No | Optional fallback provider, such as `groq`; used after the primary returns HTTP 429. |
| `LLM_FALLBACK_API_KEY` | No | API key for the fallback provider. Configure with both other `LLM_FALLBACK_*` values. |
| `LLM_FALLBACK_MODEL` | No | Model name for the fallback provider. Configure with both other `LLM_FALLBACK_*` values. |

Keep `.env` private; it is ignored by Git. Do not commit credentials or secrets.
For example, set `LLM_PROVIDER=gemini` with Gemini credentials for the primary,
then set all three `LLM_FALLBACK_*` variables to Groq credentials and model for
rate-limit failover. The primary retries transient errors before handing an
HTTP 429 to the fallback. Other provider errors are not automatically switched
over.

### 3. Apply database migrations

Make sure the database is running and accessible using `DATABASE_URL`, then run:

```bash
uv run alembic upgrade head
```

### 4. Start the development server

```bash
uv run fastapi dev app/main.py
```

By default, the API is available at <http://127.0.0.1:8000>. FastAPI's
interactive API documentation is at <http://127.0.0.1:8000/docs>.

The `/health` endpoint checks database connectivity, so it requires a working
database connection.

## Resume analysis

After uploading a resume and waiting for structuring to complete, start an
analysis with a verified account:

```http
POST /api/v1/applications/{application_id}/analyses
Content-Type: application/json

{"resume_id": "<resume UUID>"}
```

The request returns `202 Accepted` with the analysis run id. Poll
`GET /api/v1/analyses/{analysis_id}` every two or three seconds to read its
status and progress stage. A completed run includes its score, summary, and
report. `GET /api/v1/applications/{application_id}/analyses` lists run history,
and `GET /api/v1/analyses/{analysis_id}/findings` returns ordered findings and
their clarification questions.

## Project structure

```text
.
├── alembic/
│   ├── versions/          # Database migration revisions
│   ├── env.py             # Alembic environment and database configuration
│   └── script.py.mako     # Migration revision template
├── app/
│   ├── ai/                # AI-related functionality
│   ├── api/               # HTTP routers and endpoint definitions
│   ├── certs/             # Database CA certificate
│   ├── core/              # Configuration, dependencies, errors, security
│   ├── db/
│   │   ├── models/        # SQLAlchemy database models
│   │   ├── base.py        # SQLAlchemy declarative base
│   │   └── session.py     # Async database engine and session dependency
│   ├── schemas/           # Pydantic request and response schemas
│   ├── services/          # Business logic used by API routes
│   └── main.py            # FastAPI application and router registration
├── .env.example           # Environment variable template
├── alembic.ini            # Alembic configuration
├── pyproject.toml         # Python project metadata and dependencies
└── uv.lock                # Locked dependency versions
```

## Useful commands

```bash
uv run alembic upgrade head       # Apply database migrations
uv run alembic revision --autogenerate -m "describe change"
uv run fastapi dev app/main.py    # Start the development server
```
