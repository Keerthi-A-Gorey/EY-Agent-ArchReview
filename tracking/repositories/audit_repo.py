import logging
from datetime import datetime
from typing import List, Optional, Dict, Any
from bson import ObjectId
from database.base import get_db
from tracking.repositories.project_repo import serialize_doc

logger = logging.getLogger(__name__)

class AuditRepository:
    @property
    def collection(self):
        return get_db().audit_logs

    async def create(self, user: str, action: str, project_id: Optional[str] = None, details: Optional[Dict[str, Any]] = None) -> dict:
        doc = {
            "timestamp": datetime.utcnow(),
            "user": user,
            "action": action,
            "project_id": project_id,
            "details": details or {}
        }
        result = await self.collection.insert_one(doc)
        doc["_id"] = result.inserted_id
        return serialize_doc(doc)

    async def list_logs(self, project_id: Optional[str] = None, limit: int = 1000) -> List[dict]:
        query = {}
        if project_id:
            query["project_id"] = project_id
        
        cursor = self.collection.find(query).sort("timestamp", -1).limit(limit)
        docs = await cursor.to_list(length=limit)
        return [serialize_doc(d) for d in docs]

    async def delete_all_by_project(self, project_id: str) -> int:
        result = await self.collection.delete_many({"project_id": project_id})
        return result.deleted_count
