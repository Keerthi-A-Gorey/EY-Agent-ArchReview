import logging
from datetime import datetime
from typing import List, Optional, Dict, Any
from bson import ObjectId
from database.base import get_db
from tracking.repositories.project_repo import serialize_doc

logger = logging.getLogger(__name__)

class RiskRepository:
    @property
    def collection(self):
        return get_db().tracked_risks

    async def create(self, risk_doc: dict) -> dict:
        result = await self.collection.insert_one(risk_doc)
        risk_doc["_id"] = result.inserted_id
        return serialize_doc(risk_doc)

    async def get_by_key(self, project_id: str, key: str) -> Optional[dict]:
        doc = await self.collection.find_one({"project_id": project_id, "key": key})
        return serialize_doc(doc)

    async def get_by_id(self, risk_id: str) -> Optional[dict]:
        try:
            doc = await self.collection.find_one({"_id": ObjectId(risk_id)})
            return serialize_doc(doc)
        except Exception:
            doc = await self.collection.find_one({"_id": risk_id})
            return serialize_doc(doc)

    async def update(self, risk_id: str, update_data: dict) -> Optional[dict]:
        query = {}
        try:
            query["_id"] = ObjectId(risk_id)
        except Exception:
            query["_id"] = risk_id

        result = await self.collection.find_one_and_update(
            query,
            {"$set": update_data},
            return_document=True
        )
        return serialize_doc(result)

    async def list_risks(
        self,
        project_id: Optional[str] = None,
        status: Optional[str] = None,
        severity: Optional[str] = None
    ) -> List[dict]:
        query = {}
        if project_id:
            query["project_id"] = project_id
        if status:
            query["status"] = status
        if severity:
            query["severity"] = severity

        cursor = self.collection.find(query).sort([("severity", 1), ("status", 1)])
        docs = await cursor.to_list(length=5000)
        return [serialize_doc(d) for d in docs]

    async def delete_all_by_project(self, project_id: str) -> int:
        result = await self.collection.delete_many({"project_id": project_id})
        return result.deleted_count
