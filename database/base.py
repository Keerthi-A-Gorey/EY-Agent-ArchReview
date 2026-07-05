import logging
from motor.motor_asyncio import AsyncIOMotorClient
from backend import settings

logger = logging.getLogger(__name__)

class MongoDB:
    client: AsyncIOMotorClient = None
    db = None

db_instance = MongoDB()

def get_db():
    return db_instance.db

async def init_db():
    """Initialize MongoDB connection and create required indexes."""
    logger.info("Initializing MongoDB connection to %s", settings.MONGODB_URL)
    db_instance.client = AsyncIOMotorClient(settings.MONGODB_URL)
    db_instance.db = db_instance.client[settings.DB_NAME]
    
    db = db_instance.db
    
    try:
        # projects: name (unique), status
        await db.projects.create_index("name", unique=True)
        await db.projects.create_index("status")
        logger.info("Created indexes for projects collection")
        
        # analyses: project_id, version, timestamp, summary_snapshot.verdict, summary_snapshot.overall_score
        await db.analyses.create_index([("project_id", 1), ("version", 1)], unique=True)
        await db.analyses.create_index("timestamp")
        await db.analyses.create_index("summary_snapshot.verdict")
        await db.analyses.create_index("summary_snapshot.overall_score")
        logger.info("Created indexes for analyses collection")
        
        # tracked_risks: project_id, status, severity, key
        await db.tracked_risks.create_index([("project_id", 1), ("key", 1)], unique=True)
        await db.tracked_risks.create_index("status")
        await db.tracked_risks.create_index("severity")
        logger.info("Created indexes for tracked_risks collection")
        
        # audit_logs: project_id, timestamp
        await db.audit_logs.create_index([("project_id", 1), ("timestamp", -1)])
        await db.audit_logs.create_index("timestamp")
        logger.info("Created indexes for audit_logs collection")
        
    except Exception as e:
        logger.error("Error creating MongoDB indexes: %s", e)
        raise e

async def close_db():
    if db_instance.client:
        db_instance.client.close()
        logger.info("MongoDB connection closed")
