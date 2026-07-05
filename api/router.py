import logging
from typing import Optional, List, Dict, Any
from fastapi import APIRouter, HTTPException, Query, File, UploadFile, Response, Body
from pydantic import BaseModel, Field

from tracking.services.project_service import ProjectService
from tracking.services.analysis_service import AnalysisService
from tracking.services.risk_service import RiskService
from tracking.services.audit_service import AuditService
from tracking.services.backup_service import BackupService
from tracking.comparison.comparator import ArchitectureComparator
from analytics.engine import AnalyticsEngine

logger = logging.getLogger(__name__)
router = APIRouter(prefix="/api/v1")

# Instantiate services
project_service = ProjectService()
analysis_service = AnalysisService()
risk_service = RiskService()
audit_service = AuditService()
backup_service = BackupService()
analytics_engine = AnalyticsEngine()

# Pydantic schemas for requests
class CreateProjectRequest(BaseModel):
    name: str = Field(..., min_length=1, max_length=100)
    description: Optional[str] = None
    metadata: Optional[Dict[str, Any]] = None

class RenameProjectRequest(BaseModel):
    name: str = Field(..., min_length=1, max_length=100)

class UpdateProjectRequest(BaseModel):
    name: Optional[str] = None
    description: Optional[str] = None
    status: Optional[str] = None
    metadata: Optional[Dict[str, Any]] = None

# --- PROJECTS ---

@router.post("/projects", status_code=201)
async def create_project(req: CreateProjectRequest, user: str = "system"):
    try:
        return await project_service.create_project(
            name=req.name,
            description=req.description,
            metadata=req.metadata,
            user=user
        )
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))

@router.get("/projects")
async def list_projects(
    search: Optional[str] = None,
    status: str = Query("active", pattern="^(active|archived|all)$")
):
    return await project_service.list_projects(search=search, status=status)

@router.get("/project/{id}")
async def get_project(id: str):
    project = await project_service.get_project(id)
    if not project:
        raise HTTPException(status_code=404, detail="Project not found")
    return project

@router.post("/project/{id}/rename")
async def rename_project(id: str, req: RenameProjectRequest, user: str = "system"):
    try:
        return await project_service.rename_project(id, req.name, user=user)
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))

@router.post("/project/{id}/archive")
async def archive_project(id: str, user: str = "system"):
    try:
        return await project_service.archive_project(id, user=user)
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))

@router.post("/project/{id}/restore")
async def restore_project(id: str, user: str = "system"):
    try:
        return await project_service.restore_project(id, user=user)
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))

@router.delete("/project/{id}", status_code=200)
async def delete_project_permanent(id: str, user: str = "system"):
    try:
        success = await project_service.delete_project_permanent(id, user=user)
        if not success:
            raise HTTPException(status_code=404, detail="Project not found")
        return {"status": "success", "message": "Project permanently deleted with all cascaded history"}
    except ValueError as e:
        raise HTTPException(status_code=404, detail=str(e))

# --- ANALYSES & UPLOADS ---

@router.post("/analysis", status_code=201)
async def upload_analysis(
    report: Dict[str, Any] = Body(..., description="The ArchGuard report JSON"),
    project_id: Optional[str] = Query(None, description="Target Project ID"),
    project_name: Optional[str] = Query(None, description="Target Project Name (created if missing)"),
    diagram_filename: str = Query("architecture.png"),
    diagram_reference: str = Query("/uploads/architecture.png"),
    diagram_sha256: str = Query(""),
    uploaded_by: str = Query("anonymous")
):
    try:
        # Resolve project_id or project_name
        target_project_id = project_id
        if not target_project_id:
            if not project_name:
                raise HTTPException(status_code=400, detail="Must provide either project_id or project_name")
            
            # Find or auto-create project
            project = await project_service.get_project_by_name(project_name)
            if not project:
                project = await project_service.create_project(name=project_name, description="Auto-created during analysis upload", user=uploaded_by)
            target_project_id = project["_id"]

        return await analysis_service.upload_analysis(
            project_id=target_project_id,
            raw_report=report,
            diagram_filename=diagram_filename,
            diagram_reference=diagram_reference,
            diagram_sha256=diagram_sha256,
            uploaded_by=uploaded_by
        )
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))

@router.get("/project/{id}/versions")
async def list_project_versions(id: str):
    return await analysis_service.list_analyses(id)

@router.get("/project/{id}/latest")
async def get_latest_version(id: str):
    latest = await analysis_service.get_latest_analysis(id)
    if not latest:
        raise HTTPException(status_code=404, detail="No analyses found for this project")
    return latest

@router.delete("/analysis/{id}", status_code=200)
async def delete_analysis(id: str, user: str = "system"):
    success = await analysis_service.delete_analysis(id, user=user)
    if not success:
        raise HTTPException(status_code=404, detail="Analysis not found")
    return {"status": "success", "message": "Analysis version deleted successfully"}


# --- COMPARISON ---

@router.get("/compare")
async def compare_versions(
    project_id: str = Query(..., description="Project ID"),
    v1: int = Query(..., description="First version number"),
    v2: int = Query(..., description="Second version number")
):
    a1 = await analysis_service.get_analysis_by_version(project_id, v1)
    if not a1:
        raise HTTPException(status_code=404, detail=f"Analysis version {v1} not found")
        
    a2 = await analysis_service.get_analysis_by_version(project_id, v2)
    if not a2:
        raise HTTPException(status_code=404, detail=f"Analysis version {v2} not found")

    return ArchitectureComparator.compare_versions(a1, a2)

# --- RISKS ---

@router.get("/risks")
async def list_risks(
    project_id: Optional[str] = None,
    status: Optional[str] = Query(None, pattern="^(NEW|OPEN|RESOLVED|RECURRING)$"),
    severity: Optional[str] = Query(None, pattern="^(CRITICAL|HIGH|MEDIUM|LOW|INFO)$")
):
    return await risk_service.list_risks(project_id=project_id, status=status, severity=severity)

# --- ANALYTICS DASHBOARD ---

@router.get("/dashboard")
async def get_dashboard(project_id: Optional[str] = None):
    return await analytics_engine.get_dashboard_metrics(project_id=project_id)

# --- BACKUP IMPORT/EXPORT ---

@router.get("/project/{id}/export")
async def export_project(id: str, user: str = "system"):
    try:
        zip_bytes = await backup_service.export_project(id, user=user)
        return Response(
            content=zip_bytes,
            media_type="application/zip",
            headers={"Content-Disposition": f"attachment; filename=project_backup_{id}.zip"}
        )
    except ValueError as e:
        raise HTTPException(status_code=404, detail=str(e))
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Export failed: {e}")

@router.post("/project/import")
async def import_project(file: UploadFile = File(...), user: str = "system"):
    try:
        zip_bytes = await file.read()
        return await backup_service.import_project(zip_bytes, user=user)
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Import failed: {e}")

# --- AUDIT LOGS ---

@router.get("/audit")
async def list_audit_logs(project_id: Optional[str] = None, limit: int = 100):
    return await audit_service.list_logs(project_id=project_id, limit=limit)
