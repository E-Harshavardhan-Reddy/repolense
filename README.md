# 🔍 Repolense

### Explore Code. Understand Architecture.

Repolense analyzes public GitHub repositories and presents repository metadata, a multi-language source inventory, supported dependency manifests, database signals, and a language-aware module graph. Python also gets detailed AST analysis.

🌐 **Live Application:** [https://repolense-webs.vercel.app/](https://repolense-webs.vercel.app/)

---

## ✨ Key Features

- **Repository Overview** – View repository metadata, language statistics, and source files across recognized programming languages.
- **Python Code Analysis** – Extract functions, classes, imports, and API routes from Python source files.
- **Architecture Visualization** – Explore a language-aware module graph with likely entry points and internal import relationships.
- **Dependency Analysis** – Identify declarations in supported Python, JavaScript/TypeScript, Go, Rust, Java, PHP, Ruby, Dart, and .NET manifests.
- **Database Detection** – Identify database libraries, drivers, migration tools, and configuration signals.
- **Configuration Security** – Redact sensitive database configuration values in analysis results.
- **Error Handling** – Handle invalid repository URLs, unsupported repositories, and failed analysis requests with clear error messages.

Analysis is static: it does not execute repository code or verify live database connections. The source inventory recognizes common extensions; non-Python module relationships use import/path heuristics, so dynamic imports and ambiguous matches may be omitted. Dependency results are declarations from supported manifests, not a complete lockfile or transitive dependency resolution.

## 🖥️ Application Preview

Visit the live application to explore its interface and analyze a public GitHub repository.

**Live Demo:** [Open Repolense](https://repolense-webs.vercel.app/)

## 🛠️ Technology Stack

| Technology | Purpose |
|---|---|
| React | Frontend development |
| Vite | Frontend build tool |
| React Flow | Interactive architecture visualization |
| Python | Backend development |
| FastAPI | REST API development |
| GitHub API | Repository data retrieval |

## ⚙️ How It Works

1. Enter a public GitHub repository URL.
2. Repolense validates the repository URL.
3. The backend retrieves repository information and source files for recognized languages.
4. Static analysis extracts code structure, dependencies, database signals, and module relationships.
5. The frontend presents the analysis results through structured views and an interactive architecture graph.

## 🚀 Run Locally

### Prerequisites

- Python 3.10+
- Node.js and npm
- Git

### 1. Clone the Repository

```bash
git clone https://github.com/YOUR_USERNAME/repolense.git
cd repolense
```

### 2. Start the Backend

Open a terminal from the project root:

```powershell
cd backend
python -m pip install -r requirements.txt
python -m uvicorn app.main:app --reload --port 8000
```

Backend URL: `http://localhost:8000`

API documentation: `http://localhost:8000/docs`

### 3. Start the Frontend

Open another terminal from the project root:

```powershell
cd frontend
npm ci
npm run dev
```

Frontend URL: `http://localhost:5173`

During local development, Vite proxies `/api` requests to the backend on port 8000.

## 🔑 Environment Configuration

A GitHub personal access token is optional. It can improve GitHub API rate limits.

Configure it in the backend environment:

```env
GITHUB_TOKEN=your_github_token
```

Keep credentials on the backend. Never expose GitHub tokens through frontend environment variables such as `VITE_*`.

## 📡 API Reference

| Method | Endpoint | Description |
|---|---|---|
| GET | `/api/health` | Backend health check |
| POST | `/api/repositories/analyze/code` | Analyze a GitHub repository |

The code-analysis response includes `source_analysis.files` and `source_analysis.summary` for the language-neutral inventory, `architecture` for detected-language module relationships, and `python_analysis` for Python-specific AST details.

### Example Request

```json
{
  "repo_url": "https://github.com/psf/requests"
}
```

## 🧪 Testing

### Backend

From the backend directory:

```bash
python -m pip install pytest
python -m pytest -q
```

### Frontend

From the frontend directory:

```bash
npm run lint
npm run build
```

## ☁️ Deployment

Repolense is deployed using **Vercel**, with separate frontend and backend projects.

### Frontend Configuration

- Root Directory: `frontend`
- Framework: Vite
- Environment Variable: `VITE_API_BASE_URL`

### Backend Configuration

- Root Directory: `backend`
- Framework: FastAPI
- Environment Variables:
  - `CORS_ORIGINS`
  - `GITHUB_TOKEN` (optional)

Configure the frontend API URL with the backend HTTPS origin and configure backend CORS with the exact frontend origin.

## ⚠️ Limitations

- Supports public GitHub repositories.
- Performs static analysis without executing repository code.
- Database detection identifies code and configuration signals; it does not verify live database connections.
- Sensitive database configuration values are redacted.
- Analysis history is not persisted.

## 🎯 Project Objective

Understanding an unfamiliar codebase can be time-consuming, especially when a project contains multiple modules, dependencies, and interconnected components.

Repolense aims to simplify this process by automatically extracting meaningful structural information and presenting it in an interactive and developer-friendly interface.

## 👨‍💻 Author

**Harshavardhan Reddy**

GitHub: [YOUR_GITHUB_PROFILE](https://github.com/E-Harshavardhan-Reddy)

---

<p align="center">
  <b>Repolense — Explore Code. Understand Architecture.</b>
</p>
