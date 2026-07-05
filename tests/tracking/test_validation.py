import pytest
from tracking.services.validators import AnalysisSchemaValidator

def test_validation_success():
    valid_report = {
        "verdict": "PASS",
        "score": 85.5,
        "findings": [
            {
                "title": "Unencrypted S3",
                "severity": "HIGH",
                "category": "security"
            }
        ],
        "summary": {
            "total_findings": 1,
            "severity_breakdown": {
                "HIGH": 1
            }
        }
    }
    # Should not raise any exception
    AnalysisSchemaValidator.validate(valid_report)

def test_validation_missing_keys():
    invalid_report = {
        "score": 85.5,
        "findings": []
    }
    with pytest.raises(ValueError) as exc:
        AnalysisSchemaValidator.validate(invalid_report)
    assert "Missing required top-level key(s)" in str(exc.value)

def test_validation_invalid_score():
    invalid_report = {
        "verdict": "PASS",
        "score": 105.0,
        "findings": []
    }
    with pytest.raises(ValueError) as exc:
        AnalysisSchemaValidator.validate(invalid_report)
    assert "Score must be between 0 and 100" in str(exc.value)

def test_validation_invalid_verdict():
    invalid_report = {
        "verdict": "APPROVED",
        "score": 80,
        "findings": []
    }
    with pytest.raises(ValueError) as exc:
        AnalysisSchemaValidator.validate(invalid_report)
    assert "Verdict must be one of" in str(exc.value)

def test_validation_invalid_finding_severity():
    invalid_report = {
        "verdict": "PASS",
        "score": 80,
        "findings": [
            {
                "title": "Bad Security Group",
                "severity": "VERY_HIGH",
                "category": "security"
            }
        ]
    }
    with pytest.raises(ValueError) as exc:
        AnalysisSchemaValidator.validate(invalid_report)
    assert "has invalid severity" in str(exc.value)
