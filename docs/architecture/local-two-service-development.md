# Local two-service development

This Compose setup is an isolated development scaffold for the Joli Core and Financial Django projects. It is not a production deployment manifest and does not route the React frontend through a gateway yet.

## Prerequisites

- Docker Engine
- Docker Compose v2 plugin
- Git checkout on `architecture/two-service-migration`

## Start

From the repository root, set three local-only secrets in the shell:

```bash
export JOLI_SECRET_KEY="$(python -c 'import secrets; print(secrets.token_urlsafe(64))')"
export JOLI_FINANCIAL_SECRET_KEY="$(python -c 'import secrets; print(secrets.token_urlsafe(64))')"
export JOLI_DB_PASSWORD="$(python -c 'import secrets; print(secrets.token_urlsafe(32))')"
docker compose config
docker compose up --build -d
```

Do not commit these values. Financial Service's `CORE_JWT_SIGNING_KEY` is configured to use the same local secret as Core because the current Core JWT configuration uses Django's `SECRET_KEY` for HS256 signing. Production should move to asymmetric signing/verification and use a dedicated key pair.

## Run migrations

The services have separate PostgreSQL containers and separate databases:

```bash
docker compose exec core-service python manage.py migrate
docker compose exec financial-service python manage.py migrate
```

At this stage Financial Service has only its Django runtime and health app; its financial domain models and migrations are still to be extracted.

## Verify

```bash
curl -i http://127.0.0.1:8000/api/v1/
curl -i http://127.0.0.1:8001/health/live/
curl -i http://127.0.0.1:8001/health/ready/
docker compose ps
```

The Core root API path may return 404 because the application does not define a root endpoint; use a known Core API endpoint to verify Core after applying migrations. Financial liveness should return 200. Financial readiness should return 200 once its database is reachable.

## Stop

```bash
docker compose down
```

To remove local databases and all their data as well:

```bash
docker compose down -v
```

**Warning:** `down -v` permanently deletes the local Compose database volumes. Never use it against production resources.

## Current limitations

- No gateway / reverse proxy is included yet.
- Core's existing financial apps are still installed and continue to own the live financial workflows.
- Financial Service has no payment, invoice, commission, or payout APIs yet.
- There is no cross-service HTTP client, transactional outbox/inbox, or data migration command yet.
- Do not point the production frontend or Razorpay webhook at Financial Service.
