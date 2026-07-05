import logging
import hashlib
from datetime import datetime
from typing import List, Optional, Dict, Any
from tracking.repositories.risk_repo import RiskRepository

logger = logging.getLogger(__name__)

def generate_risk_key(finding: dict) -> str:
    """Generate a deterministic SHA256 key for a finding.
    
    SHA256(rule_pack + ":" + rule_id + ":" + category + ":" + normalized_title + ":" + sorted(affected_components))
    """
    rule_pack = finding.get("rule_pack") or ""
    rule_id = finding.get("rule_id") or ""
    category = finding.get("category") or ""
    title = finding.get("title") or ""
    normalized_title = title.strip().lower()

    affected_components = finding.get("affected_components") or []
    # Normalize components list
    normalized_components = sorted([str(c).strip() for c in affected_components])
    components_str = ",".join(normalized_components)

    identity_str = f"{rule_pack}:{rule_id}:{category}:{normalized_title}:{components_str}"
    
    return hashlib.sha256(identity_str.encode("utf-8")).hexdigest()

class RiskService:
    def __init__(self):
        self.repo = RiskRepository()

    async def list_risks(
        self,
        project_id: Optional[str] = None,
        status: Optional[str] = None,
        severity: Optional[str] = None
    ) -> List[dict]:
        return await self.repo.list_risks(project_id=project_id, status=status, severity=severity)

    async def transition_risks(self, project_id: str, version: int, findings: List[dict], timestamp: datetime) -> None:
        """Transitions risk states based on findings in the new analysis.
        
        NEW: First seen in version V
        OPEN: Seen in version V and previously active
        RESOLVED: Not seen in version V but previously active
        RECURRING: Seen in version V but was RESOLVED in V-1
        """
        logger.info("Transitioning risks for project=%s to version=%d", project_id, version)

        # 1. Map findings by their deterministic key
        new_findings_by_key = {}
        for f in findings:
            key = generate_risk_key(f)
            new_findings_by_key[key] = f

        # 2. Retrieve existing risks
        existing_risks = await self.repo.list_risks(project_id=project_id)
        existing_risks_by_key = {r["key"]: r for r in existing_risks}

        # 3. For any active tracked risk NOT present in the new findings, mark as RESOLVED
        for risk in existing_risks:
            if risk["status"] in ("NEW", "OPEN", "RECURRING"):
                if risk["key"] not in new_findings_by_key:
                    update_data = {
                        "status": "RESOLVED",
                        "resolved_version": version,
                        "resolved_time": timestamp
                    }
                    await self.repo.update(risk["_id"], update_data)
                    logger.debug("Risk %s marked as RESOLVED in version %d", risk["key"], version)

        # 4. Process new findings
        for key, finding in new_findings_by_key.items():
            if key in existing_risks_by_key:
                risk = existing_risks_by_key[key]
                old_status = risk["status"]

                if old_status == "RESOLVED":
                    new_status = "RECURRING"
                elif old_status == "NEW":
                    new_status = "OPEN"
                else:
                    new_status = old_status

                update_data = {
                    "status": new_status,
                    "last_seen_version": version,
                    "last_seen_time": timestamp,
                    "title": finding.get("title") or risk["title"],
                    "severity": finding.get("severity") or risk["severity"],
                    "category": finding.get("category") or risk["category"],
                    "affected_components": finding.get("affected_components") or risk["affected_components"],
                    "controls": finding.get("controls") or risk["controls"],
                    "evidence": finding.get("evidence") or risk["evidence"]
                }

                # Clear resolved fields if it's back
                if old_status == "RESOLVED":
                    update_data["resolved_version"] = None
                    update_data["resolved_time"] = None

                await self.repo.update(risk["_id"], update_data)
                logger.debug("Risk %s transitioned to %s", key, new_status)
            else:
                # Create a new risk with status NEW
                risk_doc = {
                    "project_id": project_id,
                    "key": key,
                    "title": finding.get("title") or "Unnamed Risk",
                    "severity": finding.get("severity") or "MEDIUM",
                    "category": finding.get("category") or "security",
                    "affected_components": finding.get("affected_components") or [],
                    "controls": finding.get("controls") or [],
                    "evidence": finding.get("evidence") or "",
                    "rule_pack": finding.get("rule_pack") or "",
                    "rule_id": finding.get("rule_id") or "",
                    "source_agent": finding.get("source_agent") or "",
                    "status": "NEW",
                    "first_seen_version": version,
                    "first_seen_time": timestamp,
                    "last_seen_version": version,
                    "last_seen_time": timestamp,
                    "resolved_version": None,
                    "resolved_time": None
                }
                await self.repo.create(risk_doc)
                logger.debug("Risk %s created as NEW", key)
