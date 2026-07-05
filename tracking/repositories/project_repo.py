import logging
from datetime import datetime
from typing import List, Optional, Dict, Any
from bson import ObjectId
from database.base import get_db

logger = logging.getLogger(__name__)

def serialize_doc(doc: Optional[dict]) -> Optional[dict]:
    if not doc:
        return None
    d = dict(doc)
    if "_id" in d:
        d["_id"] = str(d["_id"])
    return d

class ProjectRepository:
    def __init__(self):
        # Collections are obtained dynamically to ensure they use the initialized DB
        pass

    @property
    def collection(self):
        return get_db().projects

    async def create(self, name: str, description: Optional[str] = None, metadata: Optional[Dict[str, Any]] = None) -> dict:
        now = datetime.utcnow()
        doc = {
            "name": name,
            "description": description or "",
            "status": "active",
            "created_at": now,
            "updated_at": now,
            "metadata": metadata or {}
        }
        result = await self.collection.insert_one(doc)
        doc["_id"] = result.inserted_id
        return serialize_doc(doc)

    async def get_by_id(self, project_id: str) -> Optional[dict]:
        try:
            doc = await self.collection.find_one({"_id": ObjectId(project_id)})
            return serialize_doc(doc)
        except Exception:
            # Fallback if project_id is not a valid ObjectId
            doc = await self.collection.find_one({"_id": project_id})
            return serialize_doc(doc)

    async def get_by_name(self, name: str) -> Optional[dict]:
        doc = await self.collection.find_one({"name": name})
        return serialize_doc(doc)

    async def list_projects(self, search: Optional[str] = None, status: Optional[str] = "active") -> List[dict]:
        query = {}
        if status and status != "all":
            query["status"] = status
        
        if search:
            query["name"] = {"$regex": search, "$options": "i"}

        cursor = self.collection.find(query).sort("name", 1)
        docs = await cursor.to_list(length=1000)
        return [serialize_doc(d) for d in docs]

    async def update(self, project_id: str, data: Dict[str, Any]) -> Optional[dict]:
        update_data = dict(data)
        update_data["updated_at"] = datetime.utcnow()
        
        query = {}
        try:
            query["_id"] = ObjectId(project_id)
        except Exception:
            query["_id"] = project_id

        result = await self.collection.find_one_and_update(
            query,
            {"$set": update_data},
            return_document=True
        )
        return serialize_doc(result)

    async def delete(self, project_id: str) -> bool:
        """Permanently delete project document. Cascading delete is handled in service layer."""
        query = {}
        try:
            query["_id"] = ObjectId(project_id)
        except Exception:
            query["_id"] = project_id

        result = await self.collection.delete_one(query)
        return result.deleted_count > 0
