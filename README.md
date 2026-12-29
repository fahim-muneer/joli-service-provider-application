# Joli — Service Booking Platform

Joli is a full-stack service-booking platform that connects customers with local service providers. Customers can discover services, create and manage bookings, make payments, view invoices, receive notifications, and get AI-assisted booking guidance. Providers manage their service work and booking workflow, while administrators oversee platform operations.

The project uses a **React frontend, Django REST Framework backend, and PostgreSQL database**. The backend follows a modular-monolith architecture: business domains are separated into Django applications and deployed as one API service.

---

## Project at a glance

| Layer | Technology |
|---|---|
| Customer web application | React 19, Vite 8 |
| API and business logic | Python, Django 6.1, Django REST Framework 3.18 |
| Database | PostgreSQL |
| Authentication | Django REST Framework and Simple JWT components |
| Online payments | Razorpay |
| AI assistant | OpenAI-compatible API integration |
| Frontend testing | Vitest |
| Backend testing | Django test framework |
| API testing | Postman |

Exact dependency versions and scripts are maintained in the frontend package manifests and backend requirements.txt.

## Main capabilities

### Customer
- Browse the service catalogue and available service locations.
- Register and authenticate.
- Create, view, and manage service bookings.
- Follow booking progress and receive in-app notifications.
- Use supported online and offline payment workflows.
- Access issued invoices and payment history.
- Use the AI assistant to explore services and prepare booking details.
- Submit reviews for eligible completed bookings.

### Service provider
- Maintain provider profile and onboarding information.
- Participate in the provider approval workflow.
- View and respond to eligible booking requests.
- Manage job progress and submit completion reports.
- Receive relevant booking and administrative notifications.

### Administrator
- Manage customers, providers, services, and supported locations.
- Review provider onboarding and approval decisions.
- Monitor bookings and completion reports.
- Review customer collections, payment records, refunds, and payout-related workflows.
- Manage platform notifications and operational settings.
- Oversee reviews and other platform activity.

Backend authentication and permissions control access. Hiding a frontend button is not an access-control mechanism.

## Business modules

| Module | Responsibility |
|---|---|
| Users | Custom user model and account functionality |
| Authentication | Login and authentication endpoints |
| Providers | Provider profiles, onboarding, and provider operations |
| Locations | Supported cities, areas, and service locations |
| Services | Service catalogue and service information |
| Bookings | Booking creation and lifecycle workflows |
| Payments | Payment plans, gateway integration, payment attempts, and refunds |
| Invoices | Invoice records, customer access, and invoice documents |
| Commissions | Platform commission functionality |
| Notifications | In-app notification records and read state |
| Reviews | Customer reviews and visibility rules |
| AI Assistant | AI-assisted service discovery and booking guidance |

## Architecture

Joli is a modular monolith. The React application communicates with the Django REST API. Django domain apps share one backend deployment and PostgreSQL database. The backend communicates with external payment and AI providers where required.

Typical request flow:

1. A customer, provider, or administrator uses the React application.
2. The frontend sends an HTTP request to the versioned REST API.
3. Django REST Framework authenticates the caller and checks permissions.
4. Serializers validate input and domain logic applies business rules.
5. Django ORM reads or writes PostgreSQL records.
6. The API returns a response and the frontend updates the interface.

For financial and workflow operations, the backend is the source of truth. It validates state transitions, calculates authoritative values, verifies gateway events, and persists changes.

## Repository structure

