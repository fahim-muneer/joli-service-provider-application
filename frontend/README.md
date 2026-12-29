# Joli Customer Web Application

The Joli frontend is the customer-facing web application for discovering local services, creating bookings, managing appointments, making payments, viewing invoices, and interacting with the Joli AI booking assistant.

This application is built with **React 19**, **Vite 8**, and **React Router 7**. It communicates with the Django REST API; business rules, authentication decisions, booking state transitions, payment verification, and data persistence are handled by the backend.

## Contents

- [Features](#features)
- [Technology](#technology)
- [Project structure](#project-structure)
- [Requirements](#requirements)
- [Local development](#local-development)
- [Environment variables](#environment-variables)
- [Application architecture](#application-architecture)
- [API communication](#api-communication)
- [Authentication and security](#authentication-and-security)
- [Payments and invoices](#payments-and-invoices)
- [Testing and quality checks](#testing-and-quality-checks)
- [Production build](#production-build)
- [Deployment notes](#deployment-notes)
- [Troubleshooting](#troubleshooting)

## Features

### Customer experience

- Browse the service catalogue and view service details.
- Explore service availability by supported location.
- Register, sign in, and manage the customer account.
- Create and review service bookings.
- Open booking details and follow booking progress.
- View notifications and relevant booking updates.
- Access payment history and issued invoices.
- Pay online through the Razorpay checkout integration where enabled.
- Use the AI assistant to help discover services and prepare booking details.

### Application foundations

- Client-side routing with React Router.
- Centralized API client built on Axios.
- Shared API modules grouped by domain.
- Reusable components, hooks, context, and utility modules.
- Automated component/API tests with Vitest.
- ESLint-based static checks.

> The frontend is not the source of truth for prices, permissions, payment status, or booking transitions. The backend validates and enforces those rules.

## Technology

| Area | Technology |
|---|---|
| UI | React 19 |
| Build and development server | Vite 8 |
| Routing | React Router 7 |
| HTTP client | Axios |
| Icons | lucide-react |
| Tests | Vitest |
| API mocking in tests | axios-mock-adapter |
| Linting | ESLint |

The exact dependency versions are maintained in \`package.json\` and \`package-lock.json\`.

## Project structure

The following describes the main source directories. Individual files may be added as the application evolves.

\`\`\`text
frontend/
├── public/                 # Static files served as-is
├── scripts/                # Frontend helper scripts
├── src/
│   ├── api/                # Axios client and domain API modules
│   ├── assets/             # Imported images and other assets
│   ├── auth/               # Authentication-related UI/helpers
│   ├── components/         # Shared and feature-level components
│   ├── context/            # React context providers and shared state
│   ├── pages/              # Route-level screens
│   ├── styles/             # Global and shared styling
│   ├── utils/              # Shared utility functions
│   ├── App.jsx             # Application routes and composition
│   ├── config.js           # Optional frontend configuration
│   ├── hooks.js            # Shared React hooks
│   └── main.jsx            # React application entry point
├── .env.example            # Documented environment variable template
├── index.html              # Vite HTML entry point
├── package.json            # Scripts and dependencies
├── package-lock.json       # Reproducible npm dependency tree
└── vite.config.js          # Vite configuration
\`\`\`

### Important source areas

- \`src/api/client.js\`: shared Axios client and common request/response handling.
- \`src/api/\`: domain-specific API functions; keep endpoint calls out of presentation components where practical.
- \`src/pages/\`: route-level screens such as Home, Services, Service Details, Bookings, Booking Details, Account, and AI Assistant.
- \`src/components/\`: reusable interface elements and feature components.
- \`src/context/\` and \`src/auth/\`: shared application and authentication state.
- \`src/config.js\`: optional provider-app link and announcement configuration.

## Requirements

- Node.js compatible with the Vite version in \`package.json\`.
- npm.
- A running Joli backend for real API operations.
- A reachable backend API and valid local CORS configuration.

Check installed versions:

\`\`\`bash
node --version
npm --version
\`\`\`

## Local development

From the repository root:

\`\`\`bash
cd frontend
npm ci
cp .env.example .env
npm run dev
\`\`\`

Vite prints the local development URL in the terminal (normally \`http://localhost:5173\`). Keep the backend running separately.

For a typical local setup, the backend API is:

\`\`\`text
http://127.0.0.1:8000/api/v1
\`\`\`

To stop the development server, press \`Ctrl+C\`.

### Environment variables

Copy \`.env.example\` to \`.env\` and update values for the environment.

| Variable | Purpose | Example / default |
|---|---|---|
| \`VITE_API_BASE_URL\` | Base URL for the Django API | \`http://127.0.0.1:8000/api/v1\` |
| \`VITE_PROVIDER_APP_URL\` | Optional URL for the separate provider application | Empty means use the in-app page |
| \`VITE_ANNOUNCEMENT\` | Optional announcement text displayed below the header | Empty disables the message |

Example:

\`\`\`dotenv
VITE_API_BASE_URL=http://127.0.0.1:8000/api/v1
VITE_PROVIDER_APP_URL=
VITE_ANNOUNCEMENT=
\`\`\`

Restart Vite after changing environment variables.

**Important:** Vite exposes variables prefixed with \`VITE_\` to browser code. Never place passwords, API secrets, private keys, database credentials, or Razorpay secret values in frontend environment variables. Only public configuration belongs here. Payment secrets and verification remain on the backend.

## Application architecture

The frontend is a single-page React application.

1. The browser loads \`index.html\` and the React entry point in \`src/main.jsx\`.
2. The application is composed and routes are declared in \`src/App.jsx\`.
3. Route-level pages render feature components and shared UI.
4. API modules call the shared Axios client.
5. The client sends HTTP requests to the configured Django API.
6. The backend authenticates the request, checks permissions, validates input, applies business rules, and returns JSON.
7. React updates the interface using the response.

Keep responsibilities separated:

- **Pages** coordinate a screen and its data.
- **Components** render reusable interface elements.
- **API modules** encapsulate HTTP calls.
- **Context/hooks** share state and reusable behavior.
- **Utilities** contain framework-independent helpers.

Avoid duplicating endpoint URLs, authentication handling, or business calculations across pages.

## API communication

The API base URL is configured with \`VITE_API_BASE_URL\`. Domain modules in \`src/api/\` provide the frontend's API operations. Current areas include authentication, addresses, catalogue/services, bookings, administration-facing calls used by the UI, AI assistant, files, and notifications.

The backend API is versioned under \`/api/v1/\`. Its route groups are documented in [the backend README](../backend/README.md).

When adding an API integration:

1. Check whether a domain API module already exists.
2. Add or update the request function in the appropriate module.
3. Use the shared Axios client rather than creating an unrelated client.
4. Handle loading, empty, success, and error states in the UI.
5. Add tests for response handling and failure cases.
6. Never trust client-provided totals or payment status; display values returned by the server.

## Authentication and security

- Authentication is integrated with the backend API.
- Protected screens and API requests must respect the authenticated user's role and session state.
- Authorization is enforced by the backend; hiding a button is not an access-control mechanism.
- Do not log access tokens, passwords, OTPs, payment signatures, or personal documents.
- Do not store secrets in source code or \`VITE_\` variables.
- Treat all API responses and user-entered data as untrusted input.

If authentication or token-refresh behavior changes, update the shared API client and its tests rather than implementing separate refresh logic in individual pages.

## Payments and invoices

The frontend presents payment choices and invokes backend payment endpoints. Razorpay checkout is a browser integration, but order creation, signature verification, webhook processing, payment-state transitions, and invoice reconciliation are backend responsibilities.

- Use the backend-created order and amount.
- Do not mark a payment successful based only on a browser callback.
- Show payment status based on the server response or refreshed payment history.
- Do not expose Razorpay secret keys in the browser.
- Invoice access must be authorized by the backend.
- Handle pending, failed, captured, partially paid, and refunded states without assuming that a checkout window closing means payment succeeded.

See [backend payment and invoice documentation](../backend/README.md#payments-and-invoices).

## Testing and quality checks

Run from \`frontend/\`:

\`\`\`bash
# Run the test suite once
npm test

# Run ESLint
npm run lint

# Create a production build
npm run build

# Preview the production build locally
npm run preview
\`\`\`

The test command runs Vitest in non-watch mode. API tests can mock Axios responses with \`axios-mock-adapter\`.

Before submitting frontend changes:

- Run the tests relevant to the changed behavior.
- Run \`npm run lint\`.
- Run \`npm run build\`.
- Test the affected flow against a running backend when it depends on API behavior.
- Check browser console and network errors.
- Confirm that loading, empty, error, and success states are handled.

## Production build

Create the optimized static bundle:

\`\`\`bash
cd frontend
npm ci
npm run build
\`\`\`

Vite writes the generated website to \`dist/\`. This directory is a build artifact and should be generated by the deployment pipeline rather than edited manually.

Preview it locally:

\`\`\`bash
npm run preview
\`\`\`

Configure the production value of \`VITE_API_BASE_URL\` at build time to point to the deployed backend API. Vite variables are embedded into the built assets, so changing a hosting-provider environment variable after the build may require a new build.

## Deployment notes

For a static hosting service:

1. Set the frontend root directory to \`frontend\`.
2. Install dependencies with \`npm ci\`.
3. Build with \`npm run build\`.
4. Publish the \`dist\` directory.
5. Set \`VITE_API_BASE_URL\` to the HTTPS API URL before building.
6. Configure SPA fallback/rewrites so application routes serve \`index.html\`.
7. Configure the backend's CORS allowed origins to include the deployed frontend origin.
8. Test registration/login, catalogue loading, booking, payment, invoice access, and logout on the deployed domain.

The frontend and backend must use compatible API URLs and HTTPS origins in production.

## Troubleshooting

| Problem | Checks |
|---|---|
| API requests fail or show network errors | Confirm the backend is running and \`VITE_API_BASE_URL\` is correct. |
| Browser reports a CORS error | Add the exact frontend origin to backend CORS configuration. |
| Environment changes are not applied | Restart Vite; for production, trigger a new build. |
| Blank page after deployment or refresh returns 404 | Configure static-host SPA fallback to \`index.html\`. |
| Login works but protected requests fail | Inspect API response, token/session handling, and shared Axios client behavior. |
| Payment window opens but status does not update | Refresh payment history and verify backend order/verification/webhook configuration. |
| Build or dependency errors | Use the repository lockfile and run \`npm ci\`; check the Node.js version. |

## Related documentation

- [Repository overview](../README.md)
- [Backend setup, API modules, and business rules](../backend/README.md)
- [Frontend source](./src/)
- [Backend source](../backend/)
