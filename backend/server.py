import os
import json
import tempfile
import uuid
import logging
from pathlib import Path
from typing import Optional

from fastapi import FastAPI, File, Form, HTTPException, UploadFile, BackgroundTasks
from fastapi.responses import JSONResponse, PlainTextResponse
from fastapi.middleware.cors import CORSMiddleware
from dotenv import load_dotenv

# Load env variables from project root
load_dotenv(Path(__file__).resolve().parents[1] / ".env")

from common.types import Verdict, GateDecision
from orchestrator.graph import build_graph
from orchestrator.state import ArchGuardState
from llm.client import LLMClient

from database.base import init_db, close_db, get_db
from api.router import router as tracking_router
from tracking.event_interface import publish_review_event, sync_queued_reviews

# Setup logging
logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(name)s: %(message)s"
)
logger = logging.getLogger(__name__)

app = FastAPI(
    title="ArchGuard Unified Platform",
    description="Multi-agent AWS architecture validation pipeline with integrated governance and registry service",
    version="1.0.0"
)

# Enable CORS for frontend and flexibility
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

# Include Tracking Router
app.include_router(tracking_router)

@app.on_event("startup")
async def startup_event():
    logger.info("Starting ArchGuard Unified Platform Backend...")
    # 1. Startup Health Check: Verify MongoDB dependency
    try:
        await init_db()
        db = get_db()
        if db is not None:
            # Ping database
            await db.command("ping")
            logger.info("MongoDB dependency check: CONNECTED and HEALTHY.")
        else:
            logger.error("MongoDB dependency check: DB instance is None.")
    except Exception as exc:
        logger.critical("Dependency Alert: Could not connect to MongoDB database! Error: %s", exc)
        logger.critical("Backend starting in degraded mode (reviewing works, tracking will queue reports locally).")

    # 2. Attempt sync of any queued reviews
    try:
        synced = await sync_queued_reviews()
        if synced > 0:
            logger.info("Synchronized %d locally queued reviews on startup.", synced)
    except Exception as e:
        logger.error("Error running startup queue sync: %s", e)

@app.on_event("shutdown")
async def shutdown_event():
    logger.info("Shutting down ArchGuard Unified Platform Backend...")
    await close_db()

@app.get("/")
async def root():
    """Root endpoint welcoming users and pointing to health/docs."""
    return {
        "message": "Welcome to the ArchGuard Unified Governance & Ingestion Suite API",
        "health": "/health",
        "docs": "/docs"
    }

@app.get("/health")
@app.get("/api/v1/health")
async def health_check():
    """Health check endpoint checking database connectivity and service state."""
    db_status = "disconnected"
    try:
        db = get_db()
        if db is not None:
            await db.command("ping")
            db_status = "connected"
    except Exception as exc:
        logger.error("Database health check failed: %s", exc)

    return {
        "database": db_status,
        "service": "healthy",
        "version": "1.0",
        "description": "ArchGuard Unified Platform"
    }

# ── ARCHITECTURE REVIEW PIPELINE ENDPOINTS ──────────────────────────────────────

_DEMO_VULNERABLE_RESPONSE = json.dumps({
    "nodes": [
        {"id": "igw", "label": "Internet Gateway", "type": "network", "aws_service": "igw"},
        {"id": "ec2", "label": "EC2 Web Server", "type": "compute", "aws_service": "ec2"},
        {"id": "rds", "label": "RDS-Public", "type": "datastore", "aws_service": "rds", "encryption_at_rest": False, "public_exposure": True, "multi_az": False},
        {"id": "s3", "label": "S3-Unencrypted", "type": "storage", "aws_service": "s3", "encryption_at_rest": False, "public_exposure": True},
    ],
    "edges": [
        {"id": "e1", "source": "igw", "target": "ec2", "protocol": "HTTP", "port": 80, "encryption_in_transit": False},
        {"id": "e2", "source": "igw", "target": "rds", "protocol": "TCP", "port": 5432, "encryption_in_transit": False},
    ],
    "boundaries": [
        {"id": "vpc1", "label": "Public VPC", "type": "vpc", "contains": ["ec2", "rds", "s3"]},
    ],
})

