# Repolense frontend

React + Vite dashboard for the FastAPI repository analyzer. The app analyzes public GitHub repositories on demand and does not store results.

## Run locally

Start the backend in one terminal:

```powershell
cd backend
python -m pip install -r requirements.txt
python -m uvicorn app.main:app --reload
```

Start the frontend in another terminal:

```powershell
cd frontend
npm install
npm run dev
```

Open the Vite URL (normally `http://localhost:5173`). In development, Vite proxies `/api` requests to `http://127.0.0.1:8000`.

For local backend settings, provide `GITHUB_TOKEN` and `CORS_ORIGINS` as environment variables or in an untracked repository-root `.env` file. Do not commit `.env`. To use a different backend origin, set `VITE_API_BASE_URL` in `frontend/.env`. Keep GitHub credentials on the backend; never put tokens in `VITE_*` variables.

## Deploy on Vercel

This repository contains separate Vite and FastAPI applications. Create two Vercel projects from the same GitHub repository:

1. **Frontend project:** set the Root Directory to `frontend`. Vercel uses `npm run build` and `dist`. Set `VITE_API_BASE_URL` to the deployed backend origin, such as `https://your-backend.vercel.app`.
2. **Backend project:** set the Root Directory to `backend`. Vercel detects the FastAPI app in `app/main.py`. Set `CORS_ORIGINS` to the exact frontend origin, such as `https://your-frontend.vercel.app`. Set `GITHUB_TOKEN` in backend project settings if you want authenticated GitHub API requests and higher rate limits.

Set environment variables for the Production environment and redeploy after changing them. For Vercel preview deployments, add their frontend origin to the backend's `CORS_ORIGINS` as needed. Never put `GITHUB_TOKEN` in the frontend project or a `VITE_*` variable.

## Verify

```powershell
npm run lint
npm run build
```

The dashboard submits `POST /api/repositories/analyze/code` and displays repository metadata, a multi-language source-file inventory, supported dependency manifests, per-file Python analysis, and database evidence. The Architecture tab shows a language-aware interactive module graph with internal import/path relationships and likely entry-point candidates for recognized programming languages. Detailed AST analysis remains Python-specific. The graph includes directed edges, highlighted entry points, zoom and fit controls, clickable module details, and the relationship list. Database results are static evidence only; live connectivity is not verified.
