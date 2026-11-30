from pathlib import Path
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
import time
from contextlib import asynccontextmanager

from fastapi import Depends, FastAPI, HTTPException, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from sqlalchemy import text
from sqlalchemy.orm import Session

from app.api import auth as auth_routes
from app.api import chat as chat_routes
from app.api import documents as document_routes
from app.api import search as search_routes
from app.core.config import settings
from app.core.logging_config import get_logger, new_request_id, setup_logging
from app.db import models  
from app.db.database import Base, engine, get_db

setup_logging(settings.log_level)
logger = get_logger("app.request")


@asynccontextmanager
async def lifespan(app: FastAPI):
    settings.storage_dir.mkdir(parents=True, exist_ok=True)
    Base.metadata.create_all(bind=engine)
    yield


app = FastAPI(title=settings.app_name, lifespan=lifespan)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
    expose_headers=["X-Request-ID"],
)

app.include_router(auth_routes.router)
app.include_router(document_routes.router)
app.include_router(search_routes.router)
app.include_router(chat_routes.router)


@app.middleware("http")
async def log_requests(request: Request, call_next):
    request_id = new_request_id()
    started = time.perf_counter()
    try:
        response = await call_next(request)
    except Exception:
        logger.exception(
            "request failed: method=%s path=%s", request.method, request.url.path
        )
        response = JSONResponse(
            status_code=500, content={"detail": "Internal server error"}
        )
    duration_ms = (time.perf_counter() - started) * 1000
    logger.info(
        "request: method=%s path=%s status=%d duration_ms=%.1f",
        request.method,
        request.url.path,
        response.status_code,
        duration_ms,
    )
    response.headers["X-Request-ID"] = request_id
    return response


@app.get("/health")
def health():
    return {"status": "ok"}


@app.get("/ready")
def ready(db: Session = Depends(get_db)):
    try:
        db.execute(text("SELECT 1"))
    except Exception:
        raise HTTPException(status_code=503, detail="Database not ready")
    return {"status": "ready"}
STATIC_DIR = Path(__file__).parent / "static"


@app.get("/")
def home():
    return FileResponse(STATIC_DIR / "index.html")


app.mount("/static", StaticFiles(directory=STATIC_DIR), name="static")