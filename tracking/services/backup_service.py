import io
import json
import logging
import zipfile
from datetime import datetime
from typing import Optional
from tracking.repositories.project_repo import ProjectRepository
from tracking.repositories.analysis_repo import AnalysisRepository
from tracking.repositories.risk_repo import RiskRepository
from tracking.repositories.audit_repo import AuditRepository
from tracking.services.audit_service import AuditService

logger = logging.getLogger(__name__)

class DateTimeEncoder(json.JSONEncoder):
    def default(self, obj):
        if isinstance(obj, datetime):
            return obj.isoformat() + "Z"
        return super().default(obj)

class BackupService:
    def __init__(self):
        self.project_repo = ProjectRepository()
        self.analysis_repo = AnalysisRepository()
        self.risk_repo = RiskRepository()
        self.audit_repo = AuditRepository()
        self.audit_service = AuditService()

    async def export_project(self, project_id: str, user: str = "system") -> bytes:
        """Export project, analyses, tracked risks, and audit logs to a ZIP file in memory."""
        project = await self.project_repo.get_by_id(project_id)
        if not project:
            raise ValueError("Project not found")

        analyses = await self.analysis_repo.list_by_project(project_id)
        risks = await self.risk_repo.list_risks(project_id=project_id)
        logs = await self.audit_repo.list_logs(project_id=project_id, limit=5000)

        zip_buffer = io.BytesIO()
        with zipfile.ZipFile(zip_buffer, "w", zipfile.ZIP_DEFLATED) as zf:
            # 1. Project
            zf.writestr("project.json", json.dumps(project, cls=DateTimeEncoder, indent=2))
            # 2. Analyses
            zf.writestr("analyses.json", json.dumps(analyses, cls=DateTimeEncoder, indent=2))
            # 3. Risks
            zf.writestr("risks.json", json.dumps(risks, cls=DateTimeEncoder, indent=2))
            # 4. Logs
            zf.writestr("audit_logs.json", json.dumps(logs, cls=DateTimeEncoder, indent=2))

        # Log audit trail
        await self.audit_service.log(
            user=user,
            action="EXPORT_PROJECT",
            project_id=project_id,
            details={"name": project["name"]}
        )

        return zip_buffer.getvalue()

    async def import_project(self, zip_bytes: bytes, user: str = "system") -> dict:
        """Import a project from a ZIP backup, generating new database entries and mapping IDs."""
        try:
            zip_file = zipfile.ZipFile(io.BytesIO(zip_bytes))
        except zipfile.BadZipFile:
            raise ValueError("Invalid ZIP file")

        # 1. Read files
        try:
            project_data = json.loads(zip_file.read("project.json").decode("utf-8"))
            analyses_data = json.loads(zip_file.read("analyses.json").decode("utf-8"))
            risks_data = json.loads(zip_file.read("risks.json").decode("utf-8"))
            logs_data = json.loads(zip_file.read("audit_logs.json").decode("utf-8"))
        except Exception as e:
            raise ValueError(f"Error parsing JSON files inside ZIP: {e}")

        # 2. Verify project name uniqueness
        original_name = project_data.get("name")
        if not original_name:
            raise ValueError("Missing project name in metadata")

        # Handle name conflict by appending a timestamp or suffix if project exists
        name = original_name
        existing = await self.project_repo.get_by_name(name)
        if existing:
            suffix = datetime.utcnow().strftime("%Y%m%d%H%M%S")
            name = f"{original_name}_imported_{suffix}"
            logger.info("Project name collision: renaming imported project to %s", name)

        # 3. Insert project
        new_project = await self.project_repo.create(
            name=name,
            description=project_data.get("description", ""),
            metadata=project_data.get("metadata", {})
        )
        new_project_id = new_project["_id"]

        # Helper function to parse dates
        def parse_date(date_str):
            if not date_str:
                return None
            try:
                return datetime.fromisoformat(date_str.replace("Z", ""))
            except ValueError:
                return datetime.utcnow()

        # 4. Insert analyses
        for analysis in sorted(analyses_data, key=lambda a: a.get("version", 0)):
            # Create a clean database analysis record
            await self.analysis_repo.collection.insert_one({
                "project_id": new_project_id,
                "version": analysis.get("version"),
                "timestamp": parse_date(analysis.get("timestamp")),
                "diagram": analysis.get("diagram", {}),
                "summary_snapshot": analysis.get("summary_snapshot", {}),
                "metadata": analysis.get("metadata", {}),
                "analysis": analysis.get("analysis", {})
            })

        # 5. Insert tracked risks
        for risk in risks_data:
            await self.risk_repo.collection.insert_one({
                "project_id": new_project_id,
                "key": risk.get("key"),
                "title": risk.get("title"),
                "severity": risk.get("severity"),
                "category": risk.get("category"),
                "affected_components": risk.get("affected_components", []),
                "controls": risk.get("controls", []),
                "evidence": risk.get("evidence", ""),
                "rule_pack": risk.get("rule_pack", ""),
                "rule_id": risk.get("rule_id", ""),
                "source_agent": risk.get("source_agent", ""),
                "status": risk.get("status"),
                "first_seen_version": risk.get("first_seen_version"),
                "first_seen_time": parse_date(risk.get("first_seen_time")),
                "last_seen_version": risk.get("last_seen_version"),
                "last_seen_time": parse_date(risk.get("last_seen_time")),
                "resolved_version": risk.get("resolved_version"),
                "resolved_time": parse_date(risk.get("resolved_time"))
            })

        # 6. Insert audit logs
        for log in logs_data:
            await self.audit_repo.collection.insert_one({
                "timestamp": parse_date(log.get("timestamp")),
                "user": log.get("user", "imported"),
                "action": log.get("action"),
                "project_id": new_project_id,
                "details": log.get("details", {})
            })

        # Log audit trail for importing
        await self.audit_service.log(
            user=user,
            action="IMPORT_PROJECT",
            project_id=new_project_id,
            details={"original_name": original_name, "imported_name": name}
        )

        return new_project
