import pytest
from datetime import datetime
from tracking.services.risk_service import RiskService, generate_risk_key

class MockRiskRepository:
    def __init__(self):
        self.db = []

    async def list_risks(self, project_id=None, status=None, severity=None):
        res = list(self.db)
        if project_id:
            res = [r for r in res if r["project_id"] == project_id]
        if status:
            res = [r for r in res if r["status"] == status]
        if severity:
            res = [r for r in res if r["severity"] == severity]
        return res

    async def create(self, risk_doc):
        doc = dict(risk_doc)
        doc["_id"] = str(len(self.db) + 1)
        self.db.append(doc)
        return doc

    async def update(self, risk_id, update_data):
        for r in self.db:
            if r["_id"] == risk_id:
                r.update(update_data)
                return r
        return None

@pytest.mark.asyncio
async def test_risk_key_determinism():
    finding1 = {
        "rule_pack": "security",
        "rule_id": "SEC-001",
        "category": "security",
        "title": "Unencrypted S3 Bucket  ",  # with trailing spaces
        "affected_components": ["s3-bucket-b", "s3-bucket-a"]  # unsorted
    }
    
    finding2 = {
        "rule_pack": "security",
        "rule_id": "SEC-001",
        "category": "security",
        "title": "unencrypted s3 bucket",  # casing difference
        "affected_components": ["s3-bucket-a", "s3-bucket-b"]
    }
    
    # Keys should be identical
    key1 = generate_risk_key(finding1)
    key2 = generate_risk_key(finding2)
    assert key1 == key2

@pytest.mark.asyncio
async def test_risk_state_transitions():
    service = RiskService()
    mock_repo = MockRiskRepository()
    service.repo = mock_repo
    
    project_id = "p-123"
    timestamp = datetime.utcnow()
    
    finding = {
        "rule_pack": "security",
        "rule_id": "SEC-S3-001",
        "category": "security",
        "title": "S3 Encryption Disabled",
        "affected_components": ["s3_bucket_main"],
        "severity": "HIGH",
        "controls": ["CIS-2.1"],
        "evidence": "encryption=false"
    }

    # -- Version 1: Uploading a new finding -> NEW state --
    await service.transition_risks(project_id, 1, [finding], timestamp)
    risks = await mock_repo.list_risks(project_id=project_id)
    assert len(risks) == 1
    assert risks[0]["status"] == "NEW"
    assert risks[0]["first_seen_version"] == 1
    assert risks[0]["last_seen_version"] == 1
    assert risks[0]["resolved_version"] is None

    # -- Version 2: Finding remains -> OPEN state --
    await service.transition_risks(project_id, 2, [finding], timestamp)
    risks = await mock_repo.list_risks(project_id=project_id)
    assert len(risks) == 1
    assert risks[0]["status"] == "OPEN"
    assert risks[0]["last_seen_version"] == 2
    assert risks[0]["resolved_version"] is None

    # -- Version 3: Finding goes away -> RESOLVED state --
    await service.transition_risks(project_id, 3, [], timestamp)
    risks = await mock_repo.list_risks(project_id=project_id)
    assert len(risks) == 1
    assert risks[0]["status"] == "RESOLVED"
    assert risks[0]["resolved_version"] == 3
    assert risks[0]["resolved_time"] is not None

    # -- Version 4: Finding returns -> RECURRING state --
    await service.transition_risks(project_id, 4, [finding], timestamp)
    risks = await mock_repo.list_risks(project_id=project_id)
    assert len(risks) == 1
    assert risks[0]["status"] == "RECURRING"
    assert risks[0]["last_seen_version"] == 4
    assert risks[0]["resolved_version"] is None
