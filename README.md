# VulnMate AI

VulnMate AI is a cybersecurity learning workspace. Its AI Security Mentor uses a provider-independent backend interface. The default provider is the deterministic `MockProvider`; Gemini and Groq adapters can be enabled through backend configuration. No vulnerability scanning, agent execution, or command execution is included.

## Requirements

- macOS (Apple Silicon supported)
- Node.js 20.19+ or 22.12+
- Python 3.11+
- Git

If required tools are missing, install Homebrew from <https://brew.sh>, then run:

```sh
xcode-select --install
brew install node python@3.11 git
```

## Configure the backend

Copy the backend example only:

```sh
cp .env.example backend/.env
chmod 600 backend/.env
```

Edit `backend/.env`. Leave `AI_PROVIDER=mock` to stay offline and use no keys. To opt into a provider, choose `gemini` or `groq`, add its key to the corresponding backend-only variable, and verify that the configured model is available to your account. Never put provider credentials in `frontend/.env`, a `VITE_` variable, source code, logs, or benchmark output. `.env` files are ignored by Git.

For local authentication, set `AUTH_SECRET_KEY` to a newly generated random value (the `.env.example` comment includes a generation command). Keep it only in `backend/.env`; never commit it or expose it to the frontend. The default local cookie is HttpOnly, SameSite=Lax, and Secure=false so it works over local HTTP. Set `APP_ENV=production` and `AUTH_COOKIE_SECURE=true` for production; production configuration fails closed if the key is missing or the Secure flag is disabled. Authentication rate limits use configurable failure, window, and cooldown settings and always expire.

Provider configuration:

| Variable | Default | Purpose |
|---|---|---|
| `AI_PROVIDER` | `mock` | `mock`, `gemini`, or `groq` |
| `GEMINI_API_KEY` | unset | Gemini API key; backend only |
| `GROQ_API_KEY` | unset | Groq API key; backend only |
| `GEMINI_MODEL` | `gemini-3.8-flash` | Gemini model ID |
| `GROQ_MODEL` | `qwen/qwen3.8-27b` | Groq model ID |
| `AI_TIMEOUT_SECONDS` | `45` | Per-generation timeout |
| `AI_MAX_RETRIES` | `1` | Maximum retry count; only short, explicit 429 retry windows are retried |
| `AI_MAX_HISTORY_MESSAGES` | `24` | Maximum previous messages sent upstream; database history remains complete |
| `AI_MAX_OUTPUT_TOKENS` | `1600` | Response output cap |

| `APP_ENV` | `development` | `development` or `production`; production requires a secret and Secure cookies |
| `AUTH_SECRET_KEY` | unset | Backend-only HMAC key for login identifiers and session-bound CSRF tokens; at least 32 characters |
| `AUTH_SESSION_TTL_SECONDS` | `43200` | Absolute server-side session lifetime |
| `AUTH_COOKIE_NAME` | `vulnmate_session` | HttpOnly session cookie name |
| `AUTH_COOKIE_SECURE` | `false` | Set `true` in production HTTPS deployments |
| `AUTH_COOKIE_SAMESITE` | `lax` | Cookie SameSite policy (`lax`, `strict`, or `none`) |
| `AUTH_LOGIN_MAX_FAILURES` | `5` | Failed attempts before a temporary cooldown |
| `AUTH_LOGIN_WINDOW_SECONDS` | `900` | Rate-limit accounting window |
| `AUTH_LOGIN_COOLDOWN_SECONDS` | `300` | Temporary per-source cooldown duration; never a permanent lockout |
| `AUTH_LOGIN_ACCOUNT_MAX_FAILURES` | `15` | Failed attempts for a normalized account across source IPs within the shared login window |
| `AUTH_LOGIN_ACCOUNT_COOLDOWN_SECONDS` | `120` | Fixed account-level cooldown; valid credentials still authenticate during this cooldown |

Login throttling uses HMAC-derived account and source identifiers. Rejected attempts do not extend an active cooldown. Correct credentials may authenticate even when a throttle is active, preventing rate-limit counters alone from locking a legitimate user out.

