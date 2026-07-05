import os
import json
import uuid
import logging
import hashlib
from pathlib import Path
from datetime import datetime
from tracking.services.analysis_service import AnalysisService
from tracking.services.project_service import ProjectService
from database.base import get_db

logger = logging.getLogger(__name__)

STORAGE_DIR = Path("storage")
DIAGRAMS_DIR = STORAGE_DIR / "diagrams"
QUEUE_DIR = STORAGE_DIR / "queue"

# Create storage directories
DIAGRAMS_DIR.mkdir(parents=True, exist_ok=True)
QUEUE_DIR.mkdir(parents=True, exist_ok=True)

async def publish_review_event(
    project_name: str,
    raw_report: dict,
    diagram_filename: str,
    diagram_bytes: bytes,
    uploaded_by: str = "anonymous",
    schema_version: str = "1.0.0"
) -> bool:
    """Publishes a completed Review JSON and diagram image to the tracking service.
    
    This function runs in the background. If the database is unavailable,
    it automatically serializes and queues the review locally for later sync.
    """
    logger.info("Publishing review event for project '%s'", project_name)
    
    # 1. Generate unique file reference & save diagram image to disk
    proj_slug = "".join([c if c.isalnum() else "_" for c in project_name]).lower()
    unique_id = uuid.uuid4().hex[:8]
    
    # Calculate SHA256 of diagram bytes
    diagram_sha = hashlib.sha256(diagram_bytes).hexdigest() if diagram_bytes else ""
    
    safe_filename = f"{proj_slug}_{unique_id}_{diagram_filename}"
    diagram_path = DIAGRAMS_DIR / safe_filename
    
    try:
        if diagram_bytes:
            with open(diagram_path, "wb") as f:
                f.write(diagram_bytes)
            logger.info("Saved diagram image to %s", diagram_path)
    except Exception as e:
        logger.error("Failed to save diagram image to filesystem: %s", e)
        # Use fallback if unable to save
        diagram_path = Path("ui/sample_secure.png")

    # 2. Inject schema_version in raw_report for schema versioning support
    raw_report["schema_version"] = schema_version
    
    # 3. Call Tracking API / Service
    try:
        # Check if database is connected
        db = get_db()
        if db is None:
            raise ConnectionError("Database connection is not initialized")
            
        # Try pinging
        await db.command("ping")
        
        # Instantiate services
        project_service = ProjectService()
        analysis_service = AnalysisService()
        
        # Resolve project by name
        project = await project_service.get_project_by_name(project_name)
        if not project:
            # Create project automatically
            project = await project_service.create_project(
                name=project_name,
                description=f"Auto-created during analysis upload of project {project_name}",
                user=uploaded_by
            )
        
        # Upload analysis
        await analysis_service.upload_analysis(
            project_id=project["_id"],
            raw_report=raw_report,
            diagram_filename=diagram_filename,
            diagram_reference=str(diagram_path.as_posix()),
            diagram_sha256=diagram_sha,
            uploaded_by=uploaded_by
        )
        logger.info("Successfully persisted review to tracking registry database.")
        return True
        
    except Exception as exc:
        logger.warning(
            "Tracking database/service is unavailable. Queuing analysis locally for sync. Error: %s", exc
        )
        # Queue review locally
        queue_item = {
            "project_name": project_name,
            "raw_report": raw_report,
            "diagram_filename": diagram_filename,
            "diagram_bytes_hex": diagram_bytes.hex() if diagram_bytes else "",
            "uploaded_by": uploaded_by,
            "schema_version": schema_version,
            "timestamp": datetime.utcnow().isoformat()
        }
        
        queue_filename = f"queued_{proj_slug}_{datetime.utcnow().strftime('%Y%m%d%H%M%S')}_{unique_id}.json"
        queue_filepath = QUEUE_DIR / queue_filename
        
        try:
            with open(queue_filepath, "w", encoding="utf-8") as f:
                json.dump(queue_item, f, indent=2)
            logger.info("Queued review details to %s", queue_filepath)
        except Exception as queue_err:
            logger.critical("Could not queue review file to disk! Data loss risk! Error: %s", queue_err)
            
        return False

async def sync_queued_reviews() -> int:
    """Attempts to synchronize locally queued reviews with MongoDB."""
    if not os.path.exists(QUEUE_DIR):
        return 0
        
    db = get_db()
    if db is None:
        return 0
        
    try:
        await db.command("ping")
    except Exception:
        return 0
        
    synced_count = 0
    for file in os.listdir(QUEUE_DIR):
        if file.startswith("queued_") and file.endswith(".json"):
            filepath = QUEUE_DIR / file
            try:
                with open(filepath, "r", encoding="utf-8") as f:
                    item = json.load(f)
                
                diagram_bytes = bytes.fromhex(item.get("diagram_bytes_hex", "")) if item.get("diagram_bytes_hex") else b""
                
                # Try publishing again
                success = await publish_review_event(
                    project_name=item["project_name"],
                    raw_report=item["raw_report"],
                    diagram_filename=item["diagram_filename"],
                    diagram_bytes=diagram_bytes,
                    uploaded_by=item.get("uploaded_by", "anonymous"),
                    schema_version=item.get("schema_version", "1.0.0")
                )
                
                if success:
                    os.remove(filepath)
                    synced_count += 1
                    logger.info("Synchronized and removed queued review: %s", file)
            except Exception as e:
                logger.error("Failed to sync queued file %s: %s", file, e)
                
    return synced_count
