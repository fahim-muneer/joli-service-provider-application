# Financial Service API and event contracts

## Purpose

This document defines the boundary for extracting the existing financial endpoints while preserving the public URL shapes used by the React application. It is a contract target, not a claim that the endpoints are implemented in the new service yet.

## Public API routing target

All paths below are relative to `/api/v1`. Until cutover, the existing Core backend continues to serve them.

| Public path | Target owner |
| --- | --- |
| `payments/history/` | Financial |
| `payments/admin/` | Financial |
| `payments/admin/summary/` | Financial |
| `payments/<payment_id>/confirm-cash/` | Financial |
| `payments/<payment_id>/create-order/` | Financial |
| `payments/<payment_id>/verify/` | Financial |
| `payments/webhook/` | Financial (Razorpay signature, not user JWT) |
| `payments/invoices/<invoice_id>/balance/` | Financial |
| `payments/admin/<payment_id>/refunds/` | Financial |
| `payments/admin/policies/` and `payments/admin/policies/<id>/` | Financial |
| `payments/admin/refunds/<refund_id>/*` | Financial |
| `invoices/` and `invoices/<invoice_id>/` | Financial |
| `invoices/<invoice_id>/pdf/` | Financial |
| `commissions/admin/payouts/*` | Financial |
| `commissions/admin/payouts/eligible/` | Financial |
| `commissions/admin/rules/` | Financial |
| `commissions/provider/financial-overview/` | Financial |

Core retains authentication, locations, services, providers, bookings, notifications, users, reviews, and AI endpoints. Existing public paths should remain stable at the gateway so frontend changes are minimized.

## Identity and authorization

- Core remains the identity provider and issues access JWTs.
- Financial validates JWT signatures and expiry. During the HS256 transition, `CORE_JWT_SIGNING_KEY` must exactly match Core's effective SimpleJWT signing key. Do not use a placeholder in a deployed environment.
- Financial must authorize from verified JWT claims and trusted Core lookups, never from a request body's `user_id`, `role`, amount, or booking status.
- Customer payment and invoice reads must verify `customer_id` ownership.
- Provider earnings must verify `provider_id` ownership.
- Admin-only refund, cash confirmation, commission, and payout operations must require the admin role.
- Razorpay webhook authentication is HMAC signature verification against the raw request body and configured webhook secret. It is not exempted by a valid/invalid user JWT.
- Internal Core-to-Financial and Financial-to-Core calls use a separate service credential, TLS, strict timeouts, and allow-listed service identities. User JWTs are not substitutes for service credentials.

## Core-to-Financial requests

### Create booking payment plan

`POST /internal/v1/booking-payment-plans/`

Core sends an authenticated server-to-server request after the booking has been persisted:

```json
{
  "booking_id": 123,
  "customer_id": 45,
  "service_id": 9,
  "currency": "INR",
  "estimated_amount": "500.00",
  "payment_mode": "online",
  "idempotency_key": "booking:123:payment-plan:v1"
}
```

Financial resolves the applicable active policy and persists an immutable plan snapshot. A repeated idempotency key with the same payload returns the original result; reuse with a different payload returns a conflict. The caller must not supply policy-derived advance amounts as authoritative.

### Completion approved

`POST /internal/v1/bookings/<booking_id>/completion-approved/`

Core sends the trusted completion-report snapshot after an admin approves it. Required data includes booking/customer/provider/service identifiers, currency, approved subtotal, discount, tax, final service description, report ID, approving admin ID, and an event/idempotency key. Financial creates the invoice and earning atomically and idempotently. Core completes its booking workflow only according to an explicitly agreed success/failure contract; distributed transactions are not assumed.

## Financial-to-Core validation

Financial calls Core over the internal API to retrieve authoritative booking context before creating a payment or invoice operation. The response must include booking ID, customer ID, provider ID when assigned, service ID, currency, booking status, and the minimal customer/provider snapshot fields required for invoice issuance. Core enforces that the requesting financial operation is valid for the booking state.

No service directly imports the other's Django models or connects to the other's database.