The configured candidate IDs are the requested starting points, not a guarantee of account access. Gemini 3.8 Flash is listed as a stable model and has free-tier pricing in Google’s current documentation. Gemini free-tier inputs may be used to improve Google products, so send only synthetic or sanitized content. [Gemini models](https://ai.google.dev/gemini-api/docs/models), [Gemini pricing and data use](https://ai.google.dev/gemini-api/docs/pricing)

Groq lists Qwen 3.8 27B and its reasoning modes. Its published rate-limit values are Developer-plan baselines; verify Qwen access on your own Free-tier account and do not enable paid billing under the ₹0 budget. [Groq Qwen 3.8 model](https://console.groq.com/docs/model/qwen/qwen3.8-27b), [Groq rate limits and tiers](https://console.groq.com/docs/rate-limits)

For any external provider, the Mentor requires per-send confirmation that the message and included history contain no credentials or confidential client data. The backend also blocks common API token and private-key formats. Pattern checks cannot identify every confidential item; only send public, synthetic, or sanitized content. Do not submit client secrets or confidential client data.

## Start the backend

From the repository root, in one terminal:

```sh
cd backend
python3 -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements.txt
alembic upgrade head
# First-time setup only, when no owner has been bootstrapped:
python -m app.cli.bootstrap
uvicorn app.main:app --reload
```

Migration `0004_auth_session_tokens` adds a nullable, unique-indexed session token hash. Existing auth-session rows and all chat history are preserved; sessions without a hash cannot authenticate. Migration `0005_workspace_authorization_audit` adds metadata-only append-only audit records and SQLite guards that prevent audit mutation and loss of the last workspace owner. Migration `0006_assets_scopes` adds empty asset, authorization-scope, rule, and evidence-metadata tables; it does not rewrite existing identity, workspace, session, chat, message, or audit rows. SQLite guards keep active scopes immutable except for revocation and prevent archiving an asset linked to an active, unexpired scope. Effective expiry is derived from the expiry timestamp; no scheduler is required. Asset registration does not authorize assessment. Only a future valid, active, unexpired scope can authorize work. Evidence document contents are not stored in SQLite. Apply migrations with `alembic upgrade head` only after reviewing the migration; implementation tests use temporary databases and do not upgrade the local database.

Asset inventory and scope lifecycle APIs are workspace-scoped. Asset registration never authorizes assessment. Scope rules are exact; no wildcard, suffix, URL path-prefix, or implicit DNS expansion is allowed. Evaluator targets must already use canonical form. Private IP rules require an explicit owner acknowledgement plus current evidence metadata; loopback, link-local, unspecified, multicast, reserved, and other special-purpose ranges are rejected. Evidence used for activation must have a future expiry, and evaluation rechecks that expiry each time. Scope evaluation is the pure offline `evaluate_scope_target` service; future scan work must use it and separately validate any resolved connection address and redirect target. This milestone performs no DNS lookups or network calls. Evidence records contain references and dates only: their presence does not prove the underlying authorization, which a human must verify.

The API is at <http://localhost:8000>; interactive documentation is at <http://localhost:8000/docs>. The existing SQLite schema and Alembic migrations are unchanged by provider integration.

## Start the frontend

In a second terminal:

```sh
cd frontend
npm install
npm run dev
```

Open <http://localhost:5173> and choose **AI Mentor**. If a frontend API override is needed, `frontend/.env` may contain only `VITE_API_BASE_URL`; never copy provider keys there.

## API behavior

`GET /api/ai/status` retains its existing `provider`, `model`, `simulated`, and `ready` fields. It reports configuration readiness and does not validate account-specific model access or expose a key.

`POST /api/auth/login`, `POST /api/auth/logout`, and `GET /api/auth/me` manage opaque server-side sessions. Login requires an allowed Origin and uses a generic credential error; the opaque cookie token is HttpOnly and only its SHA-256 hash is stored. Authenticated state changes require an allowed Origin and a CSRF token bound to that session. The frontend keeps the CSRF token in memory and refreshes it from `/me`; it does not store session credentials in localStorage. Health and AI status remain public. Chat routes require authentication and workspace membership, including when a workspace ID is supplied in `X-Workspace-ID`.

Workspace selection is held in frontend memory and sent as `X-Workspace-ID`; the backend validates current membership on each request. If an account has multiple workspaces, select one in the sidebar before opening workspace data. An absent selection with multiple memberships returns `400`; a stale or inaccessible workspace/resource returns `404`. Owners can administer workspace names and existing-user memberships and delete shared chats. Members can read, create, and message chats. Unknown roles are denied. The last owner cannot be removed or demoted. Workspace membership APIs do not create accounts, invitations, or public registration. Audit events record operation type and identifiers only, are committed with the corresponding operation where practical, and have no ordinary-user API for reading or modifying them.

When a real provider is selected, message requests may include `external_data_confirmed: true` after the UI confirmation; the field is optional and ignored by MockProvider. Provider errors map to HTTP 429 for upstream rate limits, 503 for missing/rejected credentials or temporary upstream outages, and 502 for invalid or unexpected provider responses. Responses contain safe messages, not raw SDK details. A bounded recent-message window is sent upstream; the full session remains stored locally.

## Offline tests and production build

```sh
cd backend && .venv/bin/python -m pytest
cd ../frontend && npm run build
```

Provider tests use fake SDK clients and do not consume API credits. The application starts with `AI_PROVIDER=mock` and no keys.

## Persistent Learning Center (Phase 4B)

Learning progress is stored per authenticated user and selected workspace. The API stores lesson completion, bookmarks, activity timestamps, server-scored quiz totals, aggregate synthetic lab results, and earned achievement identifiers. Quiz choices and free-form lab inputs are not persisted. Quiz scores and lab verification are calculated by the backend from its fixed learning catalog; client-provided scores are rejected. The SQL injection exercise remains a deterministic local simulation and does not connect to a database or a target.

Legacy browser progress is retained as a recovery copy. Import is explicit and asks for confirmation because the previous browser key was workspace-based and may not identify the account that created it. Import merges progress, uses an idempotent source identifier, and marks old quiz/lab values as unverified; those values do not create server-scored attempts or achievements. If the API is unavailable, the Learning Center reports local-only status and keeps local progress for later recovery.

Migration `0008_persistent_learning` adds learning progress, activity, quiz attempts, lab attempts, achievements, and import idempotency tables. Review the migration before applying it to a local database:

```sh
cd backend
.venv/bin/python -m alembic upgrade head
```

After upgrading, start the backend and frontend using the separate development commands above. Migration tests use temporary SQLite databases; tests and builds do not upgrade the application's local database.

## Security assessments and findings (Prompt 2)

Migration `0009_assessments_findings` adds workspace-scoped assessment orchestration, finding records, and append-only finding status history. Migration `0010_cwe_verification_provenance` adds an explicit marker showing that submitted CWE references are unverified. Both are additive; apply them with the migration command above after reviewing the migrations. Tests use temporary databases.

Assessment creation requires an active, non-expired scope whose evaluator authorizes the asset's exact canonical target. An owner must review and confirm authorization, and the backend revalidates the scope at the execution boundary. The repository has no isolated scanner worker, DNS/CNAME validation and destination pinning, or redirect validation. Therefore the execution endpoint fails closed before any target request, marks the attempt as blocked/failed with `scanner_execution_unavailable`, and reports that no request was made. The UI does not claim an asset was scanned. Assessment profiles are planning labels, not currently executable checks. No HTTP header, TLS, cookie, port, crawling, or other network check is currently supported.

Findings can be recorded as user-reported observations and tracked through open, confirmed, in-progress, fixed, accepted-risk, and false-positive statuses. User-provided CVSS values remain explicitly unverified. Setting a finding to fixed does not set technical verification; a verification request is recorded for a later authorized assessment. No scanner findings are generated automatically. Reports and PDF/CSV exports are generated from these saved records; they do not imply that scanning occurred.

Finding AI analysis uses the configured provider abstraction and is labeled advisory. It is optional; findings remain usable when AI is unavailable. Credential detection blocks detected secrets before generation. Real providers require explicit confirmation that the bounded finding context contains no credentials or confidential client data. Provider failures use existing normalized errors; there is no mock fallback. AI output is not persisted as evidence and cannot execute commands or code.

Assessment APIs: `POST/GET /api/assessments`, `GET /api/assessments/{id}`, and `POST /api/assessments/{id}/{authorize|start|cancel}`. Finding APIs: `POST/GET /api/findings`, `GET/PATCH /api/findings/{id}`, `POST /api/findings/{id}/request-verification`, and `POST /api/findings/{id}/analysis`. All are authenticated and workspace-scoped; all mutations require the existing CSRF and Origin validation.

No packages or environment variables were added for this phase. `AI_PROVIDER=mock` remains suitable for offline development. If you request live analysis, configure the provider key only in the backend environment; do not include secrets in finding records.

### Synthetic guided labs

The existing SQL Injection lab and the XSS, CSRF, and IDOR labs use fixed local models only. They contain no real service, network request, database execution, or student-submitted code execution. XSS markup is treated as display data, CSRF requests are simulated as state descriptions, and IDOR resources are fictional labels. Each lab asks three catalog-backed questions and records only aggregate correct-answer counts and hint counts. The server independently grades those choices and verifies the deterministic remediation outcome before awarding the first-lab achievement.

Legacy browser completion and quiz/lab claims are retained separately as unverified history. They do not become server-verified lab attempts or award achievements. A student must repeat and verify a supported lab online to earn a server-confirmed result. Unsent browser progress remains available through the explicit merge/retry action; answer text and synthetic form fields are never included in imports.

## Explicit cybersecurity benchmark

The paired benchmark dataset is synthetic. It is never run at startup or in CI. It makes real provider calls and can consume free-tier quota. Verify both model access and Free-tier availability before running; do not enable paid billing for the ₹0 budget. The runner constructs explicitly selected Gemini/Groq adapters without changing `AI_PROVIDER=mock`, displays the planned call count, and enforces a 48-call hard cap. From `backend/`:

```sh
python -m benchmarks.run --providers gemini groq --run-live
```

Configure both backend-only keys and model IDs in `backend/.env`; never put credentials in frontend settings. `--run-live` is mandatory. To run only selected existing cases, pass one or more IDs; cases remain in canonical dataset order. For example, this controlled paired run plans four total calls:

```sh
python -m benchmarks.run --providers gemini groq --case-ids sqli_beginner sqli_expert --max-api-calls 4 --run-live
```

To limit any run, provide `--max-api-calls` (default 24; hard maximum 48). The benchmark does not retry failed cases; the first rate-limit response stops further calls to that provider and marks its remaining selected cases skipped, while other providers continue. Rate-limited runs are marked `partial` in the manifest. Results are written incrementally to the ignored `backend/benchmarks/results/` directory. Manifests capture both the selected dataset hash and source dataset hash. Exported fields and reviewer notes can be passed through the shared credential redactor; this heuristic cannot detect every possible secret, so use synthetic content and inspect exports before sharing. The separate review file hides provider/model identity until scoring is complete. See the [benchmark rubric](backend/benchmarks/RUBRIC.md) for setup, blind scoring, critical-failure handling, and interpretation.


## Final product completion

### Reports and exports

Reports are generated on demand from saved workspace assessments and findings. The report index and detail APIs, PDF exports, and findings CSV are authenticated and scoped to the selected workspace. Exported finding text uses the shared heuristic credential redactor. CSV values that could be interpreted as spreadsheet formulas are escaped. Heuristic detection cannot guarantee that every secret is found; review and sanitize material before sharing exports. No separate report snapshots are persisted.

An assessment whose execution was blocked is explicitly reported as not performed. Current execution is disabled until the project has an isolated scanner worker, DNS/CNAME resolution and destination pinning, redirect validation, and resource limits. No target request is made. Findings entered by users remain marked as user-reported, and changing a status to Fixed does not establish technical verification. Reports preserve those provenance distinctions.

### Workspace analytics and activity

The Overview page reads asset, effective-scope, assessment, finding, remediation, and learning statistics from workspace records. Activity combines append-only metadata-only workspace audit events with learning events for the signed-in user. It does not expose request bodies, credentials, session data, or other users' private learning activity. Empty workspaces show zero counts and empty states rather than sample data.

Reporting APIs: `GET /api/reports`, `GET /api/reports/assessments/{id}`, `GET /api/reports/findings/{id}`, the corresponding `/pdf` exports, and `GET /api/reports/export/findings.csv`. Workspace summaries are available at `GET /api/analytics/overview`; paginated and date/category-filtered events are available at `GET /api/activity`. Every endpoint requires an authenticated workspace selection and uses the same workspace membership validation as the rest of the application.

### Deployment guidance

For production, set `APP_ENV=production`, a unique high-entropy `AUTH_SECRET_KEY` of at least 32 characters, `AUTH_COOKIE_SECURE=true`, and comma-separated exact `CORS_ORIGINS` entries using HTTPS origins only (for example `https://app.example.org`). Wildcards, localhost, paths, credentials, and HTTP origins are rejected. Terminate HTTPS at a trusted deployment boundary and configure the frontend `VITE_API_BASE_URL` to the HTTPS API origin. Keep backend secrets in the deployment secret manager; never place AI keys in frontend build variables.

The app currently uses SQLite. It is suitable for local development and small single-instance deployments, but production concurrency, backup, durability, and multi-instance needs may require PostgreSQL. That change would need a separately planned migration and deployment review; it is not part of this phase. The health endpoint verifies application/database availability, but no deployment has been performed or production environment verified.

### Migration review

The existing Alembic chain remains additive through `0011_learning_legacy_lessons`. Revision `0011` reconciles the legacy learning JSON field if a local schema is missing it; clean databases already containing the field are unchanged by that revision. Revisions `0003`–`0007` add identity, session-token, audit/authorization, asset/scope, and evidence-expiry foundations; `0008` adds persistent learning; `0009` adds assessments and findings; `0010` marks user-supplied CWE references unverified. Migration tests exercise empty and populated temporary SQLite databases. After reviewing the pending chain, apply migrations manually from `backend/`:

```sh
.venv/bin/python -m alembic upgrade head
```

This command is intentionally not run against the local database during this phase.

### Verification commands

```sh
cd backend && .venv/bin/python -m pytest
cd ../frontend && npm run build
node --experimental-strip-types --test tests/*.test.mjs
cd .. && git diff --check
```

The frontend package currently has no `npm test` script; the two existing frontend test files run with Node's built-in test runner. No live provider calls, scans, DNS lookups, or external target requests are part of verification.
