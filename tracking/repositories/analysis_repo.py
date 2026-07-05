import logging
from datetime import datetime
from typing import List, Optional, Dict, Any
from bson import ObjectId
from database.base import get_db
from tracking.repositories.project_repo import serialize_doc

logger = logging.getLogger(__name__)

class AnalysisRepository:
    @property
    def collection(self):
        return get_db().analyses

    async def create(
        self,
        project_id: str,
        version: int,
        diagram: dict,
        summary_snapshot: dict,
        metadata: dict,
        analysis: dict
    ) -> dict:
        doc = {
            "project_id": project_id,
            "version": version,
            "timestamp": datetime.utcnow(),
            "diagram": diagram,
            "summary_snapshot": summary_snapshot,
            "metadata": metadata,
            "analysis": analysis
        }
        result = await self.collection.insert_one(doc)
        doc["_id"] = result.inserted_id
        return serialize_doc(doc)

    async def get_by_id(self, analysis_id: str) -> Optional[dict]:
        try:
            doc = await self.collection.find_one({"_id": ObjectId(analysis_id)})
            return serialize_doc(doc)
        except Exception:
            doc = await self.collection.find_one({"_id": analysis_id})
            return serialize_doc(doc)

    async def get_latest(self, project_id: str) -> Optional[dict]:
        doc = await self.collection.find_one(
            {"project_id": project_id},
            sort=[("version", -1)]
        )
        return serialize_doc(doc)

    async def get_by_version(self, project_id: str, version: int) -> Optional[dict]:
        doc = await self.collection.find_one({
            "project_id": project_id,
            "version": version
        })
        return serialize_doc(doc)

    async def list_by_project(self, project_id: str) -> List[dict]:
        cursor = self.collection.find({"project_id": project_id}).sort("version", 1)
        docs = await cursor.to_list(length=1000)
        return [serialize_doc(d) for d in docs]

    async def get_next_version(self, project_id: str) -> int:
        latest = await self.collection.find_one(
            {"project_id": project_id},
            sort=[("version", -1)]
        )
        if latest:
            return latest["version"] + 1
        return 1

    async def delete_all_by_project(self, project_id: str) -> int:
        result = await self.collection.delete_many({"project_id": project_id})
        return result.deleted_count

    async def delete(self, analysis_id: str) -> bool:
        try:
            result = await self.collection.delete_one({"_id": ObjectId(analysis_id)})
            if result.deleted_count > 0:
                return True
        except Exception:
            pass
        result = await self.collection.delete_one({"_id": analysis_id})
        return result.deleted_count > 0