- **frontend/** — React/Vite customer web application.
  - **src/api/** — API client and domain API modules.
  - **src/components/** — Reusable UI components.
  - **src/pages/** — Route-level screens.
  - **src/context/** — Shared React state.
  - **src/auth/** — Authentication-related code.
  - **src/assets/** and **src/utils/** — Assets and shared helpers.
- **backend/** — Django REST API.
  - **apps/** — Domain applications: ai_assistant, authentication, bookings, commissions, invoices, locations, notifications, payments, providers, reviews, services, and users.
  - **config/** — Django settings and root URL configuration.
  - **manage.py** — Django management entry point.
  - **requirements.txt** — Pinned Python dependencies.
- **README.md** — Project landing page.

See the dedicated guides for detailed directory structures and implementation guidance.

## Getting started

### Prerequisites
- Git
- Node.js and npm
- Python compatible with the pinned backend dependencies
- PostgreSQL
- Optional credentials for email delivery, Razorpay, and the AI provider

### 1. Clone the repository

    git clone https://github.com/fahim-muneer/joli-service-provider-application.git
    cd joli-service-provider-application

### 2. Set up the backend

    cd backend
    python -m venv venv
    source venv/bin/activate
    python -m pip install --upgrade pip
    pip install -r requirements.txt
    cp .env.example .env

Configure backend/.env with database credentials and other required settings. Create the PostgreSQL database and role configured there, then run:

    python manage.py migrate
    python manage.py createsuperuser
    python manage.py runserver

The local backend normally runs at http://127.0.0.1:8000/. API routes are under /api/v1/.

### 3. Set up the frontend

Open a second terminal from the repository root:

    cd frontend
    npm ci
    cp .env.example .env
    npm run dev

Set VITE_API_BASE_URL in frontend/.env to the backend API base URL. For the standard local setup:

    VITE_API_BASE_URL=http://127.0.0.1:8000/api/v1

Vite prints the local frontend URL when the development server starts (normally http://localhost:5173/).

The frontend and backend are separate processes. Keep both running during local development and configure backend CORS settings to allow the frontend development origin.

### Detailed setup guides
- [Frontend README — setup, structure, API integration, tests, and deployment](frontend/README.md)
- [Backend README — Django setup, database, modules, payments, security, and deployment](backend/README.md)

## API overview

The backend exposes versioned API groups under /api/v1/:

| API prefix | Domain |
|---|---|
| /api/v1/auth/ | Authentication |
| /api/v1/users/ | User accounts |
| /api/v1/providers/ | Providers |
| /api/v1/locations/ | Locations |
| /api/v1/services/ | Services |
| /api/v1/bookings/ | Bookings |
| /api/v1/payments/ | Payments |
| /api/v1/invoices/ | Invoices |
| /api/v1/commissions/ | Commissions |
| /api/v1/notifications/ | Notifications |
| /api/v1/reviews/ | Reviews |
| /api/v1/ai/ | AI assistant |

These are route prefixes. Individual endpoints, HTTP methods, request fields, and permissions are defined in each backend app's URL configuration, views, serializers, and tests.

## Payments and financial integrity

Joli integrates Razorpay for online payment workflows and supports configured offline collection workflows. The backend owns payment order creation, gateway signature verification, webhook validation, payment status changes, cash confirmation rules, refund processing, and invoice reconciliation.

Important principles:
- Never expose gateway secret keys in frontend code.
- Never treat a browser checkout callback alone as proof of payment.
- Verify gateway events and payment details on the backend.
- Keep payment and invoice state consistent with persisted backend records.
- Enforce administrative confirmation for offline cash workflows where required.

See [backend payment and invoice documentation](backend/README.md#payments-and-invoices).

## Testing and quality checks

Run commands from the corresponding application directory.

**Frontend**

    cd frontend
    npm test
    npm run lint
    npm run build

**Backend**

    cd backend
    source venv/bin/activate
    python manage.py check
    python manage.py test

Run focused tests for the domain being changed as well as relevant integration tests. Payment, booking, authentication, and permission changes should include tests for invalid input and unauthorized access, not only successful requests.

## Deployment overview

The frontend is built into static assets with Vite. The backend runs as a Django WSGI application and connects to PostgreSQL.

A production deployment should include:
- HTTPS for the frontend and API.
- Production environment variables and secrets stored in the hosting platform.
- DEBUG=False and restricted ALLOWED_HOSTS.
- Explicit frontend CORS and CSRF trusted origins.
- PostgreSQL backups and a tested restore process.
- Persistent or managed storage for required uploads.
- Secure private-document delivery.
- Configured email, payment gateway, and webhook integrations.
- Database migrations as a controlled deployment step.
- Application logging and monitoring.

The frontend's VITE_API_BASE_URL is embedded at build time. Set it before the production frontend build. Never commit production secrets or real .env files.

## Security notes

- Keep credentials, database dumps, private uploads, and encryption keys out of Git.
- Enforce role and object-level permissions in the backend.
- Validate all client input on the server.
- Do not expose private provider or customer documents through public media URLs.
- Protect payment and refund workflows with server-side verification and idempotency.
- Use separate credentials for local, staging, and production environments.

## Documentation

| Guide | Description |
|---|---|
| [Frontend documentation](frontend/README.md) | React structure, development, API client, tests, build, and deployment |
| [Backend documentation](backend/README.md) | Django architecture, setup, environment, API modules, workflows, payments, tests, and deployment |

## Project status

This repository contains the Joli service-booking application. For authoritative implementation details, consult the source code, migrations, tests, and frontend/backend documentation. Feature availability in a deployed environment depends on its configuration and enabled external integrations.

---

**Joli — discover services, book with confidence.**