_DEMO_SECURE_RESPONSE = json.dumps({
    "nodes": [
        {"id": "waf", "label": "WAF + Shield", "type": "network", "aws_service": "waf", "public_exposure": True, "multi_az": True},
        {"id": "alb", "label": "ALB", "type": "network", "aws_service": "alb", "public_exposure": False, "multi_az": True},
        {"id": "ec2", "label": "EC2 Web Tier", "type": "compute", "aws_service": "ec2", "encryption_at_rest": True, "multi_az": True},
        {"id": "rds", "label": "RDS Multi-AZ", "type": "datastore", "aws_service": "rds", "encryption_at_rest": True, "multi_az": True},
        {"id": "s3", "label": "S3 Bucket", "type": "storage", "aws_service": "s3", "encryption_at_rest": True},
    ],
    "edges": [
        {"id": "e1", "source": "waf", "target": "alb", "protocol": "HTTPS", "port": 443, "encryption_in_transit": True},
        {"id": "e2", "source": "alb", "target": "ec2", "protocol": "HTTPS", "port": 443, "encryption_in_transit": True},
        {"id": "e3", "source": "ec2", "target": "rds", "protocol": "TLS", "port": 5432, "encryption_in_transit": True},
    ],
    "boundaries": [
        {"id": "vpc1", "label": "Private VPC", "type": "vpc", "contains": ["ec2", "rds", "s3"]},
    ],
})

# In-memory store for P0/P1 backward compatibility (CLI/scripts dependency)
_reviews: dict[str, dict] = {}

@app.post("/reviews", status_code=201)
async def create_review(
    background_tasks: BackgroundTasks,
    diagram: UploadFile = File(..., description="draw.io (.drawio, .xml) or image (.png, .jpg) file"),
    compliance_profile: Optional[str] = Form("default"),
    project_name: Optional[str] = Form("Default Project"),
    uploaded_by: Optional[str] = Form("API Client"),
    rule_pack_ids: Optional[str] = Form(None, description="Comma-separated rule pack ids, e.g. 'aws_well_architected,hipaa'"),
    custom_rules: Optional[str] = Form(None, description="JSON list of custom policy rule dicts"),
) -> JSONResponse:
    """Submit a diagram to run the multi-agent validation pipeline.
    
    Persists the review asynchronously to the tracking DB in the background.
    """
    review_id = str(uuid.uuid4())
    diagram_bytes = await diagram.read()

    # Create temporary file to run the parser
    ext = Path(diagram.filename or "diagram.drawio").suffix.lower()
    with tempfile.NamedTemporaryFile(suffix=ext, delete=False) as f:
        f.write(diagram_bytes)
        tmp_path = f.name

    # Initialize LLM client if API key is present, otherwise mock
    api_key = os.environ.get("ANTHROPIC_API_KEY", "")
    if api_key:
        llm_client = LLMClient(api_key=api_key)
    else:
        logger.warning("No ANTHROPIC_API_KEY set. Ingestion will use mock mode if image is uploaded.")
        # Create a basic mock
        from parser.drawio import parse_drawio
        # Check if diagram is drawio or image
        if ext in {".png", ".jpg", ".jpeg"}:
            # Mock secure/vulnerable depending on filename
            name = Path(diagram.filename or "").stem.lower()
            mock_resp = _DEMO_SECURE_RESPONSE if "secure" in name else _DEMO_VULNERABLE_RESPONSE
            llm_client = LLMClient.create_mock(response=mock_resp)
        else:
            llm_client = LLMClient.create_mock(response="[]")

    from common.config import load_config
    pack_ids = [p.strip() for p in rule_pack_ids.split(",") if p.strip()] if rule_pack_ids else None
    parsed_custom_rules = json.loads(custom_rules) if custom_rules else None
    config = load_config(pack_ids=pack_ids, custom_rules=parsed_custom_rules)

    graph = build_graph()
    initial: ArchGuardState = {
        "input_path": tmp_path,
        "diagram_path": tmp_path, # Backward compatibility
        "compliance_profile": compliance_profile or "default",
        "llm_client": llm_client,
        "config": config,
        "canonical_model": None,
        "findings": [], # Backward compatibility
        "all_findings": [],
        "verdict": None,
        "gate_decision": None,
        "review_id": review_id,
        "scores": {},
        "remediation": [],
        "errors": [],
    }

    try:
        result = graph.invoke(initial)
    except Exception as exc:
        logger.error("Graph validation pipeline crashed: %s", exc)
        raise HTTPException(status_code=500, detail=str(exc))
    finally:
        # Clean up temp file
        try:
            os.remove(tmp_path)
        except Exception:
            pass

    # Serialise result for JSON response & storage
    serialised = {}
    for k, v in result.items():
        if k in {"canonical_model", "findings", "all_findings", "llm_client", "finding_clusters", "config"}:
            continue
        if k == "scoring_result" and v is not None:
            # Flatten or serialize scoring result
            serialised["verdict"] = v.verdict.value if hasattr(v.verdict, "value") else str(v.verdict)
            serialised["score"] = float(v.score)
            serialised["scores"] = {"overall": v.score}
            continue
        if k == "deduplicated_findings":
            serialised["findings"] = [
                {
                    "title": f.title,
                    "severity": f.severity.value if hasattr(f.severity, "value") else str(f.severity),
                    "category": f.category,
                    "affected_components": f.affected_components,
                    "controls": f.controls,
                    "evidence": f.evidence,
                    "recommendation": getattr(f, "recommendation", "") or getattr(f, "remediation", ""),
                    "confidence": float(f.confidence),
                    "rule_pack": f.rule_pack,
                    "rule_id": f.rule_id,
                    "source_agent": f.source_agent
                }
                for f in v
            ]
            continue
        
        serialised[k] = v.value if hasattr(v, "value") else v

    # Ensure verdict, score, findings are populated at the top level of the report
    if "verdict" not in serialised and "scoring_result" in result:
        sr = result["scoring_result"]
        if sr:
            serialised["verdict"] = sr.verdict.value if hasattr(sr.verdict, "value") else str(sr.verdict)
            serialised["score"] = float(sr.score)
            serialised["scores"] = {"overall": sr.score}
    
    if "findings" not in serialised:
        serialised["findings"] = []

    # Save to backward compatible in-memory store
    serialised["review_id"] = review_id
    _reviews[review_id] = serialised

    # Asynchronous background persistence to Tracking service
    background_tasks.add_task(
        publish_review_event,
        project_name=project_name or "Default Project",
        raw_report=serialised,
        diagram_filename=diagram.filename or "diagram.drawio",
        diagram_bytes=diagram_bytes,
        uploaded_by=uploaded_by or "API Client"
    )

    return JSONResponse(content=serialised, status_code=201)

