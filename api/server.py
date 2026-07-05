import logging
import uvicorn
from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from backend import settings
from database.base import init_db, close_db, get_db
from api.router import router

# Setup logging
logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(name)s: %(message)s"
)
logger = logging.getLogger(__name__)

app = FastAPI(
    title="ArchGuard Registry & Governance Service API",
    description="REST API for ArchGuard architecture reviews persistence, risk tracking, and analytics",
    version="1.0.0"
)

# Enable CORS for frontend flexibility
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

# Register routes
app.include_router(router)

@app.on_event("startup")
async def startup_event():
    logger.info("Starting ArchGuard Registry & Governance Service Backend...")
    try:
        await init_db()
        logger.info("Database initialized successfully.")
    except Exception as exc:
        logger.critical("Could not initialize database: %s", exc)

@app.on_event("shutdown")
async def shutdown_event():
    logger.info("Shutting down ArchGuard Registry & Governance Service Backend...")
    await close_db()

@app.get("/api/v1/health")
async def health_check():
    """Health check endpoint checking database connectivity."""
    db_status = "disconnected"
    try:
        db = get_db()
        if db is not None:
            # Ping the database to check connectivity
            await db.command("ping")
            db_status = "connected"
    except Exception as exc:
        logger.error("Database connection check failed: %s", exc)

    return {
        "database": db_status,
        "service": "healthy",
        "version": "1.0"
    }

if __name__ == "__main__":
    uvicorn.run(
        "server:app",
        host=settings.HOST,
        port=settings.PORT,
        reload=settings.DEBUG
    )
