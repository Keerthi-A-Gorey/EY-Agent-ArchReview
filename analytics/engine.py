import logging
from datetime import datetime
from typing import Dict, Any, List, Optional
from collections import Counter
from tracking.repositories.project_repo import ProjectRepository
from tracking.repositories.analysis_repo import AnalysisRepository
from tracking.repositories.risk_repo import RiskRepository

logger = logging.getLogger(__name__)

class AnalyticsEngine:
    def __init__(self):
        self.project_repo = ProjectRepository()
        self.analysis_repo = AnalysisRepository()
        self.risk_repo = RiskRepository()

    async def get_dashboard_metrics(self, project_id: Optional[str] = None) -> Dict[str, Any]:
        """Compute organization-wide or project-specific dashboard metrics."""
        # 1. Fetch active projects
        if project_id:
            project = await self.project_repo.get_by_id(project_id)
            projects = [project] if project and project.get("status") == "active" else []
        else:
            projects = await self.project_repo.list_projects(status="active")

        project_ids = [p["_id"] for p in projects]

        # 2. Fetch latest analysis for each active project
        latest_analyses = []
        all_analyses = []
        for pid in project_ids:
            latest = await self.analysis_repo.get_latest(pid)
            if latest:
                latest_analyses.append(latest)
            
            project_analyses = await self.analysis_repo.list_by_project(pid)
            all_analyses.extend(project_analyses)

        # 3. Calculate scores
        scores = [la["summary_snapshot"]["overall_score"] for la in latest_analyses]
        avg_score = sum(scores) / len(scores) if scores else 0.0

        # Calculate Compliance and Security scores
        # We look inside the report findings for category-wise counts
        # Compliance score: 100 - (compliance findings * 10)
        # Security score: 100 - (security findings * 15)
        compliance_scores = []
        security_scores = []
        
        for la in latest_analyses:
            # Check if there is an explicit scores dictionary in the report
            scores_dict = la.get("analysis", {}).get("scores", {})
            comp_score = scores_dict.get("compliance")
            sec_score = scores_dict.get("security")
            
            findings = la.get("analysis", {}).get("findings") or []
            
            if comp_score is None:
                comp_findings_count = sum(1 for f in findings if f.get("category") in ("compliance", "governance"))
                comp_score = max(0.0, 100.0 - (comp_findings_count * 10.0))
            if sec_score is None:
                sec_findings_count = sum(1 for f in findings if f.get("category") in ("security", "reliability"))
                sec_score = max(0.0, 100.0 - (sec_findings_count * 15.0))
                
            compliance_scores.append(comp_score)
            security_scores.append(sec_score)
            
        avg_compliance = sum(compliance_scores) / len(compliance_scores) if compliance_scores else 100.0
        avg_security = sum(security_scores) / len(security_scores) if security_scores else 100.0

        # 4. Project passing vs failing (based on latest version verdict)
        passing_count = 0
        failing_count = 0
        verdict_counts = {"PASS": 0, "PASS_WITH_CONDITIONS": 0, "FAIL": 0}
        
        for la in latest_analyses:
            verdict = la["summary_snapshot"]["verdict"]
            if verdict in ("PASS", "PASS_WITH_CONDITIONS"):
                passing_count += 1
            else:
                failing_count += 1
            
            if verdict in verdict_counts:
                verdict_counts[verdict] += 1

        # 5. Risks stats
        risks = []
        if project_id:
            risks = await self.risk_repo.list_risks(project_id=project_id)
        else:
            # Get risks for all active projects
            for pid in project_ids:
                project_risks = await self.risk_repo.list_risks(project_id=pid)
                risks.extend(project_risks)

        risk_counts = {"NEW": 0, "OPEN": 0, "RESOLVED": 0, "RECURRING": 0}
        for r in risks:
            status = r.get("status")
            if status in risk_counts:
                risk_counts[status] += 1

        # 6. Derived metric: Average time between versions
        version_time_diffs = []
        for pid in project_ids:
            p_analyses = [a for a in all_analyses if a["project_id"] == pid]
            p_analyses = sorted(p_analyses, key=lambda a: a.get("version", 0))
            for i in range(1, len(p_analyses)):
                t1 = p_analyses[i-1]["timestamp"]
                t2 = p_analyses[i]["timestamp"]
                if isinstance(t1, str):
                    t1 = datetime.fromisoformat(t1.replace("Z", ""))
                if isinstance(t2, str):
                    t2 = datetime.fromisoformat(t2.replace("Z", ""))
                diff = (t2 - t1).total_seconds() / 3600.0 # in hours
                version_time_diffs.append(diff)
        
        avg_time_between_versions = sum(version_time_diffs) / len(version_time_diffs) if version_time_diffs else 0.0

        # 7. Derived metric: Average risk closure time
        closure_times = []
        for r in risks:
            if r.get("status") == "RESOLVED" and r.get("resolved_time") and r.get("first_seen_time"):
                t1 = r["first_seen_time"]
                t2 = r["resolved_time"]
                if isinstance(t1, str):
                    t1 = datetime.fromisoformat(t1.replace("Z", ""))
                if isinstance(t2, str):
                    t2 = datetime.fromisoformat(t2.replace("Z", ""))
                diff = (t2 - t1).total_seconds() / 3600.0 # in hours
                closure_times.append(diff)
                
        avg_risk_closure_time = sum(closure_times) / len(closure_times) if closure_times else 0.0

        # 8. Derived metric: Risk density (findings count per component)
        # Count findings per component name/id
        component_finding_counts = Counter()
        for la in latest_analyses:
            findings = la.get("analysis", {}).get("findings") or []
            for f in findings:
                components = f.get("affected_components") or []
                for comp in components:
                    component_finding_counts[comp] += 1
                    
        # 9. Violations by control / violations count
        control_violations = Counter()
        remediation_frequencies = Counter()
        for la in latest_analyses:
            findings = la.get("analysis", {}).get("findings") or []
            for f in findings:
                controls = f.get("controls") or []
                for c in controls:
                    control_violations[c] += 1
                
                title = f.get("title")
                if title:
                    remediation_frequencies[title] += 1

        # 10. Risk Trends (Risks over versions)
        # We can construct a list of version stats
        trends = []
        all_analyses_sorted = sorted(all_analyses, key=lambda a: a.get("timestamp"))
        for a in all_analyses_sorted:
            trends.append({
                "project_id": a["project_id"],
                "version": a["version"],
                "timestamp": a["timestamp"],
                "score": a["summary_snapshot"]["overall_score"],
                "verdict": a["summary_snapshot"]["verdict"],
                "critical": a["summary_snapshot"]["critical"],
                "high": a["summary_snapshot"]["high"],
                "medium": a["summary_snapshot"]["medium"],
                "low": a["summary_snapshot"]["low"]
            })

        return {
            "total_projects": len(projects),
            "total_analyses": len(all_analyses),
            "average_score": avg_score,
            "average_compliance": avg_compliance,
            "average_security": avg_security,
            "projects_passing": passing_count,
            "projects_failing": failing_count,
            "open_risks": risk_counts["NEW"] + risk_counts["OPEN"] + risk_counts["RECURRING"],
            "resolved_risks": risk_counts["RESOLVED"],
            "risk_status_breakdown": risk_counts,
            "verdict_distribution": verdict_counts,
            "avg_time_between_versions_hours": avg_time_between_versions,
            "avg_risk_closure_time_hours": avg_risk_closure_time,
            "risk_density": dict(component_finding_counts.most_common(10)),
            "most_common_violated_controls": dict(control_violations.most_common(10)),
            "recommendation_frequency": dict(remediation_frequencies.most_common(10)),
            "trends": trends
        }
