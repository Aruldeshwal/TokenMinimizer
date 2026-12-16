# Environment Setup

## 1. Prerequisites

| Tool | Version | Notes |
|---|---|---|
| Python | 3.11+ | `python --version` |
| Node.js | 20 LTS or newer | `node --version` |
| npm | 10+ | Ships with Node 20 |
| GNU Make | optional | Windows: use `make` from Git Bash/WSL, or run the commands directly |
| Git | any recent | |

No AWS account, Docker, or database server is required. SQLite is embedded.

## 2. Clone and Install

```bash
git clone <repository-url>
cd TokenMinimizer

# backend
python -m venv backend/.venv
source backend/.venv/bin/activate        # Windows PowerShell: backend\.venv\Scripts\Activate.ps1
pip install -r backend/requirements.txt

# frontend
cd frontend && npm install && cd ..
```

Or with Make:

```bash
make install
```

## 3. Environment Variables

Copy `backend/.env.example` to `backend/.env`. The defaults work out of the box.

```env
DATA_DIR=./data
DATABASE_URL=sqlite:///./state/finops.db
CORS_ORIGINS=http://localhost:3000
PROMPT_HASH_SALT=dev-salt-change-me
RULES_CONFIG=./config/rules.yaml
WINDOW_DAYS=30
SEED=42
```

Frontend: `frontend/.env.local`

```env
NEXT_PUBLIC_API_BASE_URL=http://localhost:8000/api/v1
```

Rules:

- `.env` and `.env.local` are gitignored. Never commit them.
- `PROMPT_HASH_SALT` must be changed for anything beyond local use. The generator and the gateway fixture builder share it so hashes are reproducible.
- `DATABASE_URL` accepts any SQLAlchemy PostgreSQL URL (`postgresql://user:pass@host:5432/finops`); no code changes needed.

## 4. Generate Data and Start the Backend

```bash
cd backend
python scripts/generate_mock_data.py
uvicorn main:app --reload --port 8000
```

Paths inside `backend/.env` are resolved relative to the `backend/` directory when running from there, or relative to `DATA_DIR` when running from the repo root. Use one convention consistently: `make api` runs from `backend/`.

Verify:

```bash
curl http://localhost:8000/healthz
curl -X POST http://localhost:8000/api/v1/ingest/run
```

Interactive API docs: `http://localhost:8000/docs`.

## 5. Start the Frontend

```bash
cd frontend
npm run dev
```

Open `http://localhost:3000`. If the database is empty, the page shows the empty state with a `Run analysis` button.

## 6. One Command Demo

```bash
make demo
```

This:

1. Installs dependencies if missing.
2. Generates the dataset if `data/` is empty.
3. Starts the API on `:8000` and the web app on `:3000`.
4. Runs ingestion once.
5. Seeds the demo decisions (`backend/scripts/seed_decisions.py`).
6. Prints both URLs.

`make demo` is idempotent: running it twice does not duplicate data, recommendations, or decisions.

## 7. Tests and Lint

```bash
make test          # pytest backend/tests -q
make lint          # ruff check backend + tsc --noEmit in frontend
cd frontend && npm run build
```

## 8. Windows Notes

PowerShell activation:

```powershell
backend\.venv\Scripts\Activate.ps1
```

If script execution is blocked:

```powershell
Set-ExecutionPolicy -Scope Process -ExecutionPolicy Bypass
```

If `make` is unavailable, run the underlying commands:

```powershell
python -m venv backend\.venv
backend\.venv\Scripts\pip install -r backend\requirements.txt
cd backend
..\backend\.venv\Scripts\python.exe scripts\generate_mock_data.py
..\backend\.venv\Scripts\python.exe -m uvicorn main:app --reload --port 8000
```

SQLite file locks on Windows: run ingestion from one process only. If a run fails with "database is locked", stop the API, delete `state/finops.db`, and restart.

## 9. Ports

| Service | Port | Override |
|---|---|---|
| FastAPI | 8000 | `uvicorn main:app --port <port>` and update `NEXT_PUBLIC_API_BASE_URL` |
| Next.js | 3000 | `npm run dev -- -p <port>` and update `CORS_ORIGINS` |

Check a port before starting (Windows): `netstat -ano | findstr :8000`.

## 10. Troubleshooting

| Symptom | Cause | Fix |
|---|---|---|
| `ModuleNotFoundError: duckdb` | Wrong interpreter / venv not active | Activate the venv; `which python` should point into `.venv` |
| `PROMPT_HASH_SALT is required` | Running with a non-dev environment and no salt | Set `PROMPT_HASH_SALT` in `backend/.env` |
| Frontend fetches 404 | `NEXT_PUBLIC_API_BASE_URL` missing `/api/v1` | Fix `frontend/.env.local` and restart dev server |
| CORS error in console | Origin not in `CORS_ORIGINS` | Add the exact origin (scheme + host + port) |
| `database is locked` | Two processes writing SQLite | Stop the second process or reset `state/` |
| Dataset totals off | Generator tuned incorrectly | `pytest backend/tests/test_generator.py -q` shows which target failed |
| Port in use | Another process | Change port or stop the process |
| `npm run build` type error | API shape changed | Update `frontend/types/finops.ts` from `api_contract.md` |

## 11. Clean Reset

```bash
# state only (keeps data)
rm -f state/finops.db

# data only (keeps decisions and IDs stable)
rm -rf data && make data

# everything
rm -rf data state/*.db
```

On Windows PowerShell, use `Remove-Item -Recurse -Force data, state\finops.db`.