## Event envelope

Every event uses this versioned envelope:

```json
{
  "event_id": "UUID",
  "event_type": "booking.completion_approved",
  "schema_version": 1,
  "occurred_at": "2027-01-02T12:00:00Z",
  "producer": "core",
  "correlation_id": "request-or-workflow-id",
  "aggregate_type": "booking",
  "aggregate_id": "123",
  "data": {}
}
```

Initial events:

| Event | Producer | Consumer | Purpose |
| --- | --- | --- | --- |
| `booking.created` | Core | Financial | Establish payment plan / booking reference |
| `booking.cancelled` | Core | Financial | Re-evaluate allowed payment/refund workflow |
| `booking.completion_approved` | Core | Financial | Issue invoice and provider earning |
| `payment.captured` | Financial | Core | Notify booking workflow and trigger notifications |
| `payment.refunded` | Financial | Core | Publish refund result for customer/admin views |
| `invoice.issued` | Financial | Core | Make invoice issuance visible to booking workflow |
| `provider.payout_confirmed` | Financial | Core | Notify provider/admin views |

Events are at-least-once. Consumers must store processed event IDs and be idempotent. Use a transactional outbox written in the same database transaction as the state change; do not rely on an in-process callback as durable delivery. Retries use bounded backoff and dead-letter/manual-replay handling.

## Financial invariants that must survive extraction

1. Payment amount and currency come from trusted persisted booking/payment-plan data, not the browser.
2. Razorpay order creation is idempotent and payment attempts are retained.
3. Razorpay signatures are verified server-side; webhook event IDs are unique and duplicate deliveries are harmless.
4. Unknown gateway orders are ignored safely; amount/currency mismatches are rejected and surfaced.
5. Cash payment is not captured until an authorized admin confirms receipt, with confirmer and timestamp recorded.
6. Refund amount is positive, allocated service/tax amounts reconcile to total, and successful refunds are idempotent.
7. Invoice is unique per booking; issued invoice snapshots remain historically stable.
8. Invoice totals reconcile: approved service amount = subtotal - discount; total = approved service amount + tax.
9. Provider commission is calculated from the service amount excluding tax and after applicable service refunds.
10. Provider payout allocations, recoveries, and balance-ledger transactions are immutable/auditable and cannot overpay an earning.

## Data migration and cutover

1. Freeze schema changes on the migration branch while mapping source migrations and tables.
2. Provision a separate Financial PostgreSQL database and credentials.
3. Create target tables and migrations without changing production routing.
4. Take a consistent source snapshot; export all financial rows including primary keys, timestamps, JSON payloads, gateway IDs, and relationships.
5. Import in dependency order: policies/rules, payment plans, payments, attempts, refunds, webhook events, invoices/items, earnings, payouts/items/recoveries, balance ledger.
6. Preserve primary keys initially to retain existing API references and relationships. Set each target sequence to max(id)+1 after import.
7. Verify row counts, unique gateway IDs, foreign identifier references, invoice totals, payment/refund totals, earning/payout/recovery balances, and webhook event uniqueness.
8. Run a read-only shadow comparison against production before enabling any writes to the new service.
9. Use a controlled write cutover with a defined maintenance/dual-write strategy. Never dual-write non-idempotent gateway actions without a durable idempotency design.
10. Keep the old financial tables intact and read-only through the rollback window. Revert gateway routing and write ownership if reconciliation or smoke tests fail.

## Deployment readiness gates

- Financial Service has its own database and migrations.
- Core JWT verification and role/object authorization tests pass.
- Internal service credentials, timeouts, retry policies, and health checks are configured.
- Razorpay test-mode order, verify, webhook, duplicate webhook, refund, and cash confirmation tests pass.
- Invoice PDF and invoice balance tests pass.
- Commission, payout, recovery, and ledger reconciliation tests pass.
- Frontend smoke tests pass through the gateway.
- Production data reconciliation and rollback have been rehearsed.

Until every gate passes, the existing backend remains the active owner of all financial operations.
