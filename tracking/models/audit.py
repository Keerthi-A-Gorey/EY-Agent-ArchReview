from datetime import datetime
from typing import Dict, Any, Optional
from pydantic import BaseModel, Field

class AuditLogInDB(BaseModel):
    id: str = Field(..., alias="_id")
    timestamp: datetime = Field(default_factory=datetime.utcnow)
    user: str
    action: str  # CREATE_PROJECT, ARCHIVE_PROJECT, etc.
    project_id: Optional[str] = None
    details: Dict[str, Any] = Field(default_factory=dict)

    class Config:
        populate_by_name = True
        json_encoders = {
            datetime: lambda dt: dt.isoformat() + "Z"
        }
