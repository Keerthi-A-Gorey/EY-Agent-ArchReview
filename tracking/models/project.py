from datetime import datetime
from typing import Optional, Dict, Any
from pydantic import BaseModel, Field

class ProjectBase(BaseModel):
    name: str = Field(..., description="Unique name of the project")
    description: Optional[str] = Field(None, description="Optional project description")
    metadata: Dict[str, Any] = Field(default_factory=dict, description="Custom metadata dict")

class ProjectCreate(ProjectBase):
    pass

class ProjectUpdate(BaseModel):
    name: Optional[str] = None
    description: Optional[str] = None
    status: Optional[str] = Field(None, pattern="^(active|archived)$")
    metadata: Optional[Dict[str, Any]] = None

class ProjectInDB(ProjectBase):
    id: str = Field(..., alias="_id", description="Project ID")
    status: str = Field("active", description="Soft-delete status: active or archived")
    created_at: datetime
    updated_at: datetime

    class Config:
        populate_by_name = True
        json_encoders = {
            datetime: lambda dt: dt.isoformat() + "Z"
        }
