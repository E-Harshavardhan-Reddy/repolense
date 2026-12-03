from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app.config import settings
from app.routers import repositories


app = FastAPI(
    title="Repolense",
    description="Static analysis for public GitHub repositories.",
    version="1.0.0"
)


app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.CORS_ORIGINS,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


app.include_router(repositories.router)


@app.get("/")
def home():
    return {
        "message": "Welcome to Repolense",
        "status": "Running"
    }


@app.get("/api/health")
def health_check():
    return {
        "status": "healthy",
        "application": "Repolense"
    }