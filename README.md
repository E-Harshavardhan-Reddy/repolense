# Repolense

Repolense analyzes public GitHub repositories and presents repository metadata, Python source analysis, dependencies, database signals, and an interactive module-import graph.

Analysis is static: it does not execute repository code, verify live database connections, or save analysis history. Database configuration values are redacted.

## Features

- Repository metadata and language statistics
- Python functions, classes, imports, and API route extraction
- Architecture graph with entry-point candidates and internal imports
- Dependency declarations grouped by source and environment
- Database libraries, drivers, migration tools, and redacted configuration signals
- Clear error states for invalid URLs and failed analysis requests

## Stack

- Frontend: React, Vite, and React Flow
- Backend: FastAPI and Python
- Repository data: GitHub API

## Run locally

Use separate PowerShell terminals from the project root.

**Backend**

```powershell
cd backend
python -m pip install -r requirements.txt
python -m uvicorn app.main:app --reload --port 8000
```

The backend is available at `http://localhost:8000`. Its health endpoint is `http://localhost:8000/api/health`.

**Frontend**

```powershell
cd frontend
npm ci
npm run dev
```

Open the Vite URL, normally `http://localhost:5173`. During local development, Vite proxies `/api` requests to the backend on port 8000.

`GITHUB_TOKEN` is optional and can improve GitHub API rate limits. Keep it on the backend; never put it in a `VITE_*` variable.

## API

- `GET /api/health` — backend health check
- `POST /api/repositories/analyze/code` — analyze a repository

Example request:

```json
{
  "repo_url": "https://github.com/psf/requests"
}
```

## Tests and frontend build

From `backend`, install the test runner and run the backend suite:

```powershell
python -m pip install pytest
python -m pytest -q
```

From `frontend`, run lint and build:

```powershell
npm run lint
npm run build
```

## Deploy on Vercel

Create two Vercel projects from this GitHub repository:

1. **Frontend:** Root Directory `frontend`, Vite preset. Set `VITE_API_BASE_URL` to the backend's HTTPS origin.
2. **Backend:** Root Directory `backend`, FastAPI preset. Set `CORS_ORIGINS` to the frontend's exact HTTPS origin. Optionally set `GITHUB_TOKEN` in this backend project.

Set variables in the Vercel project settings for Production and redeploy after changing them. Do not add credentials to the frontend project.

## Repository hygiene

The root `.gitignore` was intentionally removed. Do not commit `.env` files, virtual environments, `node_modules`, build output, or credentials. Configure local Git excludes before staging local files.
