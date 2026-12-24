from contextlib import asynccontextmanager

from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware

from app.api.analysis import router as analysis_router
from app.api.github import router as github_router
from app.api.indexing import router as indexing_router
from app.api.rag import router as rag_router
from app.api.repositories import router as repositories_router
from app.config import ENABLE_API_DOCS, FRONTEND_URL
from app.db import initialize_database
from app.services.repository_service import cleanup_stale_staging_dirs


@asynccontextmanager
async def lifespan(_app: FastAPI):
    initialize_database()
    cleanup_stale_staging_dirs()
    yield


app = FastAPI(
    title="DevLens AI API",
    description="AI-powered codebase intelligence platform",
    version="1.0.0",
    lifespan=lifespan,
    docs_url="/docs" if ENABLE_API_DOCS else None,
    redoc_url="/redoc" if ENABLE_API_DOCS else None,
    openapi_url="/openapi.json" if ENABLE_API_DOCS else None,
)

allowed_origins = list(dict.fromkeys([FRONTEND_URL, "http://localhost:3000"]))

app.add_middleware(
    CORSMiddleware,
    allow_origins=allowed_origins,
    allow_credentials=True,
    allow_methods=["GET", "POST", "DELETE", "OPTIONS"],
    allow_headers=["Content-Type", "Accept"],
)


@app.middleware("http")
async def add_security_headers(request: Request, call_next):
    response = await call_next(request)
    response.headers["X-Content-Type-Options"] = "nosniff"
    response.headers["X-Frame-Options"] = "DENY"
    response.headers["Referrer-Policy"] = "strict-origin-when-cross-origin"
    if request.url.path.startswith("/api/"):
        response.headers["Cache-Control"] = "no-store"
    return response


app.include_router(github_router)
app.include_router(repositories_router)
app.include_router(indexing_router)
app.include_router(rag_router)
app.include_router(analysis_router)


@app.get("/")
def home():
    return {"status": "ok"}


@app.get("/health")
def health_check():
    return {"status": "healthy"}
