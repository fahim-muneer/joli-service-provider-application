# Joli two-service migration plan

## Status

This document records the target architecture and safe migration sequence. The current `backend/` is still the existing modular Django monolith. Do not deploy a second service or change production routing until the extraction phases and integration tests are complete.

## Target architecture

Joli will have two independently deployable Django REST services:

1. **Core Service** — owns users, authentication, providers, services, locations, bookings, reviews, notifications, and the AI booking assistant.
2. **Financial Service** — owns payment policies and plans, payments, payment attempts, refunds, Razorpay webhook events, invoices, invoice items, commission rules, provider earnings, payouts, payout recovery, and provider balance ledger.

The React/Vite frontend remains a separate application. Nginx can be introduced as the public API gateway after both services are ready.

## Data ownership

The target state is one PostgreSQL database per service, with each service exclusively owning its tables. A service must not query or write another service's database tables.

- Core Service owns customer, provider, service, location, and booking records.
- Financial Service stores financial records and references Core entities using stable external identifiers (for example, booking ID, customer ID, provider ID, and service ID), not cross-database foreign keys.
- Financial Service obtains authoritative booking/customer/provider context from authenticated Core Service APIs when required.
- Do not copy the Core user table into the Financial Service or treat a client-supplied amount, role, or booking status as authoritative.

A transitional shared-database deployment may be used only during migration if required, but it is not the final architecture. Database ownership and write paths must be explicit before any table is moved.

## Important coupling discovered in the current code

The financial apps are not isolated folders today:

- `bookings/services.py` imports commission rules and provider earnings, invoice models, payment models, payment reconciliation, and payment-plan creation.
- `payments/services.py` imports Booking, ProviderEarning, Invoice, and Notification models/services.
- `payments/reconciliation.py` updates both Invoice and ProviderEarning records.
- `commissions/services.py` imports Refund and ProviderProfile models.
- Financial Django models currently use cross-app foreign keys to bookings, users, providers, services, invoices, and payments.

Consequently, moving `payments/`, `invoices/`, and `commissions/` directories alone would not create working microservices. It would break Django model loading, migrations, booking completion, payment reconciliation, refunds, and payout workflows.

## Service communication

Use authenticated REST calls for request/response operations:

- Core -> Financial: create a booking payment plan; request invoice/earning creation after an approved completion report.
- Financial -> Core: validate booking ownership, booking state, service/provider identity, and retrieve trusted booking context.
- Frontend -> Financial: payment history, Razorpay order creation/verification, invoices, refunds/admin financial actions, and provider earnings/payout views.

Use asynchronous events for non-blocking side effects. Initially, a transactional outbox in the publishing service and an idempotent event consumer are preferred over introducing Kafka. RabbitMQ can be added when operationally justified.

Initial event contracts:
- `booking.created`
- `booking.cancelled`
- `booking.completion_approved`
- `payment.captured`
- `payment.refunded`
- `invoice.issued`
- `provider.payout_confirmed`

Events must have unique IDs, schema versions, timestamps, and idempotent consumers. Payment and booking state changes must not depend on a best-effort notification event.

## Authentication and trust

- Keep customer/provider/admin login and JWT issuance in Core Service initially.
- Financial Service must validate JWTs using the same signing configuration or a dedicated trusted token-validation mechanism; never trust user IDs or roles supplied only in request bodies.
- Use a separate internal service credential for Core-to-Financial and Financial-to-Core calls.
- Keep Razorpay secrets only in Financial Service.
- Apply role and object-level permissions in Financial Service as well as in Core Service.

## Migration sequence

### Phase 0 — establish contracts and baseline
- Preserve the existing monolith and its API paths.
- Record the existing schema, migrations, tests, environment variables, and production deployment settings.
- Define API and event contracts before moving financial writes.
- Add contract tests for booking/payment/invoice/refund/payout workflows.

### Phase 1 — create the Financial Service runtime
- Add a separate Django project, settings, health endpoint, dependency manifest, Dockerfiles, and local Compose configuration. The runtime scaffold and local Compose files are now present; financial domain models and APIs remain pending. See [local two-service development](./local-two-service-development.md) and [financial API/event contracts](./financial-service-api-contract.md).
- Keep the existing backend as Core Service for now.
- Do not switch production traffic yet.

### Phase 2 — extract financial data and models
- Create Financial Service-owned models and migrations.
- Replace cross-service foreign keys with external IDs and validated API lookups.
- Plan a controlled data migration with reconciliation checks and rollback.
- Do not delete or disable old financial tables until migrated records and totals reconcile.

### Phase 3 — extract financial business workflows
- Move payment, Razorpay, refund, invoice, commission, earnings, and payout logic.
- Replace direct Django model imports across the service boundary with typed HTTP clients and versioned contracts.
- Implement idempotency, retries, timeouts, outbox/inbox processing, and failure recovery.

### Phase 4 — frontend and gateway integration
- Route financial API paths to Financial Service and all other API paths to Core Service.
- Preserve existing frontend API paths where possible to minimize UI changes.
- Configure CORS, JWT validation, webhook URL, PDF/media handling, and service health checks.

### Phase 5 — verify and cut over
- Run all existing backend and frontend tests plus cross-service contract and end-to-end tests.
- Verify Razorpay signatures/webhooks, duplicate webhook delivery, cash confirmation, partial/full refunds, invoice balances, commission calculations, and payout recovery.
- Reconcile record counts and financial totals between old and new storage.
- Cut over gradually with a rollback plan. Do not remove the monolith's financial code until production verification is complete.

## Deployment target

- Core Service: independent Django/Gunicorn deployment.
- Financial Service: independent Django/Gunicorn deployment.
- PostgreSQL: separate Core and Financial databases with separate credentials.
- Frontend: existing Cloudflare Pages deployment.
- Gateway: Nginx or a managed gateway when the host supports the required routing.
- Local development: Docker Compose to run both services and their databases.

Do not assume the current Render/Neon deployment can host the target topology without checking service limits, region placement, persistent storage, and database connection limits.

## Completion criteria

The migration is complete only when:

- Both Django services start and pass health checks independently.
- Each service owns and accesses only its own database tables.
- No direct cross-service Django model imports or cross-database foreign keys remain.
- All public API paths are routed to the correct service.
- Booking, payment, refund, invoice, commission, earnings, and payout workflows pass end-to-end tests.
- Production data has been migrated and reconciled.
- Deployment and rollback instructions are documented.
