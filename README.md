# VulnMate AI

VulnMate AI is an AI-powered security workspace. Milestone 1 provides the responsive web application foundation, a FastAPI service, and a SQLite/SQLAlchemy database health check. AI integration and vulnerability scanning are intentionally out of scope.

## Requirements

- macOS (Apple Silicon supported)
- Node.js 20.19+ or 22.12+ (Node.js 24 works)
- Python 3.11+
- Git

If these tools are missing, install Homebrew from <https://brew.sh>, then run:

```sh
xcode-select --install
brew install node python@3.11 git
```

Check your tools with `node --version`, `npm --version`, `python3 --version`, and `git --version`.

## Configure

From the repository root:

```sh
cp .env.example backend/.env
cp .env.example frontend/.env
```

The frontend only needs `VITE_API_BASE_URL`. The backend reads `APP_NAME`, `API_PREFIX`, `CORS_ORIGINS`, and `DATABASE_URL` from `backend/.env`. The default database is created as `backend/vulnmate.db`. `.env` files and local databases are excluded by Git.

## Start the backend

In one terminal, from the repository root:

```sh
cd backend
python3 -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements.txt
alembic upgrade head
uvicorn app.main:app --reload
```

The API is at <http://localhost:8000>; interactive API documentation is at <http://localhost:8000/docs>. `GET /api/health` reports API and database status. The initial migration history is ready for future schema additions; no business tables are created yet.

## Start the frontend

In a second terminal, from the repository root:

```sh
cd frontend
npm install
npm run dev
```

Open <http://localhost:5173>. The dashboard checks the API at startup and every 30 seconds. When the backend is stopped, its connection indicator reports that state.

## Verify

```sh
cd frontend && npm run build
cd ../backend && python -m pytest
```

The backend test exercises the health endpoint and a real SQL query against an isolated in-memory SQLite database.
