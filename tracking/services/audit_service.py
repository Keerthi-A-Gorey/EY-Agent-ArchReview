import logging
from typing import Optional, Dict, Any, List
from tracking.repositories.audit_repo import AuditRepository

logger = logging.getLogger(__name__)

class AuditService:
    def __init__(self):
        self.repo = AuditRepository()

    async def log(self, user: str, action: str, project_id: Optional[str] = None, details: Optional[Dict[str, Any]] = None) -> dict:
        """Create a new audit log entry."""
        logger.info("Audit log: user=%s, action=%s, project=%s", user, action, project_id)
        return await self.repo.create(user=user, action=action, project_id=project_id, details=details)

    async def list_logs(self, project_id: Optional[str] = None, limit: int = 1000) -> List[dict]:
        """List audit log entries."""
        return await self.repo.list_logs(project_id=project_id, limit=limit)
