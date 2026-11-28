
import re

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app.core.config import settings
from app.api.routes import users
from app.api.routes.chat import router as chat_router
from app.api.routes.documents import router as documents_router
from app.api.v1 import rag
from app.api.v1 import summarization


app = FastAPI(
    title="AI Engineering Lab",
    description="AI Engineering practice platform",
    version="1.0.0",
)


# ==========================================
# CORS CONFIGURATION
# ==========================================

allowed_origins = [
    origin.strip().rstrip("/")
    for origin in settings.CORS_ALLOWED_ORIGINS.split(",")
    if origin.strip()
]

cors_regex = settings.CORS_ALLOWED_ORIGIN_REGEX or None

app.add_middleware(
    CORSMiddleware,
    allow_origins=allowed_origins,
    allow_origin_regex=cors_regex,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


# ==========================================
# TEMPORARY CORS DIAGNOSTICS
# ==========================================

test_origin = (
    "https://ai-engineering-lab01-dlvydapwe-mohammad-farials-projects.vercel.app"
)

cors_pattern = re.compile(cors_regex) if cors_regex else None

print("\n========== RAILWAY CORS DIAGNOSTICS ==========")
print("ALLOWED ORIGINS:", allowed_origins)
print("ALLOWED REGEX:", repr(cors_regex))
print("CURRENT VERCEL ORIGIN:", test_origin)
print("EXPLICITLY ALLOWED:", test_origin in allowed_origins)
print(
    "REGEX MATCH:",
    bool(cors_pattern and cors_pattern.fullmatch(test_origin)),
)
print(
    "EXPECTED TO BE ALLOWED:",
    test_origin in allowed_origins
    or bool(cors_pattern and cors_pattern.fullmatch(test_origin)),
)
print("===============================================\n")


# ==========================================
# API ROUTERS
# ==========================================

app.include_router(users.router)
app.include_router(chat_router)
app.include_router(documents_router)
app.include_router(rag.router)
app.include_router(summarization.router)


# ==========================================
# HEALTH ENDPOINTS
# ==========================================

@app.get("/")
async def root():
    return {
        "project": "AI Engineering Lab",
        "status": "running",
    }


@app.get("/health")
async def health():
    return {
        "status": "healthy",
    }
