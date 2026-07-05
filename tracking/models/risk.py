from datetime import datetime
from typing import Optional, List
from pydantic import BaseModel, Field

class TrackedRiskInDB(BaseModel):
    id: str = Field(..., alias="_id")
    project_id: str
    key: str
    title: str
    severity: str  # CRITICAL | HIGH | MEDIUM | LOW | INFO
    category: str  # security | reliability | etc.
    affected_components: List[str] = Field(default_factory=list)
    controls: List[str] = Field(default_factory=list)
    evidence: str = ""
    rule_pack: str = ""
    rule_id: str = ""
    source_agent: str = ""
    status: str = "NEW"  # NEW | OPEN | RESOLVED | RECURRING
    first_seen_version: int
    first_seen_time: datetime
    last_seen_version: int
    last_seen_time: datetime
    resolved_version: Optional[int] = None
    resolved_time: Optional[datetime] = None

    class Config:
        populate_by_name = True
        json_encoders = {
            datetime: lambda dt: dt.isoformat() + "Z"
        }
