import pytest
from tracking.comparison.comparator import ArchitectureComparator

def test_comparison_deltas():
    # Mock analysis V1
    a1 = {
        "version": 1,
        "summary_snapshot": {
            "overall_score": 90.0,
            "verdict": "PASS"
        },
        "analysis": {
            "score": 90.0,
            "verdict": "PASS",
            "nodes": [
                {"id": "node_1", "label": "VPC", "type": "network"},
                {"id": "node_2", "label": "EC2 Instance", "type": "compute", "aws_service": "ec2"}
            ],
            "findings": [
                {
                    "rule_pack": "security",
                    "rule_id": "SEC-01",
                    "category": "security",
                    "title": "Low Severity Issue",
                    "severity": "LOW",
                    "confidence": 1.0,
                    "affected_components": ["node_2"]
                }
            ],
            "remediation": [
                "Enable logging"
            ]
        }
    }

    # Mock analysis V2
    a2 = {
        "version": 2,
        "summary_snapshot": {
            "overall_score": 75.0,
            "verdict": "FAIL"
        },
        "analysis": {
            "score": 75.0,
            "verdict": "FAIL",
            "nodes": [
                {"id": "node_1", "label": "VPC", "type": "network"},
                # node_2 EC2 is removed, S3 and RDS are added
                {"id": "node_3", "label": "S3 Bucket", "type": "storage", "aws_service": "s3"},
                {"id": "node_4", "label": "RDS Instance", "type": "datastore", "aws_service": "rds"}
            ],
            "findings": [
                # Low Severity Issue is resolved (node_2 is gone)
                # A new critical finding is added
                {
                    "rule_pack": "security",
                    "rule_id": "SEC-02",
                    "category": "security",
                    "title": "Exposed Database",
                    "severity": "CRITICAL",
                    "confidence": 0.9,
                    "affected_components": ["node_4"]
                }
            ],
            "remediation": [
                "Disable public RDS exposure"
            ]
        }
    }

    diff = ArchitectureComparator.compare_versions(a1, a2)

    assert diff["v1"] == 1
    assert diff["v2"] == 2
    assert diff["score_v1"] == 90.0
    assert diff["score_v2"] == 75.0
    assert diff["score_delta"] == -15.0
    assert diff["verdict_v1"] == "PASS"
    assert diff["verdict_v2"] == "FAIL"
    assert diff["verdict_changed"] is True

    # Check component changes
    added_ids = [n["id"] for n in diff["added_components"]]
    removed_ids = [n["id"] for n in diff["removed_components"]]
    assert "node_3" in added_ids
    assert "node_4" in added_ids
    assert "node_2" in removed_ids

    # Check findings changes
    added_finding_keys = [f["title"] for f in diff["added_findings"]]
    removed_finding_keys = [f["title"] for f in diff["removed_findings"]]
    assert "Exposed Database" in added_finding_keys
    assert "Low Severity Issue" in removed_finding_keys

    # Check recommendations changes
    assert "Disable public RDS exposure" in diff["added_recommendations"]
    assert "Enable logging" in diff["removed_recommendations"]
