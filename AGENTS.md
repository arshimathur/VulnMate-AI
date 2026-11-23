# VulnMate AI

An AI-powered vulnerability discovery,
analysis, remediation and cybersecurity
learning platform.

## Technology Stack
- React + TypeScript + Vite
- Tailwind CSS
- Python + FastAPI
- SQLite
- SQLAlchemy
- Alembic
- LLM API integration

## Architecture
- Modular monolith
- REST API
- Separate AI and scanning services
- Clean frontend/backend separation

## Security
- Authorized scanning only
- Target scope validation
- Isolated scanner execution
- No arbitrary AI command execution
- Secure file handling
- Audit logging

## Development Rules
- No Docker initially.
- Support Apple Silicon.
- Build incrementally.
- Inspect existing files before editing.
- Run tests after implementation.
- Explain significant changes.
- Never expose API keys.
- Ask before major architectural changes.

## Current Milestone
Build the initial full-stack foundation.
Do not implement scanning or AI integration yet.