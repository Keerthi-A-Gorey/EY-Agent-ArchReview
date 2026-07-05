import logging
from datetime import datetime
from typing import List, Optional, Dict, Any
from tracking.repositories.analysis_repo import AnalysisRepository
from tracking.services.validators import AnalysisSchemaValidator
from tracking.services.project_service import ProjectService
from tracking.services.risk_service import RiskService
from tracking.services.audit_service import AuditService

logger = logging.getLogger(__name__)

class AnalysisService:
    def __init__(self):
        self.repo = AnalysisRepository()
        self.project_service = ProjectService()
        self.risk_service = RiskService()
        self.audit_service = AuditService()

    async def upload_analysis(
        self,
        project_id: str,
        raw_report: Dict[str, Any],
        diagram_filename: str,
        diagram_reference: str,
        diagram_sha256: str = "",
        uploaded_by: str = "anonymous"
    ) -> dict:
        """Validates, versions, parses summary snapshots, saves analysis, and transitions risk states."""
        # 1. Verify project exists
        project = await self.project_service.get_project(project_id)
        if not project:
            raise ValueError(f"Project with ID '{project_id}' does not exist")
        if project.get("status") == "archived":
            raise ValueError("Cannot upload analysis to an archived project")

        # 2. Validate report format
        AnalysisSchemaValidator.validate(raw_report)

        # 3. Determine next version number
        version = await self.repo.get_next_version(project_id)

        # 4. Extract summary snapshot
        findings = raw_report.get("findings", [])
        critical = sum(1 for f in findings if f.get("severity") == "CRITICAL")
        high = sum(1 for f in findings if f.get("severity") == "HIGH")
        medium = sum(1 for f in findings if f.get("severity") == "MEDIUM")
        low = sum(1 for f in findings if f.get("severity") == "LOW")

        summary_snapshot = {
            "overall_score": float(raw_report.get("score", 0)),
            "verdict": raw_report.get("verdict", "FAIL"),
            "critical": critical,
            "high": high,
            "medium": medium,
            "low": low
        }

        diagram_meta = {
            "filename": diagram_filename,
            "storage_type": "external",
            "reference": diagram_reference,
            "sha256": diagram_sha256,
            "uploaded_by": uploaded_by
        }

        from backend import settings
        metadata = {
            "parser_version": settings.PARSER_VERSION,
            "graph_version": settings.GRAPH_VERSION,
            "report_version": settings.REPORT_VERSION
        }

        # 5. Save report to DB
        analysis = await self.repo.create(
            project_id=project_id,
            version=version,
            diagram=diagram_meta,
            summary_snapshot=summary_snapshot,
            metadata=metadata,
            analysis=raw_report
        )

        # 6. Run Risk transitions
        timestamp = analysis["timestamp"]
        if isinstance(timestamp, str):
            timestamp = datetime.fromisoformat(timestamp.replace("Z", ""))
        await self.risk_service.transition_risks(project_id, version, findings, timestamp)

        # 7. Audit log
        await self.audit_service.log(
            user=uploaded_by,
            action="UPLOAD_ANALYSIS",
            project_id=project_id,
            details={
                "version": version,
                "score": summary_snapshot["overall_score"],
                "verdict": summary_snapshot["verdict"],
                "findings_count": len(findings)
            }
        )

        return analysis

    async def get_analysis(self, analysis_id: str) -> Optional[dict]:
        return await self.repo.get_by_id(analysis_id)

    async def get_latest_analysis(self, project_id: str) -> Optional[dict]:
        return await self.repo.get_latest(project_id)

    async def get_analysis_by_version(self, project_id: str, version: int) -> Optional[dict]:
        return await self.repo.get_by_version(project_id, version)

    async def list_analyses(self, project_id: str) -> List[dict]:
        return await self.repo.list_by_project(project_id)

    async def delete_analysis(self, analysis_id: str, user: str = "system") -> bool:
        analysis = await self.get_analysis(analysis_id)
        if not analysis:
            return False
        success = await self.repo.delete(analysis_id)
        if success:
            await self.audit_service.log(
                user=user,
                action="DELETE_ANALYSIS",
                project_id=analysis.get("project_id"),
                details={
                    "version": analysis.get("version"),
                    "analysis_id": analysis_id
                }
            )
        return success

