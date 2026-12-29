# Joli Financial Service

A separately deployable Django REST service being introduced as part of the two-service migration.

## Current status

**Bootstrap only — financial domain extraction is not complete.** This project currently provides isolated Django settings, PostgreSQL configuration, container setup, and liveness/readiness endpoints. It does not yet own or serve payment, invoice, refund, commission, earnings, or payout business APIs. Those workflows remain in the existing `backend/` application until their data ownership and cross-service contracts are migrated and tested.

Do not route production financial traffic here yet.

## Planned ownership

- Payment policies and booking payment-plan snapshots
- Payments, payment attempts, Razorpay webhook events, and refunds
- Invoices and invoice items
- Commission rules and provider earnings
- Provider payouts, payout recovery, and provider balance ledger

The Financial Service will own its PostgreSQL tables. Core entities such as bookings, users, providers, and services will be referenced by stable identifiers and validated through authenticated Core Service APIs; cross-database foreign keys are not part of the target design.

## Local setup

From the repository root:

```bash
cd financial-service
python -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
cp .env.example .env
```

Create a dedicated PostgreSQL database and configure `financial-service/.env`. Then run:

```bash
python manage.py check
python manage.py migrate
python manage.py runserver 127.0.0.1:8001
```

Health endpoints:

- `GET /health/live/` — process liveness
- `GET /health/ready/` — database readiness

The readiness endpoint requires a reachable PostgreSQL database.

## Production configuration

Set secrets through the hosting provider, never in Git. Configure a dedicated database and credentials, restrict `ALLOWED_HOSTS`, set explicit CORS origins, and use HTTPS. The Razorpay environment variables are placeholders for the later extraction; do not configure a live webhook to this service until the payment endpoints have been migrated and tested.

## Migration safety

The existing Core backend remains the production-compatible application during extraction. Do not remove its financial apps or change frontend API routing until the financial data migration, contract tests, and end-to-end financial workflow tests pass.
