from datetime import datetime
from typing import Optional, Dict, Any, List
from pydantic import BaseModel, Field

class DiagramMetadata(BaseModel):
    filename: str = Field(..., description="Uploaded filename")
    storage_type: str = Field("external", description="Where the diagram image is stored")
    reference: str = Field(..., description="Reference URI/path to the image")
    sha256: str = Field("", description="SHA-256 checksum of the diagram file")
    uploaded_by: str = Field("anonymous", description="User who uploaded the diagram")

class SummarySnapshot(BaseModel):
    overall_score: float
    verdict: str
    critical: int = 0
    high: int = 0
    medium: int = 0
    low: int = 0

class AnalysisMetadata(BaseModel):
    parser_version: str = "1.0.0"
    graph_version: str = "1.0.0"
    report_version: str = "1.0.0"

class AnalysisInDB(BaseModel):
    id: str = Field(..., alias="_id", description="Analysis ID")
    project_id: str = Field(..., description="Project reference ID")
    version: int = Field(..., description="Auto-incrementing version number")
    timestamp: datetime = Field(default_factory=datetime.utcnow, description="Time of upload")
    diagram: DiagramMetadata
    summary_snapshot: SummarySnapshot
    metadata: AnalysisMetadata
    analysis: Dict[str, Any] = Field(..., description="The complete unmodified original analysis JSON report")

    class Config:
        populate_by_name = True
        json_encoders = {
            datetime: lambda dt: dt.isoformat() + "Z"
        }
