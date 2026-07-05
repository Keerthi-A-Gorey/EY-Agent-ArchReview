import logging
from typing import List, Optional, Dict, Any
from tracking.repositories.project_repo import ProjectRepository
from tracking.services.audit_service import AuditService

logger = logging.getLogger(__name__)

class ProjectService:
    def __init__(self):
        self.repo = ProjectRepository()
        self.audit_service = AuditService()

    async def create_project(self, name: str, description: Optional[str] = None, metadata: Optional[Dict[str, Any]] = None, user: str = "system") -> dict:
        existing = await self.repo.get_by_name(name)
        if existing:
            raise ValueError(f"Project with name '{name}' already exists")
        
        project = await self.repo.create(name=name, description=description, metadata=metadata)
        await self.audit_service.log(
            user=user,
            action="CREATE_PROJECT",
            project_id=project["_id"],
            details={"name": name, "description": description or ""}
        )
        return project

    async def get_project(self, project_id: str) -> Optional[dict]:
        return await self.repo.get_by_id(project_id)

    async def get_project_by_name(self, name: str) -> Optional[dict]:
        return await self.repo.get_by_name(name)

    async def list_projects(self, search: Optional[str] = None, status: Optional[str] = "active") -> List[dict]:
        return await self.repo.list_projects(search=search, status=status)

    async def rename_project(self, project_id: str, new_name: str, user: str = "system") -> dict:
        project = await self.repo.get_by_id(project_id)
        if not project:
            raise ValueError("Project not found")
        
        if project["name"] == new_name:
            return project

        existing = await self.repo.get_by_name(new_name)
        if existing:
            raise ValueError(f"Project with name '{new_name}' already exists")

        old_name = project["name"]
        updated_project = await self.repo.update(project_id, {"name": new_name})
        await self.audit_service.log(
            user=user,
            action="RENAME_PROJECT",
            project_id=project_id,
            details={"old_name": old_name, "new_name": new_name}
        )
        return updated_project

    async def archive_project(self, project_id: str, user: str = "system") -> dict:
        project = await self.repo.get_by_id(project_id)
        if not project:
            raise ValueError("Project not found")

        updated_project = await self.repo.update(project_id, {"status": "archived"})
        await self.audit_service.log(
            user=user,
            action="ARCHIVE_PROJECT",
            project_id=project_id,
            details={"name": project["name"]}
        )
        return updated_project

    async def restore_project(self, project_id: str, user: str = "system") -> dict:
        project = await self.repo.get_by_id(project_id)
        if not project:
            raise ValueError("Project not found")

        updated_project = await self.repo.update(project_id, {"status": "active"})
        await self.audit_service.log(
            user=user,
            action="RESTORE_PROJECT",
            project_id=project_id,
            details={"name": project["name"]}
        )
        return updated_project

    async def delete_project_permanent(self, project_id: str, user: str = "system") -> bool:
        project = await self.repo.get_by_id(project_id)
        if not project:
            raise ValueError("Project not found")

        # Cascade delete analyses
        from tracking.repositories.analysis_repo import AnalysisRepository
        analyses_deleted = await AnalysisRepository().delete_all_by_project(project_id)

        # Cascade delete risks
        from tracking.repositories.risk_repo import RiskRepository
        risks_deleted = await RiskRepository().delete_all_by_project(project_id)

        # Cascade delete audit logs
        from tracking.repositories.audit_repo import AuditRepository
        logs_deleted = await AuditRepository().delete_all_by_project(project_id)

        # Delete project itself
        deleted = await self.repo.delete(project_id)

        logger.info(
            "Permanently deleted project %s. Deleted %d analyses, %d risks, %d logs.",
            project_id, analyses_deleted, risks_deleted, logs_deleted
        )
        return deleted
