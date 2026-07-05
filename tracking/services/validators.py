import logging
from typing import Dict, Any

logger = logging.getLogger(__name__)

class AnalysisSchemaValidator:
    @staticmethod
    def validate(report: Dict[str, Any]) -> None:
        """Validate that the incoming dictionary contains all required fields of an ArchGuard analysis report.
        
        Raises ValueError if any validation check fails.
        """
        if not isinstance(report, dict):
            raise ValueError("Report must be a JSON object")

        # Check top-level required keys
        required_keys = ["verdict", "score", "findings"]
        missing_keys = [k for k in required_keys if k not in report]
        if missing_keys:
            raise ValueError(f"Missing required top-level key(s): {', '.join(missing_keys)}")

        # Validate score type
        score = report.get("score")
        if not isinstance(score, (int, float)):
            raise ValueError("Score must be a number")
        if not (0 <= score <= 100):
            raise ValueError("Score must be between 0 and 100")

        # Validate verdict value
        verdict = report.get("verdict")
        valid_verdicts = ["PASS", "PASS_WITH_CONDITIONS", "FAIL"]
        if verdict not in valid_verdicts:
            raise ValueError(f"Verdict must be one of {valid_verdicts}, got '{verdict}'")

        # Validate findings list
        findings = report.get("findings")
        if not isinstance(findings, list):
            raise ValueError("Findings must be a list")

        for idx, finding in enumerate(findings):
            if not isinstance(finding, dict):
                raise ValueError(f"Finding at index {idx} must be a JSON object")
            # We check for a subset of essential fields in finding
            essential_finding_fields = ["title", "severity", "category"]
            missing_finding_fields = [f for f in essential_finding_fields if f not in finding]
            if missing_finding_fields:
                raise ValueError(
                    f"Finding at index {idx} missing key(s): {', '.join(missing_finding_fields)}"
                )
            
            severity = finding.get("severity")
            valid_severities = ["CRITICAL", "HIGH", "MEDIUM", "LOW", "INFO"]
            if severity not in valid_severities:
                raise ValueError(
                    f"Finding at index {idx} has invalid severity '{severity}'. "
                    f"Must be one of {valid_severities}"
                )

        # Validate summary if present
        summary = report.get("summary")
        if summary is not None:
            if not isinstance(summary, dict):
                raise ValueError("Summary must be a JSON object")
            
            # Check for severity_breakdown inside summary
            severity_breakdown = summary.get("severity_breakdown")
            if severity_breakdown is not None and not isinstance(severity_breakdown, dict):
                raise ValueError("Summary.severity_breakdown must be a JSON object")
