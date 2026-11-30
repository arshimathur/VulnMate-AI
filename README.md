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
uvicorn app.main:app --reload
```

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

Chat session and message routes remain unchanged. When a real provider is selected, message requests may include `external_data_confirmed: true` after the UI confirmation; the field is optional and ignored by MockProvider. Provider errors map to HTTP 429 for upstream rate limits, 503 for missing/rejected credentials or temporary upstream outages, and 502 for invalid or unexpected provider responses. Responses contain safe messages, not raw SDK details. A bounded recent-message window is sent upstream; the full session remains stored locally.

## Offline tests and production build

```sh
cd backend && .venv/bin/python -m pytest
cd ../frontend && npm run build
```

Provider tests use fake SDK clients and do not consume API credits. The application starts with `AI_PROVIDER=mock` and no keys.

## Explicit cybersecurity benchmark

The benchmark dataset is synthetic. It is never run at startup or in CI. It makes real provider calls and can consume the provider's free quota. Verify model access and remain on the Free tier before running. From `backend/`:

```sh
python -m benchmarks.run --provider gemini --run-live
python -m benchmarks.run --provider groq --run-live
```

`--run-live` is required. Set the provider and its key in `backend/.env` before running. Results are written to the ignored `backend/benchmarks/results/` directory, with credential-shaped strings redacted. Review and score the results using [the benchmark rubric](backend/benchmarks/RUBRIC.md).