@app.get("/reviews/{review_id}")
def get_review(review_id: str) -> JSONResponse:
    review = _reviews.get(review_id)
    if not review:
        raise HTTPException(status_code=404, detail="Review not found")
    return JSONResponse(content=review)

@app.get("/reviews/{review_id}/report", response_class=PlainTextResponse)
def get_report(review_id: str) -> str:
    review = _reviews.get(review_id)
    if not review:
        raise HTTPException(status_code=404, detail="Review not found")

    findings = review.get("findings", [])
    verdict = review.get("verdict", "UNKNOWN")
    score = review.get("score", 0)
    gate = review.get("gate_decision", "unknown")

    sev_order = ["CRITICAL", "HIGH", "MEDIUM", "LOW", "INFO"]
    sorted_findings = sorted(
        findings,
        key=lambda f: sev_order.index(f.get("severity", "INFO")) if f.get("severity", "INFO") in sev_order else 5,
    )

    lines = [
        f"# ArchGuard Review Report",
        f"",
        f"**Review ID:** {review_id}",
        f"**Verdict:** {verdict}  |  **Score:** {score}/100  |  **Gate:** {gate}",
        f"",
        f"## Findings ({len(findings)})",
        f"",
    ]
    for f in sorted_findings:
        sev = f.get("severity", "INFO")
        lines.append(f"### [{sev}] {f.get('title', '')}")
        lines.append(f"- **Evidence:** {f.get('evidence', '—')}")
        controls = f.get("controls", [])
        if controls:
            lines.append(f"- **Controls:** {', '.join(controls)}")
        components = f.get("affected_components", [])
        if components:
            lines.append(f"- **Components:** {', '.join(components)}")
        lines.append("")

    return "\n".join(lines)

if __name__ == "__main__":
    import uvicorn
    uvicorn.run("server:app", host="0.0.0.0", port=8000, reload=True)
