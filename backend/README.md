# Joli Backend API

The Joli backend powers the service-booking platform. It exposes a versioned REST API for customer accounts, authentication, service discovery, provider management, bookings, notifications, payments, invoices, commissions, reviews, and the AI booking assistant.

The backend is implemented as a **Django modular monolith** using **Django REST Framework** and **PostgreSQL**. Each business domain is separated into a Django app while sharing one deployment and database.

## Contents

- [Responsibilities](#responsibilities)
- [Technology stack](#technology-stack)
- [Architecture](#architecture)
- [Project structure](#project-structure)
- [Requirements](#requirements)
- [Local setup](#local-setup)
- [Environment configuration](#environment-configuration)
- [Database and migrations](#database-and-migrations)
- [Domain modules](#domain-modules)
- [API routing](#api-routing)
- [Authentication and authorization](#authentication-and-authorization)
- [Booking lifecycle](#booking-lifecycle)
- [Payments and invoices](#payments-and-invoices)
- [Notifications](#notifications)
- [AI booking assistant](#ai-booking-assistant)
- [File and document handling](#file-and-document-handling)
- [Testing](#testing)
- [Production deployment](#production-deployment)
- [Security and operational guidance](#security-and-operational-guidance)
- [Troubleshooting](#troubleshooting)

## Responsibilities

The backend is the authoritative layer for all application data and business rules. It is responsible for:

- Validating and persisting customer, provider, service, location, and booking data.
- Enforcing authentication, role-based access, and object-level permissions.
- Managing booking state transitions and provider/customer workflows.
- Calculating and recording payment plans, payment attempts, refunds, invoices, and commissions.
- Processing Razorpay verification and webhook events safely.
- Creating and delivering application notifications.
- Serving authorized access to uploaded documents.
- Calling an OpenAI-compatible model provider for AI-assisted service discovery and booking preparation.

The React frontend is a separate application. It must not be treated as a trusted source for permissions, totals, payment state, or workflow transitions.

## Technology stack

| Area | Technology |
|---|---|
| Language | Python |
| Web framework | Django 6.1.3 |
| REST API | Django REST Framework 3.18.3 |
| Database | PostgreSQL |
| Database driver | psycopg 3 |
| Authentication | djangorestframework-simplejwt |
| CORS | django-cors-headers |
| Payments | Razorpay Python SDK |
| AI integration | OpenAI Python SDK with configurable OpenAI-compatible endpoint |
| WSGI server | Gunicorn |
| PDF generation | ReportLab |
| Configuration | python-dotenv |

Pinned Python dependencies are listed in \`requirements.txt\`. Use the versions in that file when setting up or deploying the application.

## Architecture

Joli uses a modular-monolith architecture:

- One Django project and API process.
- Multiple Django apps, each responsible for a business domain.
- A shared PostgreSQL database.
- Domain services and model constraints to protect important business operations.
- REST endpoints consumed by the React frontend and administrative interfaces.

A typical request follows this path:

1. A client sends an HTTP request to \`/api/v1/...\`.
2. Django middleware processes the request.
3. URL routing selects the relevant domain app.
4. DRF authentication and permission checks identify the caller and verify access.
5. A serializer validates and transforms request data.
6. A view delegates business operations to domain logic/services.
7. Django ORM reads or writes PostgreSQL records.
8. The API returns a structured response and appropriate HTTP status.

For operations involving money or multiple related records, keep the workflow inside backend services and database transactions. Use database constraints and idempotency protections where appropriate; do not rely only on frontend validation.

## Project structure

\`\`\`text
backend/
├── apps/
│   ├── ai_assistant/       # AI-assisted service discovery and booking preparation
│   ├── authentication/     # Authentication endpoints and token/session flows
│   ├── bookings/           # Booking records and booking lifecycle
│   ├── commissions/        # Platform commission rules and records
│   ├── invoices/           # Customer invoice access and invoice data
│   ├── locations/          # Supported cities, areas, and location data
│   ├── notifications/     # In-app notification records and endpoints
│   ├── payments/           # Payment plans, attempts, gateway and refund workflows
│   ├── providers/          # Provider profiles, onboarding and administration
│   ├── reviews/            # Customer reviews and visibility rules
│   ├── services/           # Service catalogue and service data
│   └── users/              # Custom user model and user-related operations
├── common/                 # Shared backend helpers
├── config/
│   ├── settings/           # Environment-specific Django settings
│   ├── urls.py             # Root API URL routing
│   ├── asgi.py             # ASGI entry point
│   └── wsgi.py             # WSGI entry point
├── media/                  # Public uploaded media (local development)
├── private_media/          # Private documents; do not expose directly
├── .env.example            # Environment variable template
├── manage.py               # Django management entry point
└── requirements.txt        # Pinned Python dependencies
\`\`\`

Most domain apps follow Django conventions and may contain models, serializers, views, URLs, permissions, services, migrations, admin configuration, and tests. Refer to the relevant app directory for the definitive implementation.

## Requirements

- Python version compatible with the pinned dependencies (the project has been developed with Python 3.13).
- PostgreSQL server.
- pip and Python virtual environment support.
- Git.
- Optional external credentials for email delivery, Razorpay, and the AI provider.

Verify local installations:

\`\`\`bash
python --version
psql --version
\`\`\`

## Local setup

Commands below assume the repository is checked out locally and PostgreSQL is installed.

### 1. Create and activate a virtual environment

From the repository root:

\`\`\`bash
cd backend
python -m venv venv
source venv/bin/activate
\`\`\`

On Windows PowerShell, activate with:

\`\`\`powershell
.\\venv\\Scripts\\Activate.ps1
\`\`\`

### 2. Install dependencies

\`\`\`bash
python -m pip install --upgrade pip
pip install -r requirements.txt
\`\`\`

### 3. Create a PostgreSQL database and user

Connect to PostgreSQL as an administrative user and create a dedicated application role and database. Example:

\`\`\`sql
CREATE USER joli_user WITH PASSWORD 'replace-with-a-strong-password';
CREATE DATABASE joli_db OWNER joli_user;
\`\`\`

Use a unique local password and keep it out of source control. If the database or role already exists, do not run the creation statements again; use the existing local database configuration.

### 4. Configure environment variables

From \`backend/\`:

\`\`\`bash
cp .env.example .env
\`\`\`

Edit \`.env\` with the local database credentials and other required settings. See [Environment configuration](#environment-configuration).

### 5. Apply database migrations

\`\`\`bash
python manage.py migrate
\`\`\`

### 6. Create an administrator account

\`\`\`bash
python manage.py createsuperuser
\`\`\`

Follow the prompts. Do not use a production administrator password for local development.

### 7. Start the development server

\`\`\`bash
python manage.py runserver
\`\`\`

The local API is normally available at:

\`\`\`text
http://127.0.0.1:8000/
\`\`\`

Django admin is available at \`/admin/\`. API endpoints are under \`/api/v1/\`.

## Environment configuration

The backend loads environment variables from \`backend/.env\`. The committed \`.env.example\` is a template; copy it to \`.env\` and supply appropriate local or deployment values.

| Variable | Purpose |
|---|---|
| \`SECRET_KEY\` | Django signing and cryptographic secret. Use a strong, unique production value. |
| \`DEBUG\` | Enables/disables Django debug mode. Must be \`False\` in production. |
| \`ALLOWED_HOSTS\` | Comma-separated hostnames accepted by Django. |
| \`DB_NAME\` | PostgreSQL database name. |
| \`DB_USER\` | PostgreSQL username. |
| \`DB_PASSWORD\` | PostgreSQL password. |
| \`DB_HOST\` | PostgreSQL host. |
| \`DB_PORT\` | PostgreSQL port, normally \`5432\`. |
| \`EMAIL_HOST\` | SMTP server hostname. |
| \`EMAIL_PORT\` | SMTP server port. |
| \`EMAIL_USE_TLS\` | Enables SMTP TLS when configured. |
| \`EMAIL_USE_SSL\` | Enables SMTP SSL when configured. |
| \`EMAIL_HOST_USER\` | Email account username. |
| \`EMAIL_HOST_PASSWORD\` | Email account/app password. |
| \`DEFAULT_FROM_EMAIL\` | Sender address displayed on outgoing messages. |
| \`EMAIL_TIMEOUT\` | SMTP connection timeout in seconds. |
| \`RAZORPAY_KEY_ID\` | Razorpay public key identifier used by backend payment integration. |
| \`RAZORPAY_KEY_SECRET\` | Private Razorpay API secret; never expose to the browser. |
| \`RAZORPAY_WEBHOOK_SECRET\` | Secret used to verify Razorpay webhook signatures. |
| \`CORS_ALLOWED_ORIGINS\` | Comma-separated trusted frontend origins. |
| \`CSRF_TRUSTED_ORIGINS\` | Comma-separated trusted origins for Django CSRF checks. |
| \`SECURE_SSL_REDIRECT\` | Redirects HTTP requests to HTTPS when enabled. |
| \`SECURE_HSTS_SECONDS\` | HSTS duration in seconds; configure after HTTPS is correctly deployed. |
| \`SECURE_PROXY_SSL_HEADER_ENABLED\` | Controls proxy HTTPS header handling. |
| \`JOLI_PAYOUT_ENCRYPTION_KEY\` | Fernet key used to encrypt provider payout destination data. |

The AI integration also reads \`OPENAI_API_KEY\`, \`OPENAI_MODEL\`, and \`OPENAI_BASE_URL\`. These are not included in every environment template revision; add them to the deployment environment when enabling the assistant. The configured base URL may point to an OpenAI-compatible provider. Never commit provider credentials.

Example local values (replace credentials and origins):

\`\`\`dotenv
SECRET_KEY=replace-with-a-long-random-secret
DEBUG=True
ALLOWED_HOSTS=localhost,127.0.0.1

DB_NAME=joli_db
DB_USER=joli_user
DB_PASSWORD=replace-with-database-password
DB_HOST=localhost
DB_PORT=5432

CORS_ALLOWED_ORIGINS=http://localhost:5173
CSRF_TRUSTED_ORIGINS=http://localhost:5173
\`\`\`

### Generating a payout encryption key

Generate a Fernet key locally using the installed cryptography package:

\`\`\`bash
python -c "from cryptography.fernet import Fernet; print(Fernet.generate_key().decode())"
\`\`\`

Store the generated value in \`JOLI_PAYOUT_ENCRYPTION_KEY\` in the deployment environment. Do not regenerate it casually after encrypted payout data exists: existing ciphertext may no longer be decryptable with a different key.

## Database and migrations

PostgreSQL is the application's relational data store. Django models define the schema and migrations record schema changes.

Useful commands:

\`\`\`bash
# Inspect migration state
python manage.py showmigrations

# Generate migrations after model changes
python manage.py makemigrations

# Apply migrations
python manage.py migrate

# Check model and settings consistency
python manage.py check

# Open the Django shell
python manage.py shell
\`\`\`

Development guidelines:

- Commit migration files together with the model changes that require them.
- Review generated migrations before applying them to production.
- Back up production data before risky schema changes.
- Prefer explicit constraints for invariants that must hold even if multiple requests race.
- Use \`transaction.atomic()\` for related writes that must succeed or fail together.
- Do not edit migration history that has already been applied in shared environments without a planned migration strategy.

## Domain modules

The root URL configuration mounts these domain APIs:

| App | URL prefix | Responsibility |
|---|---|---|
| Authentication | \`/api/v1/auth/\` | Login and authentication-related endpoints |
| Locations | \`/api/v1/locations/\` | City/area and supported service locations |
| Services | \`/api/v1/services/\` | Service catalogue and service information |
| Providers | \`/api/v1/providers/\` | Provider profiles and provider operations |
| Bookings | \`/api/v1/bookings/\` | Booking creation, retrieval, and lifecycle |
| Notifications | \`/api/v1/notifications/\` | In-app notifications and read state |
| Payments | \`/api/v1/payments/\` | Payment plans, attempts, checkout, confirmation, and refunds |
| Invoices | \`/api/v1/invoices/\` | Customer invoice retrieval and invoice documents |
| Commissions | \`/api/v1/commissions/\` | Platform commission domain |
| Users | \`/api/v1/users/\` | User/account operations |
| Reviews | \`/api/v1/reviews/\` | Customer review operations |
| AI assistant | \`/api/v1/ai/\` | AI-assisted service and booking guidance |

These are route prefixes, not a complete endpoint catalogue. For exact request methods, parameters, serializers, and permissions, inspect the corresponding app's \`urls.py\`, views, serializers, and tests.

### Users and authentication

The users app contains the custom user model and user-related data. The authentication app exposes authentication endpoints and integrates with the configured REST framework/JWT authentication stack. Keep authentication logic centralized and ensure every protected endpoint has an explicit permission policy.

### Providers, services, and locations

These modules maintain provider information, service catalogue data, and supported geographic areas. Booking and discovery flows depend on their relationships and validation rules. Provider onboarding/approval and access to provider-only operations must be enforced server-side.

### Bookings

The bookings app owns booking records and the booking lifecycle. It coordinates customer requests, provider actions, job progress, completion reporting, and related notifications. Use the booking domain's service/workflow logic rather than updating status fields directly from unrelated views.

### Commissions

The commissions app contains platform commission functionality. Financial calculations should use backend-controlled values and persisted records rather than client-submitted totals.

## API routing

All public application APIs are versioned below \`/api/v1/\`. The root route configuration is in \`config/urls.py\`.

Local examples:

\`\`\`text
http://127.0.0.1:8000/api/v1/services/
http://127.0.0.1:8000/api/v1/bookings/
http://127.0.0.1:8000/api/v1/payments/
http://127.0.0.1:8000/api/v1/invoices/
\`\`\`

The examples show route prefixes only; an individual endpoint may require an identifier, query parameter, authenticated user, or specific HTTP method.

When adding an endpoint:

1. Add the route to the owning app's \`urls.py\`.
2. Implement request handling in the relevant view.
3. Validate input and output with serializers.
4. Add authentication and permission checks.
5. Put multi-step business logic in a domain service where appropriate.
6. Add tests for valid input, invalid input, permissions, and important state transitions.
7. Update this documentation if the public API surface or behavior changes.

## Authentication and authorization

The project uses Django REST Framework and Simple JWT components. Authentication establishes the caller's identity; permissions determine what that caller may do.

Security principles:

- Enforce customer, provider, and administrator access on the server.
- Scope querysets to the current user where records are private.
- Check object ownership before reading or mutating a booking, invoice, payment, or document.
- Never rely on frontend route guards or hidden buttons as authorization.
- Avoid returning private provider/customer data in public serializers.
- Do not log passwords, tokens, OTPs, payment signatures, or private documents.

## Booking lifecycle

A booking is a business workflow, not merely a database row. Customer and provider actions are validated against the current booking state. The backend is responsible for ensuring that invalid or out-of-order transitions are rejected.

The workflow may involve:

- Customer booking creation.
- Provider review and acceptance/decline.
- Booking cancellation under the applicable rules.
- Job start and completion.
- Provider completion report submission.
- Administrative review of completion reports.
- Related customer/provider/admin notifications.
- Payment and invoice reconciliation according to the configured payment plan.

Consult \`apps/bookings/\` and its workflow tests for the definitive list of statuses, allowed transitions, and role restrictions.

## Payments and invoices

Payment and invoice handling is deliberately backend-controlled.

### Payment capabilities

The payments domain supports the application's online and offline collection workflows, including:

- Booking payment plans for post-service or advance-plus-balance collection.
- Razorpay order creation and payment verification.
- Webhook signature validation and event processing.
- Payment attempt and payment status tracking.
- Cash payment confirmation through an authorized administrative workflow.
- Refund initiation/confirmation and duplicate-event protection.
- Invoice reconciliation after relevant payment changes.

Payment states represented in the domain include pending, processing, authorized, captured, failed, cancelled, partially refunded, and refunded. Refer to the model choices and tests for exact current definitions.

### Important integrity rules

- A browser callback is not proof of payment; verify the gateway signature on the server.
- Validate gateway order, amount, currency, and payment relationship before recording success.
- Verify webhook signatures using the configured webhook secret.
- Process repeated webhook deliveries idempotently.
- Do not mark cash as captured until the required administrative confirmation is recorded.
- Keep payment, refund, and invoice updates transactionally consistent.
- Do not trust an amount calculated or submitted by the browser.
- Never expose \`RAZORPAY_KEY_SECRET\` or \`RAZORPAY_WEBHOOK_SECRET\` to frontend code.

### Invoice behavior

The invoices domain exposes authorized invoice data and document functionality. Invoice records preserve relevant booking/customer/service/amount snapshots. Payment reconciliation determines the amount paid and outstanding balance. Customer access must be restricted to invoices they are permitted to view; administrative access follows the relevant permission rules.

For implementation details, inspect \`apps/payments/\`, \`apps/invoices/\`, and their tests.

## Notifications

The notifications app stores in-app notifications and exposes endpoints for retrieving notifications and updating read state. Domain workflows can create notifications for customers, providers, and administrators when important events occur.

Keep notification creation connected to successful business events. For actions that happen inside a database transaction, avoid sending side effects before the transaction commits; use an appropriate post-commit strategy where necessary.

## AI booking assistant

The AI assistant is an optional integration with an OpenAI-compatible chat completion API.

Configuration:

- \`OPENAI_API_KEY\`: provider API credential.
- \`OPENAI_MODEL\`: model identifier.
- \`OPENAI_BASE_URL\`: provider-compatible API base URL.

The assistant should use the application's actual service and location information as context. Model output is not authoritative application data: validate structured booking fields against the database and normal booking rules before creating any booking. Handle provider timeouts, missing credentials, malformed responses, and rate limits gracefully.

Do not send secrets or unnecessary personal information to the model provider. Keep API keys on the backend only.

## File and document handling

The project distinguishes public media from private documents:

- \`MEDIA_ROOT\` / \`MEDIA_URL\` are used for public media such as service images.
- \`PRIVATE_MEDIA_ROOT\` is intended for private uploads such as provider identity documents.

Private files must not be exposed through a public static/media URL. Serve them only through an authenticated, permission-checked endpoint. Ensure upload validation, size limits, safe filenames, and production storage permissions are configured.

## Testing

Run tests from \`backend/\` with the virtual environment activated:

\`\`\`bash
# Run the complete Django test suite
python manage.py test

# Run selected domain tests
python manage.py test apps.bookings
python manage.py test apps.payments
python manage.py test apps.invoices
python manage.py test apps.notifications

# Run Django system checks
python manage.py check
\`\`\`

If the local test database is retained between runs, Django's \`--keepdb\` option can reduce setup time:

\`\`\`bash
python manage.py test apps.payments apps.bookings --keepdb
\`\`\`

Use the test database; do not point tests at production data.

### Expected test coverage

For business-critical changes, add tests for:

- Successful and invalid requests.
- Anonymous access and role/ownership restrictions.
- Invalid state transitions.
- Database constraints and transactional rollback.
- Duplicate webhook/event delivery.
- Amount mismatches and gateway failures.
- Refund and invoice reconciliation.
- Notification side effects.
- AI provider timeout or invalid response behavior.

## Production deployment

A typical production process is:

1. Provision PostgreSQL and a persistent storage strategy for required media/private files.
2. Configure environment variables in the hosting platform's secret/environment manager.
3. Set \`DEBUG=False\`.
4. Set \`SECRET_KEY\` to a strong unique secret.
5. Configure \`ALLOWED_HOSTS\` with the API hostname.
6. Configure \`CORS_ALLOWED_ORIGINS\` for the deployed frontend origin(s).
7. Configure \`CSRF_TRUSTED_ORIGINS\` where applicable.
8. Configure email delivery and external payment/AI credentials.
9. Install dependencies from \`requirements.txt\`.
10. Run \`python manage.py migrate\`.
11. Collect static files if required by the deployment's static-file strategy.
12. Start the WSGI application with Gunicorn.
13. Configure HTTPS, health monitoring, logs, backups, and persistent media storage.
14. Verify authentication, booking, payment, webhook, invoice, and document flows after deployment.

Example Gunicorn start command from the \`backend/\` directory:

\`\`\`bash
gunicorn config.wsgi:application --bind 0.0.0.0:$PORT
\`\`\`

If the hosting platform does not provide a \`PORT\` variable, configure the bind port according to that platform. Run migrations as a controlled release/deploy step, not independently from every web worker.

### Email delivery

The local example uses SMTP settings. Production platforms may restrict outbound SMTP ports. If SMTP is unavailable, use a supported HTTPS email provider/backend and configure the Django email integration accordingly. Do not assume that local SMTP success guarantees production delivery.

### Static and uploaded files

Django's development media serving is not a production storage strategy. Configure persistent/object storage and private-file access controls for deployed environments. Back up files as well as the database where business records depend on them.

## Security and operational guidance

- Keep \`.env\`, database dumps, private uploads, API credentials, and encryption keys out of Git.
- Use separate credentials for development, staging, and production.
- Disable debug mode in production.
- Restrict allowed hosts and CORS origins to known domains.
- Use HTTPS for frontend, API, and payment callbacks/webhooks.
- Keep Django, Python, PostgreSQL, and dependencies patched.
- Back up the database and test restore procedures.
- Monitor payment webhook failures and reconcile gateway records.
- Restrict access to logs and redact credentials and personal data.
- Never manually change financial records in production without an audited operational procedure.

## Troubleshooting

| Problem | Checks |
|---|---|
| Database connection refused | Confirm PostgreSQL is running and \`DB_HOST\`, \`DB_PORT\`, credentials, and database name are correct. |
| Missing environment values | Confirm \`backend/.env\` exists and variable names match \`.env.example\` and settings. |
| Disallowed host error | Add the API hostname to \`ALLOWED_HOSTS\`. |
| Browser CORS failure | Add the exact frontend origin to \`CORS_ALLOWED_ORIGINS\`. |
| Migration errors | Run \`showmigrations\`, inspect migration dependencies, and check the database schema before retrying. |
| Email not delivered | Check provider credentials, TLS/SSL settings, outbound network restrictions, and provider logs. |
| Razorpay verification/webhook failure | Check key configuration, raw request body/signature handling, webhook secret, order mapping, and amount/currency consistency. |
| Private file access denied | Verify authentication, object permissions, and private storage configuration; do not make the directory public as a workaround. |
| AI assistant unavailable | Check API key, model, base URL, provider availability, and timeout/rate-limit logs. |

## Related documentation

- [Repository overview](../README.md)
- [Frontend setup and application structure](../frontend/README.md)
- [Backend source](./apps/)
- [Django project configuration](./config/)
- [Environment template](./.env.example)
