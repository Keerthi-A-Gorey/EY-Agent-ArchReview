import logging
from typing import Dict, Any, List
from tracking.services.risk_service import generate_risk_key

logger = logging.getLogger(__name__)

def extract_nodes(analysis_doc: Dict[str, Any]) -> List[Dict[str, Any]]:
    """Extract list of nodes/components from the analysis document."""
    report = analysis_doc.get("analysis", {})
    return report.get("nodes") or report.get("canonical_model", {}).get("nodes") or []

def extract_edges(analysis_doc: Dict[str, Any]) -> List[Dict[str, Any]]:
    """Extract list of edges/connections from the analysis document."""
    report = analysis_doc.get("analysis", {})
    return report.get("edges") or report.get("canonical_model", {}).get("edges") or []

def extract_remediations(analysis_doc: Dict[str, Any]) -> List[str]:
    """Extract list of remediation items / recommendations."""
    report = analysis_doc.get("analysis", {})
    remediations = report.get("remediation") or report.get("remediations") or []
    
    if remediations:
        result = []
        for r in remediations:
            if isinstance(r, dict):
                desc = r.get("title") or r.get("fix") or r.get("description")
                if desc:
                    result.append(desc)
            elif isinstance(r, str):
                result.append(r)
        if result:
            return result
            
    # Fallback: construct recommendations from findings
    findings = report.get("findings") or []
    return [f"Address finding: {f.get('title')}" for f in findings if f.get("title")]

class ArchitectureComparator:
    @staticmethod
    def compare_versions(a1: Dict[str, Any], a2: Dict[str, Any]) -> Dict[str, Any]:
        """Compares analysis version 1 (a1) and version 2 (a2).
        
        Returns a rich delta dictionary.
        """
        # Score and verdict deltas
        score1 = a1.get("summary_snapshot", {}).get("overall_score") or a1.get("analysis", {}).get("score", 0.0)
        score2 = a2.get("summary_snapshot", {}).get("overall_score") or a2.get("analysis", {}).get("score", 0.0)
        
        verdict1 = a1.get("summary_snapshot", {}).get("verdict") or a1.get("analysis", {}).get("verdict", "FAIL")
        verdict2 = a2.get("summary_snapshot", {}).get("verdict") or a2.get("analysis", {}).get("verdict", "FAIL")
        
        score_delta = score2 - score1
        verdict_changed = verdict1 != verdict2

        # Node/Component deltas
        nodes1 = extract_nodes(a1)
        nodes2 = extract_nodes(a2)
        
        nodes1_by_id = {n["id"]: n for n in nodes1 if "id" in n}
        nodes2_by_id = {n["id"]: n for n in nodes2 if "id" in n}
        
        added_nodes = [
            {"id": nid, "label": n.get("label", nid), "type": n.get("type", "unknown"), "aws_service": n.get("aws_service")}
            for nid, n in nodes2_by_id.items() if nid not in nodes1_by_id
        ]
        removed_nodes = [
            {"id": nid, "label": n.get("label", nid), "type": n.get("type", "unknown"), "aws_service": n.get("aws_service")}
            for nid, n in nodes1_by_id.items() if nid not in nodes2_by_id
        ]

        # Finding/Risk deltas (using deterministic risk keys)
        findings1 = a1.get("analysis", {}).get("findings") or []
        findings2 = a2.get("analysis", {}).get("findings") or []
        
        findings1_by_key = {generate_risk_key(f): f for f in findings1}
        findings2_by_key = {generate_risk_key(f): f for f in findings2}
        
        added_findings = [
            {
                "key": key,
                "title": f.get("title", ""),
                "severity": f.get("severity", "MEDIUM"),
                "category": f.get("category", "")
            }
            for key, f in findings2_by_key.items() if key not in findings1_by_key
        ]
        
        removed_findings = [
            {
                "key": key,
                "title": f.get("title", ""),
                "severity": f.get("severity", "MEDIUM"),
                "category": f.get("category", "")
            }
            for key, f in findings1_by_key.items() if key not in findings2_by_key
        ]

        # Severity and Confidence shifts for persisting findings
        severity_shifts = []
        confidence_shifts = []
        
        for key, f2 in findings2_by_key.items():
            if key in findings1_by_key:
                f1 = findings1_by_key[key]
                # Check severity shift
                if f1.get("severity") != f2.get("severity"):
                    severity_shifts.append({
                        "title": f2.get("title", ""),
                        "old_severity": f1.get("severity"),
                        "new_severity": f2.get("severity")
                    })
                # Check confidence shift
                if f1.get("confidence") != f2.get("confidence"):
                    confidence_shifts.append({
                        "title": f2.get("title", ""),
                        "old_confidence": f1.get("confidence"),
                        "new_confidence": f2.get("confidence")
                    })

        # Recommendation/Remediation changes
        remed1 = extract_remediations(a1)
        remed2 = extract_remediations(a2)
        
        added_recommendations = [r for r in remed2 if r not in remed1]
        removed_recommendations = [r for r in remed1 if r not in remed2]

        return {
            "v1": a1.get("version"),
            "v2": a2.get("version"),
            "score_v1": score1,
            "score_v2": score2,
            "score_delta": score_delta,
            "verdict_v1": verdict1,
            "verdict_v2": verdict2,
            "verdict_changed": verdict_changed,
            "added_components": added_nodes,
            "removed_components": removed_nodes,
            "added_findings": added_findings,
            "removed_findings": removed_findings,
            "severity_shifts": severity_shifts,
            "confidence_shifts": confidence_shifts,
            "added_recommendations": added_recommendations,
            "removed_recommendations": removed_recommendations
        }
